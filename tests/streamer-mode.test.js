// Streamer mode: loads the real page with a real payload, then reports what is on screen.
// argv: payload.json page.html streamer(0|1) names.json
const { JSDOM, VirtualConsole } = require("jsdom");
const fs = require("fs");

const payload = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const html = fs.readFileSync(process.argv[3], "utf8");
const streamer = process.argv[4] === "1";
const calls = [];

const vc = new VirtualConsole();
vc.on("jsdomError", (err) => { console.error(err); });

const dom = new JSDOM(html, {
  runScripts: "dangerously",
  resources: "usable",
  url: "http://127.0.0.1:8790/",
  pretendToBeVisual: true,
  virtualConsole: vc,
  beforeParse(window) {
    if (streamer) {
      try { window.localStorage.setItem("lantern-farm-streamer", "1"); } catch (err) {}
      if (process.env.STREAMER_NICKS) {
        try { window.localStorage.setItem("lantern-farm-streamer-names", process.env.STREAMER_NICKS); } catch (err) {}
      }
    }
    window.fetch = async function (url, opts) {
      calls.push(String(url) + " " + ((opts && opts.method) || "GET"));
      if (String(url).indexOf("/api/state") !== -1) {
        return { ok: true, status: 200, json: async () => payload };
      }
      return { ok: false, status: 404, json: async () => ({}) };
    };
  },
});

function waitFor(check, tries) {
  return new Promise((resolve, reject) => {
    let n = 0;
    const tick = () => {
      try { if (check()) return resolve(); } catch (err) { return reject(err); }
      n += 1;
      if (n > (tries || 100)) return reject(new Error("timeout waiting for render"));
      setTimeout(tick, 20);
    };
    tick();
  });
}

waitFor(() => {
  const head = dom.window.document.getElementById("area-head");
  return head && (head.textContent || "").trim().length > 0;
}).then(() => new Promise((r) => setTimeout(r, 150))).then(() => {
  const w = dom.window;
  const doc = w.document;
  // Everything a screenshot could show: text nodes, tooltip-ish attributes, the title.
  const texts = [];
  const walker = doc.createTreeWalker(doc.documentElement, 4 | 1);
  let node;
  while ((node = walker.nextNode())) {
    if (node.nodeType === 3) {
      const p = node.parentNode && node.parentNode.tagName;
      if (!/^(SCRIPT|STYLE)$/i.test(p || "")) texts.push(node.nodeValue);
    } else {
      ["title", "aria-label", "alt", "placeholder"].forEach((a) => {
        if (node.hasAttribute(a)) texts.push(node.getAttribute(a));
      });
    }
  }
  texts.push(doc.title);
  // Probe strings are built from the page's own player list, so no real names live in the test.
  const names = w.eval("PLAYERS");
  const a = names[0].name, b = names[1].name, bid = names[1].id;
  const probe = typeof w.streamerScrub === "function" ? {
    log: w.streamerScrub(a.toUpperCase() + " plants a carrot. " + b.toLowerCase() + "'s turn, " + bid + " carries bread to bed."),
    carry: w.streamerScrub("carry " + bid + " to bed"),
    note: w.streamerScrub("Note from " + a.toLowerCase() + " (player text): hi " + b + "!"),
    clothes: w.streamerScrub("a blue sweater and a green hoodie"),
    glued: w.streamerScrub(a + "like " + b + "mba " + a.toLowerCase() + "s"),
  } : null;
  console.log(JSON.stringify({
    texts: texts.join("\n"),
    title: doc.title,
    probe,
    calls,
    checked: doc.getElementById("streamer-mode") ? doc.getElementById("streamer-mode").checked : null,
  }));
  w.close();
  process.exit(0);
}).catch((err) => { console.error(String(err && err.stack || err)); process.exit(1); });
