// Run with: node --test tests/expand_button.test.js
const { test } = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const script = fs.readFileSync(path.join(__dirname, "..", "template", "brief.js"), "utf8");

function load({ view, open }) {
  const folds = open.map((isOpen) => ({ open: isOpen, addEventListener(type, handler) { this.toggled = handler; } }));
  const button = { hidden: true, textContent: "", addEventListener(type, handler) { this.click = handler; } };
  vm.runInNewContext(script, {
    document: {
      body: { getAttribute: (name) => (name === "data-view" ? view : "2026-03-16") },
      querySelectorAll: (selector) => (selector === ".more, .project" ? folds : []),
      querySelector: (selector) => (selector === ".expand" ? button : null),
    },
    navigator: {},
    window: {},
    localStorage: {},
    setInterval() {},
    Date,
    Promise,
  });
  return { button, folds, state: () => folds.map((fold) => fold.open) };
}

test("one click opens every fold, and the next click closes them", () => {
  const { button, state } = load({ view: "compact", open: [true, false, false] });
  assert.equal(button.hidden, false);
  assert.equal(button.textContent, "Expand all");
  button.click();
  assert.deepEqual(state(), [true, true, true]);
  assert.equal(button.textContent, "Collapse all");
  button.click();
  assert.deepEqual(state(), [false, false, false]);
  assert.equal(button.textContent, "Expand all");
});

test("the expanded view opens every fold when the page loads", () => {
  const { button, state } = load({ view: "expanded", open: [false, false] });
  assert.deepEqual(state(), [true, true]);
  assert.equal(button.textContent, "Collapse all");
});

test("the label follows a fold that the user closes", () => {
  const { button, folds } = load({ view: "expanded", open: [false, false] });
  folds[0].open = false;
  folds[0].toggled();
  assert.equal(button.textContent, "Expand all");
});

test("a page without folds has no button", () => {
  assert.equal(load({ view: "expanded", open: [] }).button.hidden, true);
});
