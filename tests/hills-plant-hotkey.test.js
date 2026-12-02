const { JSDOM } = require("jsdom");
const fs = require("fs");

const payload = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const html = fs.readFileSync(process.argv[3], "utf8");

const { VirtualConsole } = require("jsdom");
const vc = new VirtualConsole();
vc.on("jsdomError", (err) => {
  console.error(err);
});

const commands = [];
const toasts = [];

const dom = new JSDOM(html, {
  runScripts: "dangerously",
  resources: "usable",
  url: "http://127.0.0.1:8790/",
  pretendToBeVisual: true,
  virtualConsole: vc,
  beforeParse(window) {
    try { window.localStorage.setItem("lantern-farm-art-pack", "storybook"); } catch (err) {}
    const origFetch = window.fetch;
    window.fetch = async function (url, opts) {
      const path = String(url);
      if (path.indexOf("/api/state") !== -1) {
        return { ok: true, status: 200, json: async () => payload };
      }
      if (path.indexOf("/api/do") !== -1) {
        let command = "";
        try {
          command = JSON.parse((opts && opts.body) || "{}").command || "";
        } catch (err) {}
        commands.push(command);
        return {
          ok: true,
          status: 200,
          json: async () => Object.assign({}, payload, { ok: true, message: "ok", command: command }),
        };
      }
      return { ok: false, status: 404, json: async () => ({}) };
    };
  },
});

function waitFor(check, tries) {
  return new Promise((resolve, reject) => {
    let n = 0;
    const tick = () => {
      try {
        if (check()) return resolve();
      } catch (err) {
        return reject(err);
      }
      n += 1;
      if (n > (tries || 80)) return reject(new Error("timeout waiting for render"));
      setTimeout(tick, 20);
    };
    tick();
  });
}

function press(key) {
  const ev = new dom.window.KeyboardEvent("keydown", {
    key: key,
    code: key === "Enter" ? "Enter" : "Key" + String(key).toUpperCase(),
    bubbles: true,
    cancelable: true,
  });
  dom.window.document.dispatchEvent(ev);
}

function toastText() {
  const el = dom.window.document.getElementById("toast") || dom.window.document.querySelector(".toast");
  return (el && el.textContent) || "";
}

waitFor(() => {
  const keys = dom.window.document.getElementById("keys");
  const text = (keys && keys.textContent) || "";
  return /P/.test(text) && /plant/i.test(text) && /H or G/i.test(text);
}).then(async () => {
  const keysText = dom.window.document.getElementById("keys").textContent || "";
  press("p");
  await new Promise((resolve) => setTimeout(resolve, 40));
  const afterFirst = { commands: commands.slice(), toast: toastText() };
  let afterSecond = null;
  if (!commands.length) {
    press("p");
    await new Promise((resolve) => setTimeout(resolve, 40));
    afterSecond = { commands: commands.slice(), toast: toastText() };
    press("Enter");
    await new Promise((resolve) => setTimeout(resolve, 40));
  }
  const result = {
    keysText: keysText,
    afterFirst: afterFirst,
    afterSecond: afterSecond,
    commands: commands.slice(),
    toast: toastText(),
  };
  process.stdout.write(JSON.stringify(result));
  process.exit(0);
}).catch((err) => {
  console.error(String((err && err.stack) || err));
  process.exit(1);
});
