// Run with: node --test tests/expand_button.test.js
const { test } = require("node:test");
const assert = require("node:assert");
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const vm = require("node:vm");

const root = path.join(__dirname, "..");
const script = fs.readFileSync(path.join(root, "template", "brief.js"), "utf8");

function load(view, details) {
  const folds = details.map(({ classes, open }) => ({ classes, open, addEventListener(type, handler) { this.toggled = handler; } }));
  const button = { hidden: true, textContent: "", addEventListener(type, handler) { this.click = handler; } };
  const hasClass = (selector) => ({ classes }) => selector.split(",").some((part) => classes.includes(part.trim().slice(1)));
  vm.runInNewContext(script, {
    document: {
      body: { getAttribute: (name) => (name === "data-view" ? view : "2026-03-16") },
      querySelectorAll: (selector) => folds.filter(hasClass(selector)),
      querySelector: (selector) => (selector === ".expand" ? button : null),
    },
    navigator: {},
    window: {},
    localStorage: {},
    setInterval() {},
    Date,
    Promise,
  });
  return { button, folds, state: () => folds.map((fold) => fold.open), closed: () => folds.filter((fold) => !fold.open).map((fold) => fold.classes.join(" ")) };
}

function groups(...open) {
  return open.map((isOpen) => ({ classes: ["more"], open: isOpen }));
}

function renderedFolds(brief) {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "daily-brief-"));
  try {
    const source = path.join(folder, "brief.json");
    fs.writeFileSync(source, JSON.stringify(brief));
    const code = "import render; render.fetch_painting = lambda *a: False; render.main()";
    const done = spawnSync("python3", ["-c", code, source, folder, "--day", "2026-03-16"],
      { env: { ...process.env, PYTHONPATH: path.join(root, "bin") }, encoding: "utf8" });
    assert.equal(done.status, 0, done.stderr);
    const html = fs.readFileSync(path.join(folder, "index.html"), "utf8");
    return [...html.matchAll(/<details class="([^"]*)"( open)?/g)].map(([, classes, open]) => ({ classes: classes.split(" "), open: Boolean(open) }));
  } finally {
    fs.rmSync(folder, { recursive: true });
  }
}

const item = (title, extra) => ({ label: "Checkout", title, body: "Text", source_url: "https://example.com/1", source_name: "Slack", ...extra });
const list = (count, make) => Array.from({ length: count }, (_, index) => make(index + 1));
const BUSY_DAY = {
  todos: list(31, (n) => item(`Action ${n}`, { why_now: "Today", kind: n % 2 ? "reply" : "review" })),
  in_progress: list(9, (n) => item(`Work ${n}`, { label: `Project ${n}`, stage: "in_progress", state: "Open", next_step: "Next" })),
  updates: list(6, (n) => item(`Update ${n}`, { why_it_matters: "It matters" })),
  day: { calendar_connected: false, events: [] },
  gaps: ["Gmail: failed", "Notion: failed", "Slack: failed"],
};

test("one click opens every fold, and the next click closes them", () => {
  const { button, state } = load("compact", groups(true, false, false));
  assert.equal(button.hidden, false);
  assert.equal(button.textContent, "Expand all");
  button.click();
  assert.deepEqual(state(), [true, true, true]);
  assert.equal(button.textContent, "Collapse all");
  button.click();
  assert.deepEqual(state(), [false, false, false]);
  assert.equal(button.textContent, "Expand all");
});

test("on a rendered page, one click opens all items, also the actions after the first 30", () => {
  const details = renderedFolds(BUSY_DAY);
  assert.deepEqual([...new Set(details.map(({ classes }) => classes.join(" ")))].sort(), ["gap", "more", "more group", "over", "project"]);
  const { button, closed } = load("compact", details);
  button.click();
  assert.deepEqual(closed(), ["gap"]);
  assert.equal(button.textContent, "Collapse all");
  assert.deepEqual(load("expanded", details).closed(), ["gap"]);
});

test("the expanded view opens every fold when the page loads", () => {
  const { button, state } = load("expanded", groups(false, false));
  assert.deepEqual(state(), [true, true]);
  assert.equal(button.textContent, "Collapse all");
});

test("the label follows a fold that the user closes", () => {
  const { button, folds } = load("expanded", groups(false, false));
  folds[0].open = false;
  folds[0].toggled();
  assert.equal(button.textContent, "Expand all");
});

test("a page without folds has no button", () => {
  assert.equal(load("expanded", []).button.hidden, true);
});
