#!/usr/bin/env python3
"""Render a brief JSON file into a self-contained HTML page.

Usage: render.py BRIEF_JSON OUT_DIR [--run RUN_JSON] [--scan SCAN_JSON] [--day YYYY-MM-DD]
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import re
import shutil
import string
import subprocess
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = ROOT / "template"
PAINTINGS_DIR = ROOT / "paintings"
CLAUDE_NEW_CHAT = "https://claude.ai/new?q="
KNOWN_SOURCES = {"slack", "gmail", "github", "notion", "googledrive", "drive", "googlecalendar", "calendar", "jira", "confluence"}


def esc(value):
    return html.escape(str(value or ""), quote=True)


def safe_url(value):
    url = str(value or "").strip()
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.netloc:
        return ""
    return url


def source_key(name):
    key = "".join(ch for ch in str(name or "").lower() if ch.isalnum())
    return key if key in KNOWN_SOURCES else "other"


def note_text(item):
    """Name the meeting, day and time of a meeting_note, or return an empty string if it is not usable."""
    note = item.get("meeting_note")
    if not isinstance(note, dict) or not all(str(note.get(key) or "").strip() for key in ("meeting", "file")):
        return ""
    try:
        day = dt.date.fromisoformat(str(note.get("date")))
    except ValueError:
        return ""
    parts = [str(note["meeting"]), "{} {}".format(day.strftime("%a"), day.strftime("%d %b").lstrip("0")), str(note.get("time") or "")]
    return ", ".join(part for part in parts if part)


def item_key(item):
    evidence = item.get("source_url") or ""
    if not evidence and note_text(item):
        note = item["meeting_note"]
        evidence = "|".join(str(note.get(key) or "") for key in ("file", "date", "time"))
    raw = evidence + "|" + (item.get("title") or "")
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def fmt_time(hhmm):
    hour, minute = (int(x) for x in hhmm.split(":"))
    suffix = "AM" if hour < 12 else "PM"
    hour12 = hour % 12 or 12
    return "{}:{:02d} {}".format(hour12, minute, suffix)


def fmt_moment(epoch):
    moment = dt.datetime.fromtimestamp(epoch)
    return "{} {}, {}".format(moment.strftime("%a"), moment.strftime("%d %b").lstrip("0"), fmt_time(moment.strftime("%H:%M")))


def painting_for(day):
    catalog = json.loads((PAINTINGS_DIR / "catalog.json").read_text(encoding="utf-8"))
    paintings = catalog["paintings"]
    weekday = day
    while weekday.weekday() > 4:
        weekday -= dt.timedelta(days=1)
    weeks, offset = divmod((weekday - dt.date(2024, 1, 1)).days, 7)
    return paintings[(weeks * 5 + offset) % len(paintings)], catalog["iiif"]


def fetch_painting(painting, iiif, dest):
    cache = PAINTINGS_DIR / "cache" / (painting["image_id"] + ".jpg")
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        partial = cache.with_suffix(".part")
        # Python's urllib TLS handshake with the AIC CDN times out on this Mac; the system curl does not.
        result = subprocess.run(
            ["/usr/bin/curl", "-sSfL", "--max-time", "60", "-H", "AIC-User-Agent: daily-brief (personal use)",
             "-o", str(partial), iiif.format(image_id=painting["image_id"])],
            stderr=subprocess.PIPE, universal_newlines=True,
        )
        if result.returncode != 0 or not partial.exists() or partial.stat().st_size == 0:
            print("painting download failed: {}".format(result.stderr.strip()), file=sys.stderr)
            if partial.exists():
                partial.unlink()
            return False
        partial.rename(cache)
    shutil.copyfile(str(cache), str(dest))
    return True


def source_chip(item):
    url = safe_url(item.get("source_url"))
    name = item.get("source_name") or "Source"
    dot = '<span class="dot" data-src="{}"></span>'.format(source_key(name))
    note = note_text(item)
    note_chip = '<span class="src" title="{}"><span class="dot"></span>{}</span>'.format(
        esc(item["meeting_note"].get("file")), esc(note)) if note else ""
    if not url:
        return note_chip or '<span class="src">{}{}</span>'.format(dot, esc(name))
    return '<a class="src" href="{}" target="_blank" rel="noopener">{}{}<span class="arrow">&#8599;</span></a>{}'.format(
        esc(url), dot, esc(name), note_chip
    )


def sentence(text):
    text = " ".join(str(text or "").split())
    if text and text[-1] not in ".?!":
        text += "."
    return text


def compose(*parts):
    return " ".join(p for p in (sentence(part) for part in parts) if p)


def cta(item, default_label, fallback_prompt, fixed_label=False, primary=False):
    prompt = (item.get("cta_prompt") or "").strip() or fallback_prompt
    label = default_label if fixed_label else ((item.get("cta_label") or "").strip() or default_label)
    if not prompt or not label:
        return ""
    url = safe_url(item.get("source_url") or item.get("url"))
    if url:
        prompt = "{} Source: {}".format(sentence(prompt), url)
    elif note_text(item):
        prompt = "{} Source: my notes of {}".format(sentence(prompt), note_text(item))
    href = CLAUDE_NEW_CHAT + urllib.parse.quote(prompt, safe="")
    return (
        '<a class="{cls}" href="{href}" target="_blank" rel="noopener">{label}</a>'
        '<button class="copy" type="button" data-prompt="{prompt}">Copy prompt</button>'
    ).format(cls="cta" if primary else "cta soft", href=esc(href), label=esc(label), prompt=esc(prompt))


def priority_prompt(item):
    return compose(
        "Help me move this stream of work forward: " + str(item.get("title") or ""),
        "Where it stands: " + str(item.get("status") or ""),
        "Next step: " + str(item.get("next_step") or ""),
        "Check its newest state in my Slack, email, GitHub and Notion. Then give me a short plan for today, "
        "and draft the messages I need to send.",
    )


def todo_prompt(item):
    return compose(
        "Help me with this to-do: " + str(item.get("title") or ""),
        item.get("body"),
        "Read the source to its newest message first. Tell me what is still needed from me, and draft what I "
        "need to send or write.",
    )


def wip_prompt(item):
    return compose(
        "Help me continue my work on {} ({})".format(item.get("title") or "", item.get("label") or "my project"),
        "State: " + str(item.get("state") or ""),
        "Next step: " + str(item.get("next_step") or ""),
        "Check the newest reviews, comments, checks and replies on it. Then tell me exactly what to do next, and "
        "draft any message or change I need.",
    )


def update_prompt(item):
    return compose(
        "Tell me more about this update: " + str(item.get("title") or ""),
        item.get("body"),
        "Read the source and the threads, docs and PRs it links to. Explain what changed, why, and who decided "
        "it. Tell me if it changes my work or if I must act.",
    )


def meeting_prompt(event, day):
    return compose(
        'Prepare me for my meeting "{}" on {}, {} to {}'.format(
            event.get("title") or "", day.strftime("%a %d %b"), event.get("start"), event.get("end")),
        event.get("note"),
        "Gather all the context before it starts. Read the invite (attendees, agenda and attached docs). Then "
        "search my Slack, email, Drive, Notion and GitHub for recent threads, docs, PRs and numbers about its "
        "topics and its attendees. Give me the goal of the meeting, what each attendee will likely raise, the "
        "open questions and decisions, my updates with the data to support them, and the questions I should ask.",
    )


def pill(item):
    cls = "pill active" if item.get("emphasis") else "pill"
    return '<span class="{}">{}</span>'.format(cls, esc(item.get("label") or "Work"))


def usable(items):
    return [i for i in items or [] if isinstance(i, dict) and i.get("title") and (safe_url(i.get("source_url")) or note_text(i))]


def block(title, inner, extra_class=""):
    return (
        '<section class="block {cls}"><h2>{title}</h2><div class="block-body">{inner}</div></section>'
    ).format(cls=extra_class, title=esc(title), inner=inner)


def render_push(brief):
    items = brief.get("push_forward")
    if isinstance(items, dict):
        items = [items]
    items = usable(items)
    if not items:
        return ""
    rows = "".join(
        '<li class="push">{pill}<h3>{title}</h3><p>{body}</p><div class="meta">{src}{cta}</div></li>'.format(
            pill=pill(dict(item, emphasis=True)), title=esc(item.get("title")), body=esc(item.get("body")),
            src=source_chip(item), cta=cta(item, item.get("cta_label"), "", primary=True))
        for item in items
    )
    return block("Push your work forward", '<ol class="pushes">{}</ol>'.format(rows), "push-block")


FIRST_COUNT = 3


def todo_rows(items):
    rows = []
    for item in items:
        why = '<p class="why">{}</p>'.format(esc(item["why_now"])) if item.get("why_now") else ""
        rows.append(
            '<li class="todo" data-key="{key}">'
            '<label class="check"><input type="checkbox" aria-label="Mark done"><span class="box"></span></label>'
            '<div class="item-body">{pill}<h3>{title}</h3>{why}<p>{body}</p><div class="meta">{src}{cta}</div></div>'
            "</li>".format(key=item_key(item), pill=pill(item), title=esc(item["title"]), why=why,
                           body=esc(item.get("body")), src=source_chip(item),
                           cta=cta(item, "Start with Claude", todo_prompt(item)))
        )
    return '<ol class="todos">{}</ol>'.format("".join(rows))


def render_next_meeting(brief, now):
    day = brief.get("day") or {}
    if not day.get("calendar_connected"):
        return '<div class="next-meeting"><h4>Next meeting</h4><p>Calendar is not connected.</p></div>'
    rows = []
    found = False
    for event in day_events(brief):
        if not can_plan(event):
            continue
        shown = not found and event["end"] > now
        found = found or shown
        note = '<p>{}</p>'.format(esc(event["note"])) if event.get("note") else ""
        rows.append(
            '<div class="next-event" data-end="{e}"{hidden}><span class="when">{fs} &#8211; {fe}</span>'
            '<strong>{title}</strong>{note}</div>'.format(
                e=esc(event["end"]), hidden="" if shown else " hidden", fs=fmt_time(event["start"]),
                fe=fmt_time(event["end"]), title=esc(event.get("title")), note=note))
    return '<div class="next-meeting"><h4>Next meeting</h4>{}<p class="no-next"{}>No more meetings today.</p></div>'.format(
        "".join(rows), " hidden" if found else "")


def render_first(brief, now):
    items = usable(brief.get("todos"))
    if items:
        inner = todo_rows(items[:FIRST_COUNT]) + '<p class="all-done" hidden>All done. The rest of the day is yours.</p>'
    elif brief.get("gaps"):
        inner = ('<p class="empty">No action found, but some sources could not be read. '
                 'The end of this page names them.</p>')
    else:
        inner = '<p class="empty">Nothing needs you today. Enjoy the quiet.</p>'
    return (
        '<section class="block first-block"><div><h2>Do these first</h2>{next}</div>'
        '<div class="block-body">{inner}</div></section>'
    ).format(next=render_next_meeting(brief, now), inner=inner)


def render_more_todos(brief):
    items = usable(brief.get("todos"))[FIRST_COUNT:]
    return block("More to-dos", todo_rows(items)) if items else ""


def render_priorities(brief):
    items = [p for p in brief.get("priorities") or [] if isinstance(p, dict) and p.get("title")]
    if not items:
        return ""
    rows = []
    for item in items:
        src = source_chip(item) if safe_url(item.get("source_url")) else ""
        rows.append(
            '<li class="priority"><div class="item-body"><h3>{title}</h3><p>{status}</p>'
            '<p class="next"><span>Next</span>{next}</p><div class="meta">{src}{cta}</div></div></li>'.format(
                title=esc(item["title"]), status=esc(item.get("status")), next=esc(item.get("next_step")),
                src=src, cta=cta(item, "Plan the next step", priority_prompt(item)))
        )
    return block("Top priorities", '<ol class="priorities">{}</ol>'.format("".join(rows)), "priority-block")


STAGES = {"ready": "Ready", "blocked": "Blocked", "waiting": "Waiting", "in_progress": "In progress", "draft": "Draft"}


DEPLOY_STATES = {"deployed": "Deployed", "not_deployed": "Not deployed", "paused": "Deploy paused",
                 "failed": "Deploy failed", "unknown": "Deploy unknown"}


def deploy_state(deploy):
    """A deploy counts only with a version, a link and a proof that this version contains the PR."""
    if not isinstance(deploy, dict) or not safe_url(deploy.get("url")):
        return "unknown"
    if not all(str(deploy.get(key) or "").strip() for key in ("version", "proof")):
        return "unknown"
    if deploy.get("contains_pr") == "no":
        return "not_deployed"
    if deploy.get("contains_pr") != "yes":
        return "unknown"
    result = deploy.get("result")
    if result == "succeeded":
        production = str(deploy.get("environment") or "").strip().lower()
        return "deployed" if production == "production" and deploy.get("full_rollout") is True else "unknown"
    return {"paused": "paused", "failed": "failed"}.get(result, "unknown")


def deploy_line(item):
    if "deploy" not in item:
        return ""
    state = deploy_state(item["deploy"])
    deploy = item["deploy"] if isinstance(item["deploy"], dict) else {}
    version = re.sub(r"^([0-9a-f]{7})[0-9a-f]{33}$", r"\1", str(deploy.get("version") or ""))
    place = ", ".join(str(part) for part in (deploy.get("environment"), version) if part)
    detail = ": ".join(part for part in (place, str(deploy.get("proof") or "")) if part)
    url = safe_url(deploy.get("url"))
    link = '<a class="src" href="{}" target="_blank" rel="noopener"><span class="dot" data-src="{}"></span>Deploy evidence' \
           '<span class="arrow">&#8599;</span></a>'.format(esc(url), source_key(deploy.get("source_name"))) if url else ""
    return '<p class="deploy"><span class="pill" data-deploy="{}">{}</span> {} {}</p>'.format(
        state, DEPLOY_STATES[state], esc(detail), link)


def render_in_progress(brief):
    items = usable(brief.get("in_progress"))
    if not items:
        return ""
    rows = []
    for item in items:
        stage = item.get("stage") if item.get("stage") in STAGES else "in_progress"
        state = item.get("state") or STAGES[stage]
        rows.append(
            '<li class="wip"><span class="stage" data-stage="{stage}" title="{stage_name}">{state}</span>'
            '<div class="item-body"><span class="pill">{label}</span><h3>{title}</h3>'
            '{deploy}<p class="next"><span>Next</span>{next}</p><div class="meta">{src}{cta}</div></div></li>'.format(
                deploy=deploy_line(item), stage=esc(stage), stage_name=esc(STAGES[stage]), state=esc(state), label=esc(item.get("label")),
                title=esc(item["title"]), next=esc(item.get("next_step")), src=source_chip(item),
                cta=cta(item, "Continue with Claude", wip_prompt(item)))
        )
    return block("Continue your work", '<ul class="wips">{}</ul>'.format("".join(rows)), "wip-block")


def render_updates(brief):
    items = usable(brief.get("updates"))
    if not items:
        return ""
    rows = [
        '<li class="update"><div class="item-body">{pill}<h3>{title}</h3><p>{body}</p>'
        '<div class="meta">{src}{cta}</div></div></li>'.format(
            pill=pill(item), title=esc(item["title"]), body=esc(item.get("body")), src=source_chip(item),
            cta=cta(item, "More info", update_prompt(item), fixed_label=True))
        for item in items
    ]
    return block("New updates", '<ul class="updates">{}</ul>'.format("".join(rows)))


def day_events(brief):
    events = (brief.get("day") or {}).get("events") or []
    return sorted([e for e in events if e.get("start") and e.get("end")], key=lambda e: e["start"])


def can_plan(event):
    # Briefs from before can_plan existed mark a meeting only with its prompt.
    return bool(event.get("can_plan", event.get("cta_prompt")))


def render_events(events, day):
    if not events:
        return '<p class="empty">Nothing on the calendar.</p>'
    rows = []
    for event in events:
        title = esc(event.get("title"))
        url = safe_url(event.get("url"))
        if url:
            title = '<a href="{}" target="_blank" rel="noopener">{}</a>'.format(esc(url), title)
        note = esc(event.get("note"))
        plan = ""
        if can_plan(event):
            plan = '<div class="meta">{}</div>'.format(
                cta(event, "Plan meeting", meeting_prompt(event, day), fixed_label=True))
        rows.append(
            '<li class="event" data-start="{s}" data-end="{e}"><span class="when">{fs} &#8211; {fe}</span>'
            '<span class="what">{title}</span>{note}{plan}</li>'.format(
                s=esc(event["start"]), e=esc(event["end"]), fs=fmt_time(event["start"]), fe=fmt_time(event["end"]),
                title=title, note='<span class="note">{}</span>'.format(note) if note else "", plan=plan)
        )
    return '<ul class="events">{}</ul>'.format("".join(rows))


def render_day(brief, date):
    day = brief.get("day") or {}
    if not day.get("calendar_connected"):
        return block("Your day", '<p class="empty">Calendar is not connected, so the day is not shown. '
                                 'Connect the Google Calendar connector to fill this in.</p>')
    events = day_events(brief)
    morning = [e for e in events if e["start"] < "12:00"]
    afternoon = [e for e in events if e["start"] >= "12:00"]
    inner = ('<div class="halves"><div><h4>Morning</h4>{}</div><div><h4>Afternoon</h4>{}</div></div>').format(
        render_events(morning, date), render_events(afternoon, date))
    return block("Your day", inner, "day-block")


def render_ahead(brief):
    text = (brief.get("looking_ahead") or "").strip()
    if not text:
        return ""
    return block("Looking ahead", '<p class="ahead">{}</p>'.format(esc(text)))


def render_archive(out_dir, day):
    days = sorted((p.name for p in out_dir.parent.glob("20??-??-??")
                   if p.name != day.isoformat() and (p / "index.html").exists()), reverse=True)[:10]
    if not days:
        return ""
    links = " ".join('<a href="../{d}/index.html">{label}</a>'.format(
        d=esc(d), label=esc(dt.date.fromisoformat(d).strftime("%a %d %b"))) for d in days)
    return '<p class="archive">Earlier briefs: {}</p>'.format(links)


def render_footer(brief, painting, run, scan, out_dir, day):
    sources = [s for s in brief.get("sources") or [] if safe_url(s.get("url"))]
    chips = "".join(
        '<a class="src" href="{}" target="_blank" rel="noopener"><span class="dot" data-src="{}"></span>{}</a>'.format(
            esc(s["url"]), source_key(s.get("name")), esc(s.get("name"))) for s in sources)
    count = brief.get("items_read") or 0
    lines = ['<p class="read">Read about {} items{}</p><div class="chips">{}</div>'.format(
        int(count), " from" if chips else "", chips)]
    if scan.get("previous_end") and scan["previous_end"] < scan["since"]:
        lines.append('<p class="gap">{} to {} is not in this brief. Your last brief ended before the scan window.</p>'.format(
            esc(fmt_moment(scan["previous_end"])), esc(fmt_moment(scan["since"]))))
    for gap in brief.get("gaps") or []:
        lines.append('<p class="gap">{}</p>'.format(esc(gap)))
    if painting:
        lines.append('<p class="credit">Painting: {title}, {artist}, {date}. {medium}. Art Institute of Chicago, '
                     'public domain.</p>'.format(title=esc(painting["title"]), artist=esc(painting["artist"]),
                                                 date=esc(painting["date"]), medium=esc(painting["medium"])))
    if run:
        minutes = (run.get("duration_ms") or 0) / 60000.0
        lines.append('<p class="runmeta">Made by Claude Code in {:.1f} min, {} turns.</p>'.format(
            minutes, int(run.get("num_turns") or 0)))
    lines.append(render_archive(out_dir, day))
    return "<footer>{}</footer>".format("".join(lines))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("brief")
    parser.add_argument("out_dir")
    parser.add_argument("--run", help="claude -p JSON result, for run details in the footer")
    parser.add_argument("--scan", help="the scan window: since, until and previous_end, in epoch seconds")
    parser.add_argument("--day", help="YYYY-MM-DD, defaults to today")
    args = parser.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8"))
    run = json.loads(Path(args.run).read_text(encoding="utf-8")) if args.run else None
    scan = json.loads(Path(args.scan).read_text(encoding="utf-8")) if args.scan else {}
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    day = dt.date.fromisoformat(args.day) if args.day else dt.date.today()
    now = dt.datetime.now()

    painting, iiif = painting_for(day)
    has_painting = fetch_painting(painting, iiif, out_dir / "painting.jpg")
    hero_img = '<img src="painting.jpg" alt="{}">'.format(esc(painting["title"])) if has_painting else ""

    weekday = day.strftime("%A")
    values = {
        "page_title": esc("The {} Brief - {}".format(weekday, day.strftime("%d %B").lstrip("0"))),
        "day_iso": esc(day.isoformat()),
        "weekday": esc(weekday),
        "date_line": esc(day.strftime("%A, %d %B %Y")),
        "time_line": esc(now.strftime("%I:%M %p").lstrip("0")),
        "window_line": esc("Covers {} to {}".format(fmt_moment(scan["since"]), fmt_moment(scan["until"]))) if scan else "",
        "hero_img": hero_img,
        "hero_class": "" if has_painting else "no-painting",
        "greeting": esc(brief.get("greeting")),
        "credit": esc("{}, {}, {}".format(painting["title"], painting["artist"], painting["date"])) if has_painting else "",
        "first": render_first(brief, now.strftime("%H:%M")),
        "more_todos": render_more_todos(brief),
        "push": render_push(brief),
        "priorities": render_priorities(brief),
        "in_progress": render_in_progress(brief),
        "updates": render_updates(brief),
        "day": render_day(brief, day),
        "ahead": render_ahead(brief),
        "footer": render_footer(brief, painting if has_painting else None, run, scan, out_dir, day),
        "css": (TEMPLATE_DIR / "brief.css").read_text(encoding="utf-8"),
        "js": (TEMPLATE_DIR / "brief.js").read_text(encoding="utf-8"),
    }
    page = string.Template((TEMPLATE_DIR / "brief.html").read_text(encoding="utf-8")).substitute(values)
    partial = out_dir / "index.html.part"
    partial.write_text(page, encoding="utf-8")
    partial.replace(out_dir / "index.html")
    print(out_dir / "index.html")


if __name__ == "__main__":
    main()
