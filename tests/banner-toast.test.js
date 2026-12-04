// The green toast in the sidebar is the last action. A poll that redraws the farm
// because the save changed (a step) must not replace it with the status banner
// unless the banner text itself changed.
const { JSDOM, VirtualConsole } = require("jsdom");
const fs = require("fs");

const base = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const html = fs.readFileSync(process.argv[3], "utf8");

let current = JSON.parse(JSON.stringify(base));
current.banner = "Lumen: hello there. Your turn.";

const vc = new VirtualConsole();
vc.on("jsdomError", (err) => { console.error(err); });

const dom = new JSDOM(html, {
  runScripts: "dangerously",
  resources: "usable",
  url: "http://127.0.0.1:8790/",
  pretendToBeVisual: true,
  virtualConsole: vc,
  beforeParse(window) {
    window.fetch = async function () {
      return { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(current)) };
    };
  },
});

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const doc = dom.window.document;
  const toast = doc.getElementById("toast");
  await sleep(600);
  const afterLoad = toast.textContent;
  // The viewer walks: the save changes, but the banner stays the same.
  toast.textContent = "Player 1 walks to row 2 col 2.";
  current.state.players && Object.keys(current.state.players).forEach((p) => {
    current.state.players[p].minute = (current.state.players[p].minute || 0) + 1;
  });
  current.state._step_marker = 1;
  await sleep(2200);
  const afterStep = toast.textContent;
  // Something new for the banner.
  current.banner = "Lumen: new note. Your turn.";
  current.state._step_marker = 2;
  await sleep(2200);
  const afterNewBanner = toast.textContent;
  process.stdout.write(JSON.stringify({ afterLoad, afterStep, afterNewBanner }));
  process.exit(0);
})().catch((err) => {
  console.error(String((err && err.stack) || err));
  process.exit(1);
});
