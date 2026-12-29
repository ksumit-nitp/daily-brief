"""A copy of the repo with fake claude, osascript, open, ioreg, sleep and date commands."""
import json
import os
import shutil
import subprocess
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MONDAY = int(time.mktime((2026, 3, 16, 10, 0, 0, 0, 0, -1)))
DAY = 86400

STUBS = {
    "claude": """#!/bin/bash
if [ "$1" = --version ]; then
    printf '%s\\n' "${CLAUDE_VERSION_UNDER_TEST:-2.1.295 (Claude Code)}"
    exit 0
fi
if [ "${2:-}" = --init-only ]; then
    [ "${CLAUDE_SKIP_GUARD_STARTUP:-0}" = 1 ] && exit 0
    while [ $# -gt 1 ] && [ "$1" != --settings ]; do shift; done
    python3 - "$2" <<'PYHOOK'
import json, shlex, subprocess, sys
with open(sys.argv[1], encoding="utf-8") as source:
    command = json.load(source)["hooks"]["SessionStart"][0]["hooks"][0]["command"]
subprocess.run(shlex.split(command), check=True)
PYHOOK
    exit $?
fi
cat >"$STUB_DIR/prompt"
printf '%s\\n' "$@" >"$STUB_DIR/args"
echo run >>"$STUB_DIR/runs"
[ -n "${CLAUDE_HOOK:-}" ] && eval "$CLAUDE_HOOK"
[ "${CLAUDE_EXIT:-0}" = 0 ] || exit "$CLAUDE_EXIT"
[ -f "$STUB_DIR/result" ] && cat "$STUB_DIR/result"
exit 0
""",
    "osascript": """#!/bin/bash
[ "$1" = - ] || exit 0
shift
printf '%s\\n' "$@" >>"$STUB_DIR/popups"
printf '%s\\n' "${POPUP_ANSWER:-}"
""",
    "date": """#!/bin/bash
for arg in "$@"; do case "$arg" in -r | -j) exec /bin/date "$@" ;; esac; done
exec /bin/date -r "$FAKE_NOW" "$@"
""",
    "open": "#!/bin/bash\n",
    "ioreg": "#!/bin/bash\n",
    "sleep": "#!/bin/bash\n",
}


class Sandbox:
    def __init__(self):
        self.base = tempfile.mkdtemp(prefix="daily-brief-test-")
        self.root = os.path.join(self.base, "repo")
        self.stubs = os.path.join(self.base, "stubs")
        shutil.copytree(REPO, self.root, ignore=shutil.ignore_patterns(".git", "__pycache__", "out", "cache", "profile.md*", "local.env"))
        self.write("config/profile.md", "# Profile\n\n## Me\n\n- Name: Asha Rao\n- Role: Engineer\n")
        with open(os.path.join(self.root, "paintings", "catalog.json"), encoding="utf-8") as source:
            for painting in json.load(source)["paintings"]:
                self.write("paintings/cache/{}.jpg".format(painting["image_id"]), "x")
        os.mkdir(self.stubs)
        for name, text in STUBS.items():
            self.command(name, text)
        self.now = MONDAY
        self.result(self.sample())

    def close(self):
        shutil.rmtree(self.base)

    def command(self, name, text):
        path = os.path.join(self.stubs, name)
        with open(path, "w", encoding="utf-8") as out:
            out.write(text)
        os.chmod(path, 0o755)

    def sample(self):
        with open(os.path.join(REPO, "examples", "sample-brief.json"), encoding="utf-8") as source:
            return json.load(source)

    def result(self, brief, **extra):
        run = dict({"is_error": False, "structured_output": brief, "duration_ms": 60000, "num_turns": 3}, **extra)
        with open(os.path.join(self.stubs, "result"), "w", encoding="utf-8") as out:
            json.dump(run, out)

    def path(self, name):
        return os.path.join(self.root, name)

    def write(self, name, text):
        path = self.path(name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as out:
            out.write(text)
        return path

    def read(self, name):
        with open(self.path(name), encoding="utf-8") as source:
            return source.read()

    def stub(self, name):
        path = os.path.join(self.stubs, name)
        if not os.path.exists(path):
            return ""
        with open(path, encoding="utf-8") as source:
            return source.read()

    def exists(self, name):
        return os.path.lexists(self.path(name))

    def day(self, offset=0):
        return time.strftime("%Y-%m-%d", time.localtime(self.now + offset * DAY))

    def run(self, name, *args, **env):
        settings = dict(os.environ, PATH=self.stubs + ":" + os.environ["PATH"], STUB_DIR=self.stubs,
                        FAKE_NOW=str(self.now), HOME=self.base, BRIEF_ATTEMPTS="1")
        settings.update(env)
        return subprocess.run([self.path("bin/" + name)] + list(args), env=settings, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
