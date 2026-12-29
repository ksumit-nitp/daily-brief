// Run with: node --test tests/expand_button.test.js
const { test } = require("node:test");
const assert = require("node:assert");
const { open, render } = require("./fake_page.js");

function load(view, html) {
  const page = open(html.replace(/data-view="\w+"/, `data-view="${view}"`));
  const folds = page.querySelectorAll("details");
  return { button: page.querySelector(".expand"), folds, state: () => folds.map((fold) => fold.open),
    closed: () => folds.filter((fold) => !fold.open).map((fold) => fold.className) };
}

function groups(...isOpen) {
  return `<body data-day="2026-03-16" data-view="compact"><button class="expand" hidden>Expand all</button>${
    isOpen.map((state) => `<details class="more"${state ? " open" : ""}></details>`).join("")}</body>`;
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
  button.fire("click");
  assert.deepEqual(state(), [true, true, true]);
  assert.equal(button.textContent, "Collapse all");
  button.fire("click");
  assert.deepEqual(state(), [false, false, false]);
  assert.equal(button.textContent, "Expand all");
});

test("on a rendered page, one click opens all items, also the actions after the first 30", () => {
  const html = render(BUSY_DAY);
  const { button, folds, closed } = load("compact", html);
  assert.deepEqual([...new Set(folds.map((fold) => fold.className))].sort(), ["gap", "more", "more group", "over", "project"]);
  button.fire("click");
  assert.deepEqual(closed(), ["gap"]);
  assert.equal(button.textContent, "Collapse all");
  assert.deepEqual(load("expanded", html).closed(), ["gap"]);
});

test("the expanded view opens every fold when the page loads", () => {
  const { button, state } = load("expanded", groups(false, false));
  assert.deepEqual(state(), [true, true]);
  assert.equal(button.textContent, "Collapse all");
});

test("the label follows a fold that the user closes", () => {
  const { button, folds } = load("expanded", groups(false, false));
  folds[0].open = false;
  folds[0].fire("toggle");
  assert.equal(button.textContent, "Expand all");
});

test("a page without folds has no button", () => {
  assert.equal(load("expanded", groups()).button.hidden, true);
});
