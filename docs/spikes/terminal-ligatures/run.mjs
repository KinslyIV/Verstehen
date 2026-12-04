// Usage: node run.mjs <workdir with node_modules> <font.ttf> <out dir>
import { createRequire } from "node:module";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { gzipSync } from "node:zlib";

const [workdir, fontPath, outDir] = process.argv.slice(2);
const require = createRequire(workdir + "/");
const { build } = require("esbuild");
const { chromium } = require("playwright");
const here = new URL(".", import.meta.url).pathname;
const stubNodeModules = {
  name: "stub-node",
  setup(b) {
    b.onResolve({ filter: /^(font-finder|util)$/ }, (a) => ({
      path: a.path,
      namespace: "stub",
    }));
    b.onLoad({ filter: /.*/, namespace: "stub" }, () => ({
      contents: "module.exports = {};",
    }));
  },
};
const common = {
  absWorkingDir: workdir,
  nodePaths: [workdir + "/node_modules"],
  bundle: true,
  minify: true,
  format: "esm",
  write: false,
  outdir: "out",
  plugins: [stubNodeModules],
};

async function bundle(entry) {
  const r = await build({ ...common, entryPoints: [entry] });
  const js = r.outputFiles.find((f) => f.path.endsWith(".js")).contents;
  const css = r.outputFiles.find((f) => f.path.endsWith(".css")).contents;
  return { js, css, min: js.length, gzip: gzipSync(js).length };
}

const withLig = await bundle(here + "spike.js");
const baseline = await bundle(here + "baseline.js");
console.log(
  "bundle (min / gzip):",
  "with font-ligatures",
  withLig.min,
  withLig.gzip,
  "| without",
  baseline.min,
  baseline.gzip,
);
console.log(
  "font-ligatures increase (gzip):",
  withLig.gzip - baseline.gzip,
  "min:",
  withLig.min - baseline.min,
);

const files = {
  "/": [await readFile(here + "index.html"), "text/html"],
  "/spike.js": [Buffer.from(withLig.js), "text/javascript"],
  "/spike.css": [Buffer.from(withLig.css), "text/css"],
  "/font.ttf": [await readFile(fontPath), "font/ttf"],
};
const server = createServer((req, res) => {
  const f = files[req.url.split("?")[0]];
  if (!f) {
    res.writeHead(404).end();
    return;
  }
  res.writeHead(200, { "content-type": f[1] }).end(f[0]);
});
await new Promise((r) => server.listen(0, r));
const base = `http://localhost:${server.address().port}`;

const browser = await chromium.launch({
  args: [
    "--use-gl=angle",
    "--use-angle=swiftshader",
    "--enable-unsafe-swiftshader",
    "--ignore-gpu-blocklist",
  ],
});
for (const [renderer, joiner] of [
  ["webgl", "off"],
  ["webgl", "on"],
  ["dom", "off"],
  ["dom", "on"],
  ["dom", "off&css=none"],
]) {
  const page = await browser.newPage({ viewport: { width: 660, height: 290 } });
  page.on("pageerror", (e) => console.log("pageerror", e.message));
  page.on(
    "console",
    (m) => m.type() === "error" && console.log("console", m.text()),
  );
  await page.goto(`${base}/?renderer=${renderer}&joiner=${joiner}`);
  await page.waitForFunction(() => window.spikeResult?.done);
  await page.waitForTimeout(500);
  const result = await page.evaluate(() => window.spikeResult);
  console.log(
    renderer,
    joiner,
    JSON.stringify({
      parseMs: result.parseMs,
      canvases: result.canvasCount,
      sampleRanges: result.ranges.slice(0, 3),
    }),
  );
  await page.screenshot({
    path: `${outDir}/${renderer}-${joiner.replace(/\W/g, "_")}.png`,
  });
  await page.close();
}
await browser.close();
server.close();
