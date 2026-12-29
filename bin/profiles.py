"""Read and change config/profile.md, and find which role rules of prompt/ apply to it.

Usage: profiles.py PROFILE    prints the names of the role rules (lead, product), one on each line
"""
import re
import sys

TOOLS = ["Slack", "Gmail", "GitHub", "Notion", "Google Drive", "Google Calendar"]
FOLLOWED = "People whose work I follow"
OWNED = "Decisions and launches I own"
ROLE_SECTIONS = {"lead": FOLLOWED, "product": OWNED}
HANDS_ON = "hands-on work"
KINDS = {"lead": "lead people", "product": "own a product"}
NONE = re.compile(r"(?:none|nobody|no one|no|nothing|n/?a|-)\.?", re.I)

PRODUCT_MANAGER = re.compile(
    r"\b(?:products?|project|program(?:me)?)(?:[ -]+(?:marketing|operations|ops|line|growth|strategy|portfolio|development))?[ -]+(?:manage(?:r|ment)|mgr|owner|lead(?:er)?)\b"
    r"|\b(?:[AGPST]?PM\d?|PdM|PMT|PMM|PO)\b", re.I)
PRODUCT_HEAD = re.compile(
    r"\bproducts?(?: (?:and|&) \w+)?[ -]+(?:head|director|VP)\b|\bCPT?O\b"
    r"|\b(?:manager|mgr|lead|head|director|[AES]?VP|president|chief)\b\W*(?:(?:of|for) )?(?:\w+ (?:and |& )?)?products?\b(?! (?:engineer(?:ing)?|platform|design(?:er)?|analyst|support|data|security)\b)",
    re.I)
PRODUCT_WORK = re.compile(
    r"\b(?:plan|run|own|lead|manag)\w*\s+(?:\w+\s+){0,3}?(?:(?:launch(?:es)?|roadmaps?)\b|products?(?=\s*(?:$|[^\w\s]|(?:and|or|for|in)\b)))"
    r"|\bproduct (?:management|strategy)\b|\bPRDs?\b", re.I)
LEAD_ROLE = re.compile(
    r"\b(?:manager|mgr|(?:team)?lead(?:er(?:ship)?)?|head|director|dir|president|chief|(?:co)?founder|supervisor|EM\d?|SDM|TLM?|[AD]?GM|HOD|[AES]?VPE?|V\.P|C[A-Z]{1,2}O)\b|\bengineering management\b", re.I)
LEAD_GROUP = re.compile(r"\bgroup (?:product|project|program(?:me)?|PM)\b|\bGPM\b", re.I)
LEAD_WORK = re.compile(
    r"\b(?:manag|lead)\w*\s+(?:\w+\s+){0,3}?(?:teams?|people|engineers|developers|designers|analysts)\b"
    r"|\b(?:people|team|line)[ -]manag\w+|\bdirect reports\b", re.I)


def split_sections(text):
    """Return the text before the first '## ' heading, and a list of [heading, body]."""
    parts = re.split(r"^## +(.+?)[ \t]*\n", text, flags=re.M)
    return parts[0], [[parts[i], parts[i + 1]] for i in range(1, len(parts), 2)]


def join_sections(intro, sections):
    return intro + "".join("## {}\n{}".format(heading, body) for heading, body in sections)


def is_none(body):
    """The user said that this section is not for them: "none" is its only line in the list."""
    items = re.findall(r"^[-*] +(.*?)[ \t]*$", body, re.M)
    return len(items) == 1 and bool(NONE.fullmatch(items[0]))


def field_pattern(key):
    return re.compile(r"^- " + re.escape(key) + r":[ \t]*(.*(?:\n[ \t]+\S.*)*)", re.M)


def get_field(body, key):
    match = field_pattern(key).search(body)
    if not match:
        return ""
    value = match.group(1)
    if key == "Meeting notes":
        return re.sub(r"\n[ \t]+", " ", value).strip()
    return " ".join(value.split())


def profile_field(text, key):
    """The value in `## Me`, or in any place of a profile that somebody wrote by hand."""
    me = next((body for heading, body in split_sections(text)[1] if heading == "Me"), "")
    return get_field(me, key) or get_field(text, key)


def set_field(body, key, value):
    line = "- {}: {}".format(key, value) if value else ""
    pattern = field_pattern(key)
    if pattern.search(body):
        return pattern.sub(lambda _: line, body, count=1) if line else re.sub(pattern.pattern + r"\n?", "", body, count=1, flags=re.M)
    if not line:
        return body
    kept = body.rstrip("\n")
    return "{}\n{}\n\n".format(kept, line) if kept else "\n{}\n\n".format(line)


def roles_of(role, work):
    """The role rules that fit a role and a sort of work. A person can have both. The title counts only when the work names no kind."""
    if {HANDS_ON, *KINDS.values()} & {part.strip() for part in work.lower().split(",")}:
        role = ""
    found = []
    if LEAD_ROLE.search(PRODUCT_MANAGER.sub("", role)) or LEAD_GROUP.search(role) or LEAD_WORK.search(work):
        found.append("lead")
    if PRODUCT_MANAGER.search(role) or PRODUCT_HEAD.search(role) or PRODUCT_WORK.search(work):
        found.append("product")
    return found


def roles(text):
    fit = roles_of(profile_field(text, "Role"), profile_field(text, "Work"))
    sections = dict(split_sections(text)[1])
    bodies = {role: sections.get(heading, "").strip() for role, heading in ROLE_SECTIONS.items()}
    return [role for role, body in bodies.items() if (role in fit or body) and not is_none(body)]


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as source:
        print("\n".join(roles(source.read())))
