#!/usr/bin/env python3
"""Render a brief JSON file into a self-contained HTML page.

Usage: render.py BRIEF_JSON OUT_DIR [--scan SCAN_JSON] [--day YYYY-MM-DD] [--marks-server JSON]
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

import tasks
import unread

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = ROOT / "template"
PAINTINGS_DIR = ROOT / "paintings"
CLAUDE_NEW_CHAT = "https://claude.ai/new?q="
KNOWN_SOURCES = {"slack", "gmail", "github", "notion", "googledrive", "drive", "googlecalendar", "calendar", "jira", "confluence"}


def esc(value):
    return html.escape(str(value or ""), quote=True)


def safe_url(value):
    url = str(value or "").strip()
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return ""
    return url if parts.scheme == "https" and parts.netloc else ""


def source_key(name):
    key = "".join(ch for ch in str(name or "").lower() if ch.isalnum())
    return key if key in KNOWN_SOURCES else "other"


def link_key(link):
    host = urllib.parse.urlsplit(link["url"]).netloc
    for part, key in (("slack.com", "slack"), ("mail.google.com", "gmail"), ("github.com", "github"), ("notion", "notion"),
                      ("docs.google.com", "drive"), ("drive.google.com", "drive"), ("calendar.google.com", "calendar")):
        if part in host:
            return key
    return link.get("name")


def note_text(item):
    """Name the meeting, day and time of a meeting_note, or return an empty string if it is not usable."""
    note = item.get("meeting_note")
    if not isinstance(note, dict) or not all(str(note.get(key) or "").strip() for key in ("meeting", "file")):
        return ""
    day = parse_day(note.get("date"))
    parts = [str(note["meeting"]), "{} {}".format(day.strftime("%a"), fmt_day(day)) if day else str(note.get("date") or ""), str(note.get("time") or "")]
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


def parse_day(text):
    try:
        return dt.date.fromisoformat(str(text))
    except ValueError:
        return None


def fmt_day(date):
    return date.strftime("%d %b").lstrip("0")


def fmt_moment(epoch):
    moment = dt.datetime.fromtimestamp(epoch)
    return "{} {}, {}".format(moment.strftime("%a"), fmt_day(moment), fmt_time(moment.strftime("%H:%M")))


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


def link_chip(url, name, key):
    return '<a class="src" href="{}" target="_blank" rel="noopener"><span class="dot" data-src="{}"></span>{}' \
           '<span class="arrow">&#8599;</span></a>'.format(esc(url), source_key(key), esc(name))


def supporting(item):
    return [link for link in tasks.links(item) if safe_url(link["url"])]


def source_chip(item):
    url = safe_url(item.get("source_url"))
    name = item.get("source_name") or "Source"
    dot = '<span class="dot" data-src="{}"></span>'.format(source_key(name))
    note = note_text(item)
    note_chip = '<span class="src" title="{}"><span class="dot"></span>{}</span>'.format(
        esc(item["meeting_note"].get("file")), esc(note)) if note else ""
    chips = link_chip(url, name, name) + note_chip if url else note_chip or '<span class="src">{}{}</span>'.format(dot, esc(name))
    return chips + "".join(link_chip(link["url"], link.get("name") or "Link", link_key(link)) for link in supporting(item))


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
    if not fixed_label and "claude" not in label.lower():
        label += " with Claude"
    url = safe_url(item.get("source_url") or item.get("url"))
    note = note_text(item)
    sources = [url] if url else ["my notes of " + note] if note else []
    sources += [link["url"] for link in supporting(item)]
    if sources:
        prompt = "{} Source: {}".format(sentence(prompt), " ".join(sources))
    href = CLAUDE_NEW_CHAT + urllib.parse.quote(prompt, safe="")
    return (
        '<span class="ask"><a class="{cls}" href="{href}" target="_blank" rel="noopener" title="Opens a new Claude chat with this request">{label}</a>'
        '<button class="copy" type="button" data-prompt="{prompt}">Copy prompt</button></span>'
    ).format(cls="cta" if primary else "cta soft", href=esc(href), label=esc(label), prompt=esc(prompt))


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


def more(count, noun, inner):
    return '<details class="more"><summary>{} more{}</summary>{}</details>'.format(count, noun, inner) if count > 0 else ""


FIRST_COUNT = 3
ACTION_COUNT = 30
KINDS = {"reply": "Reply and confirm", "review": "Review", "pick_up": "Pick up", "follow_up": "Follow up"}
PROJECT_COUNT = 8
OPEN_COUNT = 3
GAP_COUNT = 2
UPDATE_COUNT = 5


def waiting_since(item, day):
    asked = parse_day(item.get("asked_on"))
    if not asked or asked >= day:
        return ""
    return "Waiting since {}{}".format(fmt_day(asked), "" if asked.year == day.year else asked.strftime(" %Y"))


def day_name(iso, today):
    """Wed 18 Mar, with the year when it is not the year of today."""
    named = parse_day(iso)
    return "{} {}{}".format(named.strftime("%a"), fmt_day(named), "" if named.year == today.year else named.strftime(" %Y"))


NOT_CHECKED = '<p class="similar">Not checked today, because its source could not be read.</p>'


def is_put_back(item):
    """The user wants to see this action, and the brief left it out."""
    return bool((item.get("note") or {}).get("put_back"))


def reason(item, day):
    if not is_put_back(item):
        return str(item.get("why_now") or "")
    if item["note"]["state"] == "again":
        return "You asked for it again"
    until = item["note"]["until"]
    return "You snoozed it until {}".format("today" if until == day.isoformat() else day_name(until, day))


def mark_line(item, day):
    again, note = item.get("reopened"), item.get("note")
    lines = []
    if isinstance(again, dict) and again.get("why"):
        since = parse_day(again.get("on"))
        lines.append('<p class="changed"><span>Open again{}</span>{}</p>'.format(", " + fmt_day(since) if since else "", esc(again["why"])))
    marked = fmt_day(dt.date.fromtimestamp(note["at"])) if note else ""
    if is_put_back(item):
        lines.append('<p class="similar">The brief did not check this again. You {} on {}.{}</p>'.format(
            "asked for it" if note["state"] == "again" else "snoozed it", marked,
            " The earlier page said: {}.".format(esc(str(item["why_now"]).rstrip("."))) if item.get("why_now") else ""))
        return "".join(lines)
    lines += [NOT_CHECKED] if item.get("not_checked") else []
    if note:
        clicked = {"done": "marked this as done", "snoozed": "marked this to see later", "again": "asked for this again"}[note["state"]]
        lines.append('<p class="similar">On {} you {}: {}. It can be the same task.</p>'.format(marked, clicked, esc(note["title"])))
    return "".join(lines)


def todo_rows(items, day, show_kind=False):
    rows = []
    for item in items:
        reasons = [reason(item, day), waiting_since(item, day)]
        why = "".join('<span>{}</span>'.format(esc(reason)) for reason in reasons if reason)
        rows.append(
            '<li class="todo" data-key="{key}" data-task="{task}">'
            '<label class="check"><input type="checkbox" aria-label="Mark done"><span class="box"></span></label>'
            '<div class="item-body">{pill}{kind}<h3>{title}</h3>{why}{mark}<p>{body}</p>{deploy}<div class="meta">{src}{cta}</div></div>'
            "</li>".format(key=item_key(item), task=esc(tasks.task_id(item)), pill=pill(item), mark=mark_line(item, day),
                           kind='<span class="kind">{}</span>'.format(KINDS[item["kind"]]) if show_kind and item.get("kind") in KINDS else "",
                           title=esc(item["title"]),
                           why='<p class="why">{}</p>'.format(why) if why else "", body=esc(item.get("body")), deploy=deploy_line(item),
                           src=source_chip(item), cta=cta(item, "Start with Claude", todo_prompt(item), primary=True))
        )
    return '<ol class="todos">{}</ol>'.format("".join(rows))


def render_meetings(brief, now, day):
    calendar = brief.get("day") or {}
    ahead = (brief.get("looking_ahead") or "").strip()
    ahead = '<p class="ahead">{}</p>'.format(esc(ahead)) if ahead else ""
    if not calendar.get("calendar_connected"):
        return '<div class="meetings"><h4>Meetings</h4><p>Calendar is not connected.</p>{}</div>'.format(ahead)
    held_on = max(parse_day(calendar.get("date")) or day, day)
    is_today = held_on == day
    rows = []
    found = False
    for event in filter(can_plan, day_events(brief)):
        past = is_today and event["end"] <= now
        state = " past" if past else "" if found else " is-next"
        found = found or not past
        rows.append(
            '<li class="event{state}" data-start="{s}" data-end="{e}"><span class="when">{fs} &#8211; {fe}</span>'
            '<span class="what">{title}</span>{note}{plan}</li>'.format(
                state=state, s=esc(event["start"]), e=esc(event["end"]), fs=fmt_time(event["start"]), fe=fmt_time(event["end"]),
                title=event_title(event), note='<span class="note">{}</span>'.format(esc(event["note"])) if event.get("note") else "",
                plan=plan_button(event, held_on)))
    return '<div class="meetings"><h4>Meetings{on}</h4>{rows}<p class="no-next"{hidden}>{none}</p>{ahead}</div>'.format(
        on="" if is_today else ", {} {}".format(held_on.strftime("%a"), fmt_day(held_on)),
        rows='<ul class="events" data-day="{}">{}</ul>'.format(held_on.isoformat(), "".join(rows)) if rows else "",
        hidden=" hidden" if found else "", none="No more meetings today." if rows or is_today else "No meetings.", ahead=ahead)


def window(scan):
    return "Covers {} to {}".format(fmt_moment(scan["since"]), fmt_moment(scan["until"]))


def gap_lines(brief, scan):
    """One line for each source that is not fully read, with the time when that is before the scan window."""
    since = scan.get("since", 0)
    starts = {name.lower(): (name, start) for name, start in (scan.get("unread") or {}).items()}
    lines = []
    for gap in filter(None, brief.get("gaps") or []):
        _, start = starts.pop(str(unread.name_of(gap)).lower(), ("", since))
        lines.append(compose(gap, "Not fully read since " + fmt_moment(start) if start < since else ""))
    return lines + ["{}: not confirmed as read since {}.".format(name, fmt_moment(start)) for name, start in starts.values()]


def render_coverage(brief, scan):
    lines = []
    if scan:
        lines.append('<p class="window">{}</p>'.format(esc(window(scan))))
    if scan.get("previous_end") and scan["previous_end"] < scan["since"]:
        lines.append('<p class="gap">{} to {} is not in this brief. Your last brief ended before the scan window.</p>'.format(
            esc(fmt_moment(scan["previous_end"])), esc(fmt_moment(scan["since"]))))
    if (scan.get("marks") or {}).get("failed"):
        lines.append('<p class="gap">Your Done and Snooze clicks could not be read, so a snoozed action can be missing here. '
                     'To repair this, run: daily-brief install</p>')
    if scan.get("not_read"):
        lines.append('<p class="gap">Your brief of {} could not be read, so an older request can be missing here.</p>'.format(
            esc(fmt_day(dt.date.fromisoformat(scan["not_read"])))))
    for name, (start, end) in (scan.get("lost") or {}).items():
        lines.append('<p class="gap">{}: {} to {} is not in any brief. It was too old when this source worked again.</p>'.format(
            esc(name), esc(fmt_moment(start)), esc(fmt_moment(end))))
    for name, start in (scan.get("dropped") or {}).items():
        lines.append('<p class="gap">{}: not read since {}. Your profile does not name it any more.</p>'.format(esc(name), esc(fmt_moment(start))))
    gaps = gap_lines(brief, scan)
    if len(gaps) > GAP_COUNT:
        names = ", ".join(gap.split(":")[0] for gap in gaps)
        lines.append('<details class="gap"><summary><strong>Not fully checked:</strong> {}</summary>{}</details>'.format(
            esc(names), "".join("<p>{}</p>".format(esc(gap)) for gap in gaps)))
    else:
        lines += ['<p class="gap"><strong>Not fully checked:</strong> {}</p>'.format(esc(gap)) for gap in gaps]
    return '<div class="coverage">{}</div>'.format("".join(lines)) if lines else ""


def action_groups(items, day):
    names = dict(KINDS, other="Other")
    groups = {kind: [] for kind in names}
    for item in items:
        groups[item.get("kind") if item.get("kind") in KINDS else "other"].append(item)
    return "".join(
        '<details class="more group"><summary>{}<span class="count">{}</span></summary>{}</details>'.format(
            names[kind], len(group), todo_rows(group, day)) for kind, group in groups.items() if group)


def render_today(brief, now, day, scan):
    items, coverage = usable(brief.get("todos")), render_coverage(brief, scan)
    if items:
        inner = "<h4>Do first</h4>" + todo_rows(items[:FIRST_COUNT], day, show_kind=True) + \
            action_groups(items[FIRST_COUNT:ACTION_COUNT], day)
        if items[ACTION_COUNT:]:
            inner += '<details class="over"><summary>{} more after the first {}</summary>{}</details>'.format(
                len(items) - ACTION_COUNT, ACTION_COUNT, todo_rows(items[ACTION_COUNT:], day, show_kind=True))
        inner += '<p class="all-done" hidden>All done. The rest of the day is yours.</p>'
    elif 'class="gap"' in coverage:
        inner = '<p class="empty">No action found, but not everything could be read. The missing parts are named above.</p>'
    elif (scan.get("marks") or {}).get("gone"):
        inner = '<p class="empty">Nothing needs you today. The end of the page names what was on your last one.</p>'
    else:
        inner = '<p class="empty">Nothing needs you today. Enjoy the quiet.</p>'
    return (
        '<section class="block today-block">{coverage}<div><div class="today-head"><h2>Today</h2><button type="button" class="expand" hidden>Expand all</button></div>{meetings}</div>'
        '<div class="block-body">{inner}</div></section>'
    ).format(coverage=coverage, meetings=render_meetings(brief, now, day), inner=inner)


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


def work_row(item):
    stage = work_stage(item)
    notes = "".join('<p class="{}"><span>{}</span>{}</p>'.format(cls, name, esc(item[key])) for key, cls, name in (
        ("changed", "changed", "Changed"), ("blocker", "blocker", "Blocked by")) if item.get(key))
    notes += NOT_CHECKED if item.get("not_checked") else ""
    return (
        '<li class="wip"><span class="stage" data-stage="{stage}" title="{stage_name}">{state}</span>'
        '<div class="item-body"><h3>{title}</h3>{notes}{deploy}<p class="next"><span>Next</span>{next}</p>'
        '<div class="meta">{src}{cta}</div></div></li>').format(
            stage=esc(stage), stage_name=esc(STAGES[stage]), state=esc(item.get("state") or STAGES[stage]),
            title=esc(item["title"]), notes=notes, deploy=deploy_line(item), next=esc(item.get("next_step")),
            src=source_chip(item), cta=cta(item, "Continue with Claude", wip_prompt(item)))


def work_stage(item):
    return item.get("stage") if item.get("stage") in STAGES else "in_progress"


def urgency(item):
    """0: blocked, 1: changed, 2: neither."""
    stopped_deploy = "deploy" in item and deploy_state(item["deploy"]) in ("failed", "paused")
    if item.get("blocker") or work_stage(item) == "blocked" or stopped_deploy:
        return 0
    return 1 if item.get("changed") else 2


def work_rows(items):
    return '<ul class="wips">{}</ul>'.format("".join(map(work_row, items)))


def render_project(items, is_open):
    first = [item for item in sorted(items, key=urgency) if urgency(item) < 2][:OPEN_COUNT]
    rest = [item for item in items if item not in first]
    if len(items) == 1:
        state = items[0].get("state") or STAGES[work_stage(items[0])]
    else:
        stages = [work_stage(item) for item in items]
        state = ", ".join("{} {}".format(stages.count(stage), name.lower()) for stage, name in STAGES.items() if stage in stages)
    tag = ("Blocked", "Changed", "")[min(map(urgency, items))]
    return (
        '<details class="project"{opened}><summary><h3>{name}</h3>{tag}<span class="project-state">{state}</span></summary>'
        '{rows}</details>').format(
            opened=" open" if is_open else "", name=esc(items[0].get("label") or "Work"), state=esc(state),
            tag='<span class="tag" data-tag="{}">{}</span>'.format(tag.lower(), tag) if tag else "",
            rows=work_rows(first) + more(len(rest), "", work_rows(rest)) if first else work_rows(rest))


def render_in_progress(brief):
    projects = {}
    for item in usable(brief.get("in_progress")):
        projects.setdefault(" ".join(str(item.get("label") or "Work").casefold().split()), []).append(item)
    if not projects:
        return ""
    groups = list(projects.values())
    level = {id(group): min(map(urgency, group)) for group in groups}
    to_open = [id(group) for group in sorted(groups[:PROJECT_COUNT], key=lambda group: level[id(group)]) if level[id(group)] < 2]
    rows = [render_project(group, id(group) in to_open[:OPEN_COUNT]) for group in groups]
    rest = groups[PROJECT_COUNT:]
    blocked = sum(level[id(group)] == 0 for group in rest)
    noun = (" project" if len(rest) == 1 else " projects") + (", {} blocked".format(blocked) if blocked else "")
    return block("My work", "".join(rows[:PROJECT_COUNT]) + more(len(rest), noun, "".join(rows[PROJECT_COUNT:])), "work-block")


def update_rows(items):
    return '<ul class="updates">{}</ul>'.format("".join(
        '<li class="update"><div class="item-body">{pill}<h3>{title}</h3><p>{body}</p>{matters}'
        '<div class="meta">{src}{cta}</div></div></li>'.format(
            pill=pill(item), title=esc(item["title"]), body=esc(item.get("body")),
            matters='<p class="matters"><span>Why it matters</span>{}</p>'.format(esc(item["why_it_matters"]))
                    if item.get("why_it_matters") else "",
            src=source_chip(item), cta=cta(item, "More info", update_prompt(item), fixed_label=True))
        for item in items))


def render_updates(brief):
    items = usable(brief.get("updates"))
    if not items:
        return ""
    rest = items[UPDATE_COUNT:]
    return block("What changed", update_rows(items[:UPDATE_COUNT]) + more(len(rest), "", update_rows(rest)))


def day_events(brief):
    events = (brief.get("day") or {}).get("events") or []
    return sorted([e for e in events if e.get("start") and e.get("end")], key=lambda e: e["start"])


def can_plan(event):
    # Briefs from before can_plan existed mark a meeting only with its prompt.
    return bool(event.get("can_plan", event.get("cta_prompt")))


def event_title(event):
    url = safe_url(event.get("url"))
    title = esc(event.get("title"))
    return '<a href="{}" target="_blank" rel="noopener">{}</a>'.format(esc(url), title) if url else title


def plan_button(event, day):
    if not can_plan(event):
        return ""
    return '<div class="meta">{}</div>'.format(cta(event, "Plan meeting", meeting_prompt(event, day), fixed_label=True))


def render_archive(out_dir, day):
    days = sorted((p.name for p in out_dir.parent.glob("20??-??-??")
                   if p.name != day.isoformat() and (p / "index.html").exists()), reverse=True)[:10]
    if not days:
        return ""
    links = " ".join('<a href="../{d}/index.html">{label}</a>'.format(
        d=esc(d), label=esc(dt.date.fromisoformat(d).strftime("%a %d %b"))) for d in days)
    return '<p class="archive">Earlier briefs: {}</p>'.format(links)


def model_name(model):
    """claude-opus-5-6 becomes Opus 5.6."""
    parts = re.match(r"(?:claude-)?([a-z]+)((?:-\d{1,2}(?!\d)){0,2})", model)
    return " ".join([parts.group(1).capitalize(), parts.group(2).strip("-").replace("-", ".")]).strip() if parts else model


def mark_lines(marks, day):
    """Name each action that is not shown because of a click of the user, and each task of the last page that is gone."""
    def named(html, mark):
        return '<p class="marked">{} <button class="show-again" type="button" data-task="{}" hidden>Show it in the next brief</button></p>'.format(
            html, esc(mark["task"]))

    def line(text, mark):
        now = mark["item"]["title"]
        return named("{}: {}.{}{}".format(text, esc(mark["title"]), "" if now == mark["title"] else " Now it is: {}.".format(esc(now)),
                                          " {}".format(esc(mark["why"])) if mark.get("why") else ""), mark)

    def done_on(mark):
        return "Not shown, because you marked it as done on {}".format(fmt_day(dt.date.fromtimestamp(mark["at"])))

    lines = [line("Snoozed until {}".format(day_name(mark["until"], day)) if mark["state"] == "snoozed" else done_on(mark), mark)
            for mark in marks.get("hidden") or []]
    lines += [line("You wanted to see this now, but it is closed", mark) for mark in marks.get("closed") or []]
    done = marks.get("done") or []
    if done:
        lines.append('<details class="marked-done"><summary>Not shown, because you marked them as done: {}</summary>{}</details>'.format(
            len(done), "".join(line(done_on(mark), mark) for mark in done)))
    missing, joined = [], []
    for mark in marks.get("gone") or []:
        see = " See: {}.".format(esc(mark["now_in"])) if mark.get("now_in") else ""
        (joined if see else missing).append(named(esc(mark["title"]) + " " + source_chip(mark["item"]) + see, mark))
    for text, group in (("On your last page, but not on this one", missing), ("On your last page. Another item here has the same PR, ticket or meeting note", joined)):
        if group:
            lines.append('<details class="marked-done"><summary>{}: {}</summary>{}</details>'.format(text, len(group), "".join(group)))
    return lines


def render_footer(brief, painting, scan, repeats, out_dir, day):
    sources = [s for s in brief.get("sources") or [] if safe_url(s.get("url"))]
    chips = "".join(
        '<a class="src" href="{}" target="_blank" rel="noopener"><span class="dot" data-src="{}"></span>{}</a>'.format(
            esc(s["url"]), source_key(s.get("name")), esc(s.get("name"))) for s in sources)
    count = brief.get("items_read") or 0
    lines = ['<p class="read">Read about {} items{}</p><div class="chips">{}</div>'.format(
        int(count), " from" if chips else "", chips)]
    reviews = int(brief.get("github_only_reviews") or 0)
    if reviews:
        lines.append('<p class="read"><a href="https://github.com/pulls/review-requested" target="_blank" rel="noopener">{} PR{}</a> '
                     'for your review only on GitHub</p>'.format(reviews, "" if reviews == 1 else "s"))
    lines += mark_lines(scan.get("marks") or {}, day)
    for key, places in repeats:
        lines.append('<p class="repeat">Possible repeat of {}: {}</p>'.format(
            esc(key), esc("; ".join("{} in {}".format(title, section) for section, title in places))))
    if painting:
        lines.append('<p class="credit">Painting: {title}, {artist}, {date}. {medium}. Art Institute of Chicago, '
                     'public domain.</p>'.format(title=esc(painting["title"]), artist=esc(painting["artist"]),
                                                 date=esc(painting["date"]), medium=esc(painting["medium"])))
    if scan.get("finished"):
        model = " with {}".format(model_name(scan["model"])) if scan.get("model") else ""
        effort = ", {} effort,".format(scan["effort"]) if model and scan.get("effort") else ""
        cost = ", for about ${:.2f}".format(scan["cost_usd"]) if scan.get("cost_usd") else ""
        lines.append('<p class="runmeta">Made by Claude Code{} in {:.1f} min{}. {}.</p>'.format(
            esc(model + effort), (scan["finished"] - scan["until"]) / 60.0, cost, esc(window(scan))))
    lines.append(render_archive(out_dir, day))
    return "<footer>{}</footer>".format("".join(lines))


def read_server(path):
    """The port and the token of bin/marks-server, or None: a page without them can still show the brief."""
    try:
        server = json.loads(Path(path).read_text(encoding="utf-8"))
        return {"port": int(server["port"]), "token": str(server["token"])}
    except (OSError, ValueError, TypeError, KeyError):
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("brief")
    parser.add_argument("out_dir")
    parser.add_argument("--scan", help="since, until, previous_end and finished, in epoch seconds")
    parser.add_argument("--day", help="YYYY-MM-DD, defaults to today")
    parser.add_argument("--expanded", action="store_true", help="open all folds when the page loads")
    parser.add_argument("--marks-server", help="the port and the token of bin/marks-server, which saves Done and Snooze")
    args = parser.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8"))
    brief.update({name: usable(brief.get(name)) for name in tasks.SECTIONS})
    repeats = tasks.repeats(brief)
    for key, places in repeats:
        print("possible repeat of {}: {}".format(key, places), file=sys.stderr)
    scan = json.loads(Path(args.scan).read_text(encoding="utf-8")) if args.scan else {}
    for item in brief["todos"]:
        item["note"] = ((scan.get("marks") or {}).get("notes") or {}).get(tasks.task_id(item))
    server = read_server(args.marks_server) if args.marks_server else None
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
        "view": "expanded" if args.expanded else "compact",
        "marks": esc(json.dumps(server)) if server else "",
        "connect_src": "; connect-src http://127.0.0.1:{:d}".format(server["port"]) if server else "",
        "weekday": esc(weekday),
        "date_line": esc(day.strftime("%A, %d %B %Y")),
        "time_line": esc(now.strftime("%I:%M %p").lstrip("0")),
        "hero_img": hero_img,
        "hero_class": "" if has_painting else "no-painting",
        "greeting": esc(brief.get("greeting")),
        "credit": esc("{}, {}, {}".format(painting["title"], painting["artist"], painting["date"])) if has_painting else "",
        "today": render_today(brief, now.strftime("%H:%M"), day, scan),
        "work": render_in_progress(brief),
        "changed": render_updates(brief),
        "footer": render_footer(brief, painting if has_painting else None, scan, repeats, out_dir, day),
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
