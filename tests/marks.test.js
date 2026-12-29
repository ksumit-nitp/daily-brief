// Run with: node --test tests/marks.test.js
process.env.TZ = "Asia/Kolkata";
const { test } = require("node:test");
const assert = require("node:assert");
const { open, render, settle } = require("./fake_page.js");

const action = (task, title) => ({ task_id: task, kind: "reply", label: "Checkout", title, body: "Text", why_now: "Today",
  source_url: `https://example.com/${task}`, source_name: "Slack" });
const BRIEF = { todos: [action("rollout-plan", "Reply to Asha"), action("price-list", "Send Ravi the prices")], in_progress: [], updates: [],
  day: { calendar_connected: false, events: [] } };
const SERVER = { port: 47615, token: "secret" };
const marked = (task, state, title, more) => ({ task, state, title, at: 1773376300, item: action(task, title), ...more });
const SCAN = { since: 1773376200, until: 1773635400, marks: {
  hidden: [marked("old-logs", "snoozed", "Remove the old logs", { until: "2027-03-19" }),
    marked("launch-text", "done", "Confirm the launch text", { item: action("launch-text", "Change the launch text") })],
  done: [marked("team-lunch", "done", "Book the lunch")], closed: [], notes: {} } };

const withServer = render(BRIEF, { "marks-server": SERVER, scan: SCAN });
const withoutServer = render(BRIEF);

function server(marks = {}, failure = null) {
  const saved = [];
  const fetch = (url, { method, body }) => {
    const { task, state, until, ...rest } = JSON.parse(body);
    assert.deepEqual([url, method, rest], ["http://127.0.0.1:47615/", "POST", { token: "secret", day: "2026-03-16" }]);
    if (task === undefined) return Promise.resolve({ ok: true, json: () => Promise.resolve(marks) });
    saved.push([task, state, until]);
    return Promise.resolve({ ok: !failure, json: () => Promise.resolve(failure || marks) });
  };
  return { fetch, saved };
}

async function show(html, browser) {
  const page = open(html, browser);
  await settle();
  const rows = page.querySelectorAll(".todo");
  return { page, rows, box: (row) => rows[row].querySelector("input[type=checkbox]"), menu: (row) => rows[row].querySelector("select"),
    async pick(element, value) {
      if (typeof value === "boolean") element.checked = value;
      else element.value = value;
      element.fire("change");
      await settle();
    } };
}

const options = (menu) => menu.children.map((option) => [option.value, option.textContent]);

test("the page shows the marks that are saved", async () => {
  const { rows, box, menu } = await show(withServer, server({ "rollout-plan": { state: "done" }, "price-list": { state: "snoozed", until: "2026-03-18" } }));
  assert.deepEqual(rows.map((row) => row.classes), [["todo", "done"], ["todo", "snoozed"]]);
  assert.deepEqual([box(0).checked, box(1).checked], [true, false]);
  assert.equal(menu(1).value, "2026-03-18");
  assert.match(menu(1).textContent, /Snoozed until Wed,? 18 Mar/);
});

test("a tick saves the task as done, and the next click opens it again", async () => {
  const { fetch, saved } = server();
  const { rows, box, pick } = await show(withServer, { fetch });
  await pick(box(0), true);
  assert.ok(rows[0].classList.contains("done"));
  await pick(box(0), false);
  assert.ok(!rows[0].classList.contains("done"));
  assert.deepEqual(saved, [["rollout-plan", "done", undefined], ["rollout-plan", "open", undefined]]);
});

test("the menu offers the next working day, one week later, or a day of your choice", async () => {
  const { fetch, saved } = server();
  const { rows, menu, pick } = await show(withServer, { fetch, now: "2026-03-20T10:00" });
  assert.deepEqual(options(menu(0)).map(([value, text]) => [value, text.replace(",", "")]),
    [["", "Snooze"], ["2026-03-23", "Until Mon 23 Mar"], ["2026-03-27", "Until Fri 27 Mar"], ["pick", "Pick a day"]]);
  await pick(menu(0), "2026-03-23");
  assert.ok(rows[0].classList.contains("snoozed"));
  const day = rows[1].querySelectorAll("input").find((input) => input.type === "date");
  assert.deepEqual([day.hidden, day.min], [true, "2026-03-21"]);
  await pick(menu(1), "pick");
  assert.equal(day.hidden, false);
  await pick(day, "0002-04-02");
  assert.deepEqual([day.hidden, saved.length], [false, 1]);
  await pick(day, "2026-04-02");
  assert.equal(menu(1).value, "2026-04-02");
  await pick(menu(1), "");
  assert.ok(!rows[1].classList.contains("snoozed"));
  assert.deepEqual(saved, [["rollout-plan", "snoozed", "2026-03-23"], ["price-list", "snoozed", "2026-04-02"], ["price-list", "open", undefined]]);
});

test("a tick that cannot be saved stays on this page, and a snooze goes back", async () => {
  const { fetch } = server({}, {});
  const { rows, box, menu, pick } = await show(withServer, { fetch });
  await pick(box(0), true);
  assert.ok(rows[0].classList.contains("done"));
  assert.match(rows[0].querySelector(".not-saved").textContent, /only on this page.*daily-brief install/);
  await pick(menu(1), "2026-03-17");
  assert.ok(!rows[1].classList.contains("snoozed"));
  assert.equal(rows[0].querySelector(".not-saved"), null);
  assert.ok(rows[1].querySelector(".not-saved"));
});

test("the page shows the reason that the server gives", async () => {
  const { fetch } = server({}, { error: "This page is not your newest brief of that day. Reload it." });
  const { rows, box, pick } = await show(withServer, { fetch });
  await pick(box(0), true);
  assert.equal(rows[0].querySelector(".not-saved").textContent, "This page is not your newest brief of that day. Reload it.");
});

test("without the server a tick stays in the browser, and there is no Snooze", async () => {
  const kept = new Map();
  const localStorage = { getItem: (key) => kept.get(key), setItem: (key, value) => kept.set(key, value), removeItem: (key) => kept.delete(key) };
  const first = await show(withoutServer, { localStorage });
  assert.equal(first.menu(0), null);
  await first.pick(first.box(0), true);
  const second = await show(withoutServer, { localStorage });
  assert.deepEqual([second.box(0).checked, second.box(1).checked], [true, false]);
});

test("a tick from before the server worked is saved when the page can reach it", async () => {
  const kept = new Map();
  const localStorage = { getItem: (key) => kept.get(key), setItem: (key, value) => kept.set(key, value), removeItem: (key) => kept.delete(key) };
  const first = await show(withoutServer, { localStorage });
  await first.pick(first.box(0), true);
  const { fetch, saved } = server();
  const second = await show(withServer, { localStorage, fetch });
  assert.equal(second.box(0).checked, true);
  assert.deepEqual([saved, kept.size], [[["rollout-plan", "done", undefined]], 0]);
});

test("the first answer of the server does not undo a tick that came before it", async () => {
  const { fetch, saved } = server();
  const page = open(withServer, { fetch });
  const box = page.querySelectorAll(".todo")[0].querySelector("input[type=checkbox]");
  box.checked = true;
  box.fire("change");
  await settle();
  assert.deepEqual([box.checked, saved], [true, [["rollout-plan", "done", undefined]]]);
});

test("the day is done when each action is done or snoozed", async () => {
  const { page, box, menu, pick } = await show(withServer, server());
  const message = page.querySelector(".all-done");
  assert.equal(message.hidden, true);
  await pick(box(0), true);
  assert.equal(message.hidden, true);
  await pick(menu(1), "2026-03-17");
  assert.equal(message.hidden, false);
});

test("the end of the page can bring back an action that is not shown", async () => {
  const { fetch, saved } = server();
  const { page } = await show(withServer, { fetch });
  const buttons = page.querySelectorAll(".show-again");
  assert.deepEqual(page.querySelectorAll(".marked").map((line) => line.children[0].trim()),
    ["Snoozed until Fri 19 Mar 2027: Remove the old logs.",
      "Not shown, because you marked it as done on 13 Mar: Confirm the launch text. Now it is: Change the launch text.",
      "Not shown, because you marked it as done on 13 Mar: Book the lunch."]);
  assert.deepEqual(buttons.map((button) => button.hidden), [false, false, false]);
  buttons[1].fire("click");
  await settle();
  assert.deepEqual(saved, [["launch-text", "open", undefined]]);
  assert.equal(buttons[1].textContent, "The next brief will show it");
});

test("the end of the page says why it cannot bring an action back", async () => {
  const { page } = await show(withServer, server({}, { error: "Reload it." }));
  const button = page.querySelectorAll(".show-again")[0];
  button.fire("click");
  await settle();
  assert.deepEqual([button.textContent, button.disabled === true], ["Reload it.", false]);
});

test("the page can connect only to its own server", () => {
  assert.match(withServer, /connect-src http:\/\/127\.0\.0\.1:47615"/);
  assert.doesNotMatch(withoutServer, /connect-src|127\.0\.0\.1:\d/);
});
