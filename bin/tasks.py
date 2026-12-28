"""Keep each task of a brief in one section, and find what two sections repeat."""
import re

SECTIONS = {"todos": "Today", "in_progress": "My work", "updates": "What changed"}
GITHUB = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/(?:pull|issues)/(\d+)")
TRACKER = re.compile(r"https://[^/]+/(?:browse|issue|[\w-]+/issue)/([A-Z][A-Z0-9]+-\d+)")
TICKET = re.compile(r"[A-Z][A-Z0-9]+-\d+")
TITLE_TICKET = re.compile(r"(?<![\w/-])(?!(?:UTF|UTC|SHA|AES|GPT|ISO|RFC|HTTP|FY)-)[A-Z]{2,}[A-Z0-9]*-\d+(?![\w-])")
REPO_REF = re.compile(r"[\w.-]+/[\w.-]+#\d+")


def task_id(item):
    return str(item.get("task_id") or "").strip().lower()


def links(item):
    """The supporting links of an item, without its own source and without repeats."""
    seen, found = {item.get("source_url")}, []
    for link in item.get("evidence") or []:
        if isinstance(link, dict) and link.get("url") and link["url"] not in seen:
            seen.add(link["url"])
            found.append(link)
    return found


def refs(item):
    """The PRs (owner/repo#1), tickets (ABC-1) and transcript times that an item is about."""
    found = set(TITLE_TICKET.findall(str(item.get("title") or "")))
    for ref in item.get("refs") or []:
        ref = str(ref).strip()
        if REPO_REF.fullmatch(ref):
            found.add(ref.lower())
        elif TICKET.fullmatch(ref.upper()):
            found.add(ref.upper())
    for url in [item.get("source_url")] + [link["url"] for link in links(item)]:
        found.update("{}#{}".format(repo.lower(), number) for repo, number in GITHUB.findall(str(url or "")))
        found.update(TRACKER.findall(str(url or "")))
    note = item.get("meeting_note")
    if isinstance(note, dict) and note.get("file") and note.get("time"):
        found.add("{} {}".format(note["file"], note["time"]))
    return found


def one_place(sections):
    """Return the sections with each task only in the first one that has it, and the items that were joined to it.

    Two items of the same section always stay, so a wrong task_id cannot hide an action.
    """
    owners, result, joined = {}, {}, []
    for name, title in SECTIONS.items():
        kept = []
        for item in sections.get(name) or []:
            owner = owners.get(task_id(item))
            if owner is None:
                kept.append(dict(item))
                continue
            own_link = [{"name": item.get("source_name"), "url": item["source_url"]}] if item.get("source_url") else []
            owner["evidence"] = (owner.get("evidence") or []) + own_link + (item.get("evidence") or [])
            if owner.get("deploy") and isinstance(item.get("deploy"), dict) and item["deploy"].get("url"):
                owner["evidence"].append({"name": "Deploy evidence", "url": item["deploy"]["url"]})
            for key in ("meeting_note", "deploy"):
                if item.get(key):
                    owner.setdefault(key, item[key])
            dates = [str(entry["asked_on"]) for entry in (owner, item) if entry.get("asked_on")]
            if dates:
                owner["asked_on"] = min(dates)
            joined.append((owner, title, item))
        for item in kept:
            if task_id(item):
                owners.setdefault(task_id(item), item)
        result[name] = kept
    return result, joined


def repeats(sections):
    """List each task_id that two items have, and each PR, ticket or transcript time that two sections name: (key, [(section, title), ...])."""
    places, found = {}, []
    for name, title in SECTIONS.items():
        for item in sections.get(name) or []:
            for key in sorted(refs(item)) + (["task " + task_id(item)] if task_id(item) else []):
                places.setdefault(key, []).append((title, item.get("title")))
    for key, items in places.items():
        if len(items if key.startswith("task ") else {title for title, _ in items}) > 1:
            found.append((key, items))
    return found
