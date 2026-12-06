#!/usr/bin/env python3
"""Render a brief JSON file into a self-contained HTML page.

Usage: render.py BRIEF_JSON OUT_DIR [--run RUN_JSON] [--day YYYY-MM-DD]
"""
import argparse
import datetime as dt
import hashlib
import html
import json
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


def item_key(item):
    raw = (item.get("source_url") or "") + "|" + (item.get("title") or "")
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def fmt_time(hhmm):
    hour, minute = (int(x) for x in hhmm.split(":"))
    suffix = "AM" if hour < 12 else "PM"
    hour12 = hour % 12 or 12
    return "{}:{:02d} {}".format(hour12, minute, suffix)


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
    if not url:
        return '<span class="src">{}{}</span>'.format(dot, esc(name))
    return '<a class="src" href="{}" target="_blank" rel="noopener">{}{}<span class="arrow">&#8599;</span></a>'.format(
        esc(url), dot, esc(name)
    )


def cta(item):
    prompt = (item.get("cta_prompt") or "").strip()
    label = (item.get("cta_label") or "").strip()
    if not prompt or not label:
        return ""
    href = CLAUDE_NEW_CHAT + urllib.parse.quote(prompt, safe="")
    return (
        '<a class="cta" href="{href}" target="_blank" rel="noopener">{label}</a>'
        '<button class="copy" type="button" data-prompt="{prompt}">Copy prompt</button>'
    ).format(href=esc(href), label=esc(label), prompt=esc(prompt))


def pill(item):
    cls = "pill active" if item.get("emphasis") else "pill"
    return '<span class="{}">{}</span>'.format(cls, esc(item.get("label") or "Work"))


def usable(items):
    return [i for i in items or [] if isinstance(i, dict) and safe_url(i.get("source_url")) and i.get("title")]


def block(title, inner, extra_class=""):
    return (
        '<section class="block {cls}"><h2>{title}</h2><div class="block-body">{inner}</div></section>'
    ).format(cls=extra_class, title=esc(title), inner=inner)


def render_push(brief):
    item = brief.get("push_forward")
    if not isinstance(item, dict) or not safe_url(item.get("source_url")):
        return ""
    inner = (
        '<article class="push">{pill}<h3>{title}</h3><p>{body}</p><div class="meta">{src}{cta}</div></article>'
    ).format(pill=pill(dict(item, emphasis=True)), title=esc(item.get("title")), body=esc(item.get("body")),
             src=source_chip(item), cta=cta(item))
    return block("Push your work forward", inner, "push-block")


def render_todos(brief):
    items = usable(brief.get("todos"))
    if not items:
        return block("Top to-dos", '<p class="empty">Nothing needs you today. Enjoy the quiet.</p>')
    rows = []
    for item in items:
        rows.append(
            '<li class="todo" data-key="{key}">'
            '<label class="check"><input type="checkbox" aria-label="Mark done"><span class="box"></span></label>'
            '<div class="item-body">{pill}<h3>{title}</h3><p>{body}</p><div class="meta">{src}{cta}</div></div>'
            "</li>".format(key=item_key(item), pill=pill(item), title=esc(item["title"]),
                           body=esc(item.get("body")), src=source_chip(item), cta=cta(item))
        )
    inner = '<ol class="todos">{}</ol><p class="all-done" hidden>All done. The rest of the day is yours.</p>'.format(
        "".join(rows))
    return block("Top to-dos", inner, "todo-block")


def render_priorities(brief):
    items = [p for p in brief.get("priorities") or [] if isinstance(p, dict) and p.get("title")]
    if not items:
        return ""
    rows = []
    for item in items:
        src = source_chip(item) if safe_url(item.get("source_url")) else ""
        rows.append(
            '<li class="priority"><div class="item-body"><h3>{title}</h3><p>{status}</p>'
            '<p class="next"><span>Next</span>{next}</p>{meta}</div></li>'.format(
                title=esc(item["title"]), status=esc(item.get("status")), next=esc(item.get("next_step")),
                meta='<div class="meta">{}</div>'.format(src) if src else "")
        )
    return block("Top priorities", '<ol class="priorities">{}</ol>'.format("".join(rows)), "priority-block")


STAGES = {"ready": "Ready", "blocked": "Blocked", "waiting": "Waiting", "in_progress": "In progress", "draft": "Draft"}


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
            '<p class="next"><span>Next</span>{next}</p><div class="meta">{src}</div></div></li>'.format(
                stage=esc(stage), stage_name=esc(STAGES[stage]), state=esc(state), label=esc(item.get("label")),
                title=esc(item["title"]), next=esc(item.get("next_step")), src=source_chip(item))
        )
    return block("Continue your work", '<ul class="wips">{}</ul>'.format("".join(rows)), "wip-block")


def render_updates(brief):
    items = usable(brief.get("updates"))
    if not items:
        return ""
    rows = [
        '<li class="update"><div class="item-body">{pill}<h3>{title}</h3><p>{body}</p>'
        '<div class="meta">{src}</div></div></li>'.format(pill=pill(item), title=esc(item["title"]),
                                                         body=esc(item.get("body")), src=source_chip(item))
        for item in items
    ]
    return block("New updates", '<ul class="updates">{}</ul>'.format("".join(rows)))


def render_events(events):
    if not events:
        return '<p class="empty">Nothing on the calendar.</p>'
    rows = []
    for event in events:
        title = esc(event.get("title"))
        url = safe_url(event.get("url"))
        if url:
            title = '<a href="{}" target="_blank" rel="noopener">{}</a>'.format(esc(url), title)
        note = esc(event.get("note"))
        rows.append(
            '<li class="event" data-start="{s}" data-end="{e}"><span class="when">{fs} &#8211; {fe}</span>'
            '<span class="what">{title}</span>{note}</li>'.format(
                s=esc(event["start"]), e=esc(event["end"]), fs=fmt_time(event["start"]), fe=fmt_time(event["end"]),
                title=title, note='<span class="note">{}</span>'.format(note) if note else "")
        )
    return '<ul class="events">{}</ul>'.format("".join(rows))


def render_day(brief):
    day = brief.get("day") or {}
    if not day.get("calendar_connected"):
        return block("Your day", '<p class="empty">Calendar is not connected, so the day is not shown. '
                                 'Connect the Google Calendar connector to fill this in.</p>')
    events = sorted([e for e in day.get("events") or [] if e.get("start") and e.get("end")],
                    key=lambda e: e["start"])
    morning = [e for e in events if e["start"] < "12:00"]
    afternoon = [e for e in events if e["start"] >= "12:00"]
    inner = ('<div class="halves"><div><h4>Morning</h4>{}</div><div><h4>Afternoon</h4>{}</div></div>').format(
        render_events(morning), render_events(afternoon))
    return block("Your day", inner, "day-block")


def render_ahead(brief):
    text = (brief.get("looking_ahead") or "").strip()
    if not text:
        return ""
    return block("Looking ahead", '<p class="ahead">{}</p>'.format(esc(text)))


def render_archive(out_dir):
    days = sorted((p.name for p in out_dir.parent.iterdir()
                   if p.is_dir() and p.name != out_dir.name and (p / "index.html").exists()
                   and len(p.name) == 10), reverse=True)[:10]
    if not days:
        return ""
    links = " ".join('<a href="../{d}/index.html">{label}</a>'.format(
        d=esc(d), label=esc(dt.date.fromisoformat(d).strftime("%a %d %b"))) for d in days)
    return '<p class="archive">Earlier briefs: {}</p>'.format(links)


def render_footer(brief, painting, run, out_dir):
    sources = [s for s in brief.get("sources") or [] if safe_url(s.get("url"))]
    chips = "".join(
        '<a class="src" href="{}" target="_blank" rel="noopener"><span class="dot" data-src="{}"></span>{}</a>'.format(
            esc(s["url"]), source_key(s.get("name")), esc(s.get("name"))) for s in sources)
    count = brief.get("items_read") or 0
    lines = ['<p class="read">Read about {} items{}</p><div class="chips">{}</div>'.format(
        int(count), " from" if chips else "", chips)]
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
    lines.append(render_archive(out_dir))
    return "<footer>{}</footer>".format("".join(lines))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("brief")
    parser.add_argument("out_dir")
    parser.add_argument("--run", help="claude -p JSON result, for run details in the footer")
    parser.add_argument("--day", help="YYYY-MM-DD, defaults to today")
    args = parser.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8"))
    run = json.loads(Path(args.run).read_text(encoding="utf-8")) if args.run else None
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
        "hero_img": hero_img,
        "hero_class": "" if has_painting else "no-painting",
        "greeting": esc(brief.get("greeting")),
        "credit": esc("{}, {}, {}".format(painting["title"], painting["artist"], painting["date"])) if has_painting else "",
        "push": render_push(brief),
        "priorities": render_priorities(brief),
        "todos": render_todos(brief),
        "in_progress": render_in_progress(brief),
        "updates": render_updates(brief),
        "day": render_day(brief),
        "ahead": render_ahead(brief),
        "footer": render_footer(brief, painting if has_painting else None, run, out_dir),
        "css": (TEMPLATE_DIR / "brief.css").read_text(encoding="utf-8"),
        "js": (TEMPLATE_DIR / "brief.js").read_text(encoding="utf-8"),
    }
    page = string.Template((TEMPLATE_DIR / "brief.html").read_text(encoding="utf-8")).substitute(values)
    (out_dir / "index.html").write_text(page, encoding="utf-8")
    print(out_dir / "index.html")


if __name__ == "__main__":
    main()
