// A small stand-in for the browser: it reads a rendered page and runs template/brief.js on it.
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const SCRIPT = fs.readFileSync(path.join(ROOT, "template", "brief.js"), "utf8");
const VOID = new Set(["br", "img", "input", "meta"]);
const NAMED = { amp: "&", lt: "<", gt: ">", quot: '"' };

const decode = (text) => text.replace(/&(?:#x([0-9a-f]+)|#(\d+)|(\w+));/gi, (all, hex, number, name) =>
  (name ? NAMED[name] || all : String.fromCodePoint(hex ? parseInt(hex, 16) : Number(number))));

class Element {
  constructor(name, attributes = {}) {
    this.name = name;
    this.attributes = attributes;
    this.children = [];
    this.parentNode = null;
    this.listeners = {};
    this.style = {};
    this.value = attributes.value || "";
    this.open = "open" in attributes;
    this.hidden = "hidden" in attributes;
  }

  get className() { return this.attributes.class || ""; }
  set className(value) { this.attributes.class = value; }
  get classes() { return this.className.split(" ").filter(Boolean); }
  get classList() {
    return {
      contains: (name) => this.classes.includes(name),
      toggle: (name, on) => { this.className = [...this.classes.filter((other) => other !== name), ...(on ? [name] : [])].join(" "); },
    };
  }

  get textContent() { return this.children.map((child) => (typeof child === "string" ? child : child.textContent)).join(""); }
  set textContent(text) { this.children = text ? [text] : []; }

  getAttribute(name) { return name in this.attributes ? this.attributes[name] : null; }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener(type, handler) { (this.listeners[type] = this.listeners[type] || []).push(handler); }
  fire(type) { (this.listeners[type] || []).forEach((handler) => handler()); }
  focus() {}
  select() {}

  remove() {
    if (this.parentNode) this.parentNode.children = this.parentNode.children.filter((child) => child !== this);
    this.parentNode = null;
  }
  removeChild(child) { child.remove(); }
  appendChild(child) {
    if (child instanceof Element) {
      child.remove();
      child.parentNode = this;
    }
    this.children.push(child);
  }

  matches(simple) {
    const [, name, classes, key, value] = simple.match(/^([a-z]*)((?:\.[\w-]+)*)(?:\[([\w-]+)="?([^"\]]*)"?\])?$/);
    return (!name || name === this.name) && classes.split(".").filter(Boolean).every((one) => this.classes.includes(one)) &&
      (!key || this.getAttribute(key) === value);
  }
  isInside(simple) { return Boolean(this.parentNode) && (this.parentNode.matches(simple) || this.parentNode.isInside(simple)); }
  querySelectorAll(selector) {
    const wanted = selector.split(",").map((part) => part.trim().split(" "));
    const found = [];
    const visit = (element) => element.children.filter((child) => child instanceof Element).forEach((child) => {
      if (wanted.some((parts) => child.matches(parts[parts.length - 1]) && (parts.length === 1 || child.isInside(parts[0])))) found.push(child);
      visit(child);
    });
    visit(this);
    return found;
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
}

function parse(html) {
  const root = new Element("root");
  let parent = root;
  const text = html.replace(/<(style|script)>[\s\S]*?<\/\1>/g, "");
  for (const [, closing, name, attributes, words] of text.matchAll(/<(\/?)([a-z][a-z0-9]*)((?:\s+[\w-]+(?:="[^"]*")?)*)\s*>|([^<]+)/g)) {
    if (words) parent.appendChild(decode(words));
    else if (closing) parent = parent.parentNode;
    else {
      const given = [...attributes.matchAll(/([\w-]+)(?:="([^"]*)")?/g)].map(([, key, value]) => [key, decode(value || "")]);
      const element = new Element(name, Object.fromEntries(given));
      parent.appendChild(element);
      if (!VOID.has(name)) parent = element;
    }
  }
  return root;
}

// Render a brief with bin/render.py. `files` are the optional JSON inputs, by the name of the option.
function render(brief, files = {}, day = "2026-03-16") {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "daily-brief-"));
  try {
    const write = (name, data) => {
      fs.writeFileSync(path.join(folder, name), JSON.stringify(data));
      return path.join(folder, name);
    };
    const options = Object.entries(files).flatMap(([name, data]) => [`--${name}`, write(name, data)]);
    const code = "import render; render.fetch_painting = lambda *a: False; render.main()";
    const done = spawnSync("python3", ["-c", code, write("brief.json", brief), folder, "--day", day, ...options],
      { env: { ...process.env, PYTHONPATH: path.join(ROOT, "bin") }, encoding: "utf8" });
    if (done.status !== 0) throw new Error(done.stderr);
    return fs.readFileSync(path.join(folder, "index.html"), "utf8");
  } finally {
    fs.rmSync(folder, { recursive: true });
  }
}

// Open a page. `browser` replaces parts of the browser, for example fetch, navigator or localStorage.
function open(html, { now = "2026-03-16T10:00", execCommand = () => false, ...browser } = {}) {
  const page = parse(html);
  const stored = new Map();
  class FixedDate extends Date {
    constructor(...args) { super(...(args.length ? args : [now])); }
    static now() { return new Date(now).getTime(); }
  }
  vm.runInNewContext(SCRIPT, {
    document: {
      body: page.querySelector("body"),
      querySelectorAll: (selector) => page.querySelectorAll(selector),
      querySelector: (selector) => page.querySelector(selector),
      createElement: (name) => new Element(name),
      execCommand,
    },
    window: { isSecureContext: true },
    navigator: {},
    localStorage: { getItem: (key) => stored.get(key) || null, setItem: (key, value) => stored.set(key, value), removeItem: (key) => stored.delete(key) },
    fetch: () => Promise.reject(new Error("no server")),
    AbortSignal: { timeout: () => undefined },
    Date: FixedDate,
    setInterval() {},
    setTimeout() {},
    clearTimeout() {},
    ...browser,
  });
  return page;
}

const settle = () => new Promise(setImmediate);

module.exports = { open, parse, render, settle };
