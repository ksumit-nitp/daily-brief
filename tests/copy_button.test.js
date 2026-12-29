// Run with: node --test tests/copy_button.test.js
const { test } = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const script = fs.readFileSync(path.join(__dirname, "..", "template", "brief.js"), "utf8");

async function clickCopy({ clipboard, execCommand, clicks = 1, storageUnavailable = false }) {
  const timers = [];
  let onClick;
  const button = {
    textContent: "Copy prompt",
    getAttribute: () => "Draft the reply",
    addEventListener: (type, handler) => { onClick = handler; },
  };
  const area = { style: {}, select() {} };
  const todo = {
    getAttribute: () => "1",
    querySelector: () => ({ addEventListener() {} }),
  };
  vm.runInNewContext(script, {
    document: {
      body: { getAttribute: () => "2026-03-16", appendChild() {}, removeChild() {} },
      querySelectorAll: (selector) => {
        if (selector === ".copy") return [button];
        if (selector === ".todo" && storageUnavailable) return [todo];
        return [];
      },
      querySelector: () => null,
      createElement: () => area,
      execCommand,
    },
    navigator: clipboard ? { clipboard } : {},
    window: { isSecureContext: true },
    localStorage: { getItem() {
      if (storageUnavailable) throw new Error("storage disabled");
      return null;
    } },
    setTimeout: (fn) => timers.push(fn),
    clearTimeout: (id) => { if (id) timers[id - 1] = () => {}; },
    setInterval() {},
    Promise,
    Date,
  });
  for (let i = 0; i < clicks; i++) {
    onClick();
    await new Promise(setImmediate);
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
