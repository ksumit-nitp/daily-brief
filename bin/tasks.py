"""Find what a brief repeats."""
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
        if isinstance(link, dict) and isinstance(link.get("url"), str) and link["url"] and link["url"] not in seen:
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


def repeats(sections):
    """List each task_id that two items have, and each PR, ticket or transcript time that two sections name: (keys, [(section, title), ...])."""
    places, found = {}, {}
    for name, title in SECTIONS.items():
        for item in sections.get(name) or []:
            for key in sorted(refs(item)) + (["task " + task_id(item)] if task_id(item) else []):
                places.setdefault(key, []).append((title, item.get("title")))
    for key, items in places.items():
        if len(items if key.startswith("task ") else {title for title, _ in items}) > 1:
            found.setdefault(tuple(items), []).append(key)
    return [(" and ".join(keys), list(items)) for items, keys in found.items()]
