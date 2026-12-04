import { Terminal } from "@xterm/xterm";
import { WebglAddon } from "@xterm/addon-webgl";
import "@xterm/xterm/css/xterm.css";
import { loadBuffer } from "font-ligatures";

const params = new URLSearchParams(location.search);
const joinerOn = params.get("joiner") === "on";
const renderer = params.get("renderer") ?? "webgl";
const fontFamily = '"Spike Font"';

const result = { renderer, joinerOn, parseMs: null, ranges: [] };
window.spikeResult = result;

await document.fonts.load(`20px ${fontFamily}`);
const terminal = new Terminal({
  fontFamily,
  fontSize: 24,
  allowProposedApi: true,
  cols: 40,
  rows: 8,
});
terminal.open(document.getElementById("term"));
if (params.get("css") === "none")
  terminal.element.style.fontVariantLigatures = "none";
if (renderer === "webgl") terminal.loadAddon(new WebglAddon());

if (joinerOn) {
  const buffer = await (await fetch("/font.ttf")).arrayBuffer();
  const start = performance.now();
  const font = loadBuffer(buffer, { cacheSize: 100000 });
  result.parseMs = performance.now() - start;
  terminal.registerCharacterJoiner((text) => {
    const ranges = font
      .findLigatureRanges(text)
      .map(([from, to]) => [from, to]);
    result.ranges.push({ text, ranges });
    return ranges;
  });
}

terminal.write(
  "=> != -> ===\r\n>= <= :: www\r\nconst f = (a) => a !== b;\r\n",
  () => {
    result.canvasCount = document.querySelectorAll(".xterm canvas").length;
    result.done = true;
  },
);
