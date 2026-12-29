// Run with: node --test tests/copy_button.test.js
const { test } = require("node:test");
const assert = require("node:assert");
const { open, settle } = require("./fake_page.js");

const PAGE = '<body data-day="2026-03-16"><button class="copy" data-prompt="Draft the reply">Copy prompt</button></body>';
const TICKED = PAGE.replace("<button", '<li class="todo" data-key="1"><input type="checkbox"></li><button');

async function clickCopy({ clipboard, execCommand, clicks = 1, storageUnavailable = false }) {
  const timers = [];
  const refuse = () => { throw new Error("storage disabled"); };
  const page = open(storageUnavailable ? TICKED : PAGE, {
    execCommand,
    navigator: clipboard ? { clipboard } : {},
    setTimeout: (fn) => timers.push(fn),
    clearTimeout: (id) => { if (id) timers[id - 1] = () => {}; },
    ...(storageUnavailable ? { localStorage: { getItem: refuse, setItem: refuse, removeItem: refuse } } : {}),
  });
  const button = page.querySelector(".copy");
  for (let i = 0; i < clicks; i++) {
    button.fire("click");
    await settle();
  }
  const shown = button.textContent;
  timers.forEach((fn) => fn());
  return { shown, after: button.textContent };
}

const refuses = { writeText: () => Promise.reject(new Error("not allowed")) };

test("shows Copied when the clipboard accepts the text", async () => {
  const clipboard = { writeText: () => Promise.resolve() };
  assert.deepEqual(await clickCopy({ clipboard, execCommand: () => false }), { shown: "Copied", after: "Copy prompt" });
});

test("shows a failure when the fallback reports failure", async () => {
  assert.equal((await clickCopy({ execCommand: () => false })).shown, "Copy failed");
});

test("shows a failure when the fallback throws", async () => {
  assert.equal((await clickCopy({ execCommand: () => { throw new Error("blocked"); } })).shown, "Copy failed");
});

test("uses the fallback when the clipboard refuses", async () => {
  assert.equal((await clickCopy({ clipboard: refuses, execCommand: () => true })).shown, "Copied");
  assert.equal((await clickCopy({ clipboard: refuses, execCommand: () => false })).shown, "Copy failed");
});

test("returns to its own label after two fast clicks", async () => {
  assert.equal((await clickCopy({ execCommand: () => true, clicks: 2 })).after, "Copy prompt");
});

test("copy still works when file storage is disabled", async () => {
  assert.equal((await clickCopy({ execCommand: () => true, storageUnavailable: true })).shown, "Copied");
});
