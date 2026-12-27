
export function render({ model, el }) {
  const NS = "http://www.w3.org/2000/svg";
  const svgNode = (name, attrs, parent, text) => { const n = document.createElementNS(NS, name); for (const k in attrs) n.setAttribute(k, attrs[k]); if (text !== undefined) n.textContent = text; parent?.append(n); return n; };
  const node = (name, cls, parent, text) => { const n = document.createElement(name); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; parent?.append(n); return n; };
  const { graph, levels, axes, frames } = model.get("trace"), last = frames.length - 1;
  const root = node("div", "lh-steps");
  node("style", "", root, CSS);
  const bar = node("div", "bar", root), saybox = node("div", "say", root), body = node("div", "body", root);
  const press = (text, label, act) => { const b = node("button", "", bar, text); b.type = "button"; b.title = label; b.setAttribute("aria-label", label); b.addEventListener("click", act); return b; };
  const places = window.lhSteps ??= {}, place = JSON.stringify([graph?.nodes.map(n => n.id), levels, axes, Object.keys(frames[0].grids), Object.keys(frames[0].lists)]);
  let at = 0, timer;
  const stop = () => { clearInterval(timer); timer = undefined; play.textContent = "\u25B6"; play.title = "Play"; play.setAttribute("aria-label", "Play"); };
  const back = press("Back", "Previous step", () => { stop(); show(at - 1); });
  const next = press("Next", "Next step", () => { stop(); show(at + 1); });
  next.classList.add("main");
  const play = press("\u25B6", "Play", () => {
    if (timer) return stop();
    if (at === last) show(0);
    play.textContent = "\u275A\u275A"; play.title = "Pause"; play.setAttribute("aria-label", "Pause");
    timer = setInterval(() => { if (!root.isConnected || at >= last) return stop(); show(at + 1); }, 1400);
  });
  const range = node("input", "", bar);
  range.type = "range"; range.min = 0; range.max = last; range.value = 0; range.setAttribute("aria-label", "Step");
  range.addEventListener("input", () => { stop(); show(Number(range.value)); });
  const count = node("span", "count", bar);
  root.addEventListener("keydown", e => {
    const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!d) return;
    e.preventDefault(); e.stopPropagation(); stop(); show(at + d);
  });
  // Every caption shares one grid cell, so its height never changes between steps.
  const says = frames.map(f => { const n = node("div", "", saybox); node("p", "", n, f.say); if (f.ask) node("p", "ask", n, f.ask); return n; });
  saybox.setAttribute("aria-live", "polite");

  const nodes = {}, edges = [], key = {};
  if (graph) {
    const pane = node("div", "graph", body), wide = Math.max(...graph.nodes.map(n => n.x + n.w / 2)) + 14 + (levels.length ? 52 : 0), high = Math.max(...graph.nodes.map(n => n.y)) + 52, shift = levels.length ? 52 : 0;
    const svg = svgNode("svg", { viewBox: "0 0 " + wide + " " + high, role: "img", "aria-label": "Diagram. The text above describes each step." }, pane);
    svg.style.maxWidth = wide * 1.35 + "px";
    const tip = "lh-tip-" + Math.random().toString(36).slice(2);
    const marker = svgNode("marker", { id: tip, viewBox: "0 0 8 8", refX: 7, refY: 4, markerWidth: 9, markerHeight: 9, markerUnits: "userSpaceOnUse", orient: "auto-start-reverse" }, svgNode("defs", {}, svg));
    svgNode("path", { d: "M0 0L8 4L0 8z", fill: "context-stroke" }, marker);
    const low = n => n.tag ? 28 : 15;
    const spot = Object.fromEntries(graph.nodes.map(n => [n.id, n]));
    levels.forEach((text, i) => { const y = [...new Set(graph.nodes.map(n => n.y))].sort((a, b) => a - b)[i]; if (y !== undefined) svgNode("text", { x: 2, y: y + 4, class: "level" }, svg, text); });
    for (const [a, b, cost] of graph.edges) {
      const p = spot[a], q = spot[b], dx = q.x - p.x, dy = q.y - p.y, len = Math.hypot(dx, dy) || 1, g = svgNode("g", { class: "edge" }, svg);
      const reach = n => Math.min(n.w / 2 / Math.max(Math.abs(dx) / len, 1e-6), 15 / Math.max(Math.abs(dy) / len, 1e-6));
      const x1 = p.x + shift + (graph.tree ? 0 : dx / len * reach(p)), y1 = p.y + (graph.tree ? low(p) : dy / len * reach(p)), x2 = q.x + shift - (graph.tree ? 0 : dx / len * (reach(q) + 2)), y2 = q.y - (graph.tree ? 15 : dy / len * (reach(q) + 2));
      // Bend an edge that would otherwise pass through another node.
      const hit = graph.nodes.some(n => n !== p && n !== q && Math.abs(dy * (n.x - p.x) - dx * (n.y - p.y)) / len < 24 && (n.x - p.x) * dx + (n.y - p.y) * dy > 0 && (n.x - q.x) * dx + (n.y - q.y) * dy < 0);
      const both = !graph.tree && graph.edges.some(e => e[0] === b && e[1] === a), bend = hit ? 46 : both ? 14 : 0, mx = (x1 + x2) / 2 - dy / len * bend, my = (y1 + y2) / 2 + dx / len * bend;
      const line = svgNode("path", { d: "M" + x1 + " " + y1 + "Q" + mx + " " + my + " " + x2 + " " + y2, fill: "none" }, g);
      if (!graph.tree) line.setAttribute("marker-end", "url(#" + tip + ")");
      const cx = (x1 + 2 * mx + x2) / 4, cy = (y1 + 2 * my + y2) / 4;
      if (cost !== null) svgNode("text", { x: cx - dy / len * 9, y: cy + dx / len * 9 + 4, class: "cost" }, g, cost);
      svgNode("path", { d: "M" + (cx - 6) + " " + (cy - 6) + "l12 12m0 -12l-12 12", class: "cross" }, g);
      edges.push([a, b, g]);
    }
    for (const n of graph.nodes) {
      const g = svgNode("g", { class: "node", transform: "translate(" + (n.x + shift) + " " + n.y + ")" }, svg);
      svgNode("rect", { x: -n.w / 2, y: -15, width: n.w, height: low(n) + 15, rx: 7 }, g);
      nodes[n.id] = [g, svgNode("text", { y: 5 }, g), svgNode("text", { y: graph.tagged ? 21 : 30, class: graph.tagged ? "tag in" : "tag" }, g), n];
    }
    const legend = node("div", "key", pane);
    for (const [name, text] of [["on", "current"], ["done", "done"], ["path", "path"], ["cut", "skipped"]]) if (frames.some(f => f[name]?.length)) { const k = key[name] = node("span", name, legend); node("i", "", k); k.append(text); }
  }
  const side = node("div", "side", body);
  root.classList.toggle("wide", !frames.some(f => Object.keys(f.lists).length || Object.keys(f.grids).length));
  root.classList.toggle("flat", !graph);
  const num = v => typeof v === "number" ? String(Number.isInteger(v) ? v : Number(v.toFixed(Math.abs(v) < 1 ? 3 : 2))) : String(v);
  const hits = (marks, i, j, rows, cols) => marks?.some(m => Array.isArray(m) ? (m[0] === null || (m[0] + rows) % rows === i) && (m[1] === null || (m[1] + cols) % cols === j) : j < 0 ? (m + rows) % rows === i : rows === 1 ? (m + cols) % cols === j : (m + rows) % rows === i);
  function fill(i) {
    const f = frames[i], was = frames[i - 1] || f;
    side.replaceChildren();
    if (Object.keys(f.vars).length) { const strip = node("div", "vars", side); for (const [k, v] of Object.entries(f.vars)) { const n = node("span", k in was.vars && was.vars[k] !== v ? "changed" : "", strip); node("em", "", n, k); node("b", "", n, num(v)); } }
    for (const [name, items] of Object.entries(f.lists)) {
      const row = node("div", "list", side);
      node("em", "", row, name);
      const chips = node("div", "", row);
      items.forEach((v, j) => node("span", hits(f.mark[name], j, -1, items.length, 1) ? "mark" : "", chips, num(v)));
      if (!items.length) node("small", "", chips, "empty");
    }
    const wrap = Object.keys(f.grids).length ? node("div", "grids", side) : null;
    for (const [name, rows] of Object.entries(f.grids)) {
      const box = node("figure", "", wrap), cap = node("figcaption", "", box, name);
      node("small", "", cap, " " + rows.length + " \u00D7 " + rows[0].length);
      if (axes[name]) node("small", "axes", box, axes[name][0] + " \u2193  " + axes[name][1] + " \u2192");
      const table = node("table", "", box), old = was.grids[name];
      // When most cells change, marking them all says nothing.
      const news = old && old.length === rows.length ? rows.flat().filter((v, n) => v !== old.flat()[n]).length : 0, few = news <= Math.max(1, rows.flat().length / 4);
      if (axes[name]) { const tr = node("tr", "", table); node("th", "", tr); rows[0].forEach((_, x) => node("th", "", tr, x)); }
      rows.forEach((r, y) => { const tr = node("tr", "", table); if (axes[name]) node("th", "", tr, y); r.forEach((v, x) => { const changed = news && few && old[y]?.[x] !== undefined && old[y][x] !== v; node("td", (hits(f.mark[name], y, x, rows.length, r.length) ? "mark" : "") + (changed ? " changed" : ""), tr, num(v)); }); });
    }
  }
  function show(i) {
    at = Math.min(last, Math.max(0, i));
    const f = frames[at];
    says.forEach((n, j) => { n.style.visibility = j === at ? "" : "hidden"; n.setAttribute("aria-hidden", String(j !== at)); });
    fill(at);
    for (const id in nodes) {
      const [g, label, tag, n] = nodes[id], on = f.on.includes(id);
      g.setAttribute("class", "node" + (f.hide.includes(id) ? " hide" : on ? " on" : f.cut.includes(id) ? " cut" : f.done.includes(id) ? " done" : ""));
      label.setAttribute("y", n.tag && !f.tag[id] ? 11 : 5);
      label.textContent = f.label[id] ?? n.text;
      tag.textContent = f.tag[id] ?? "";
    }
    for (const [a, b, g] of edges) {
      const on = f.path.some((n, j) => n === a && f.path[j + 1] === b);
      g.setAttribute("class", "edge" + (f.hide.includes(a) || f.hide.includes(b) ? " hide" : on ? " path" : f.cut.includes(b) && !f.cut.includes(a) ? " cut stop" : f.cut.includes(b) ? " cut" : ""));
    }
    range.value = at; range.setAttribute("aria-valuetext", "Step " + (at + 1) + " of " + frames.length);
    count.textContent = at + 1 + " / " + frames.length;
    places[place] = at;
    // A disabled button would drop focus, and with it the arrow keys.
    back.setAttribute("aria-disabled", at === 0); next.setAttribute("aria-disabled", at === last);
  }
  el.replaceChildren(root);
  // Reserve the tallest step, so the lesson never jumps while stepping.
  let width = 0;
  const reserve = () => {
    const now = Math.round(side.clientWidth);
    if (!now || now === width) return;
    width = now; side.style.minHeight = "";
    let most = 0;
    const every = Math.max(1, Math.ceil(frames.length / 80));
    for (let i = 0; i < frames.length; i += every) { fill(i); most = Math.max(most, side.scrollHeight); }
    fill(at);
    side.style.minHeight = most + "px";
  };
  // Changing a control replays the algorithm; stay on the same step so the two runs can be compared.
  show(places[place] ?? 0);
  const watch = new ResizeObserver(reserve);
  watch.observe(side);
  return () => { stop(); watch.disconnect(); };
}
const CSS = `
.lh-steps { --a: var(--lh-tangle, #3b82f6); --f: var(--lh-fg, currentColor); --m: var(--lh-muted-fg, #8a8f98); --l: var(--lh-border, #8a8f9866); --b: var(--lh-bg, Canvas); color: var(--f); font: 14px/1.45 system-ui, sans-serif; }
.lh-steps * { box-sizing: border-box; }
.lh-steps .bar { display: flex; align-items: center; gap: .5rem; }
.lh-steps button { min-width: 2.25rem; height: 2rem; padding: 0 .75rem; border: 1px solid var(--l); border-radius: 6px; background: transparent; color: var(--f); font: inherit; cursor: pointer; }
.lh-steps button:last-of-type { padding: 0 .5rem; font-size: 11px; }
.lh-steps button.main { border-color: var(--a); background: color-mix(in srgb, var(--a) 16%, transparent); font-weight: 600; }
.lh-steps button:hover { background: color-mix(in srgb, var(--a) 24%, transparent); }
.lh-steps button[aria-disabled=true] { opacity: .4; cursor: default; }
.lh-steps :is(button, input):focus-visible { outline: 2px solid var(--a); outline-offset: 2px; }
.lh-steps input { flex: 1 1 4rem; min-width: 3rem; max-width: 18rem; accent-color: var(--a); }
.lh-steps .count { color: var(--m); font-variant-numeric: tabular-nums; white-space: nowrap; }
.lh-steps .say { display: grid; margin: .75rem 0; }
.lh-steps .say > div { grid-area: 1 / 1; }
.lh-steps .say p { margin: 0; max-width: 72ch; font-size: 15px; }
.lh-steps .say .ask { margin-top: .25rem; color: var(--a); font-weight: 600; }
.lh-steps .body { display: flex; flex-wrap: wrap; gap: 1rem 2rem; align-items: flex-start; }
.lh-steps .graph { flex: 3 1 19rem; min-width: 0; }
.lh-steps svg { display: block; width: 100%; height: auto; margin-inline: auto; max-height: var(--lh-board-height, 440px); }
.lh-steps .side { flex: 2 1 15rem; min-width: 0; display: flex; flex-direction: column; gap: .8rem; justify-content: flex-start; }
.lh-steps .side:empty { display: none; }
.lh-steps svg text { fill: var(--f); text-anchor: middle; font: 600 14px system-ui, sans-serif; }
.lh-steps svg .level { text-anchor: start; fill: var(--m); font-size: 12px; font-weight: 500; }
.lh-steps svg .tag { font-size: 12px; font-weight: 500; fill: var(--m); paint-order: stroke; stroke: var(--b); stroke-width: 4px; }
.lh-steps svg .tag.in { stroke: none; fill: var(--f); }
.lh-steps svg .cost { font-size: 12px; font-weight: 500; fill: var(--m); paint-order: stroke; stroke: var(--b); stroke-width: 4px; }
.lh-steps .edge path { stroke: var(--m); stroke-width: 1.4; opacity: .7; }
.lh-steps .edge .cross { display: none; }
.lh-steps .edge.path path { stroke: var(--a); stroke-width: 3; opacity: 1; }
.lh-steps .edge.cut path { stroke-dasharray: 3 4; opacity: .45; }
.lh-steps .edge.stop .cross { display: inline; stroke: #e5484d; stroke-width: 2.4; stroke-dasharray: none; opacity: 1; }
.lh-steps .node rect { fill: var(--b); stroke: var(--m); stroke-width: 1.4; }
.lh-steps .node.on rect { fill: var(--a); stroke: var(--a); }
.lh-steps .node.on text, .lh-steps .node.cut text { stroke: none; }
.lh-steps .node.on :is(text:not(.tag), rect + text + .tag.in) { fill: var(--b); }
.lh-steps .node.done rect { fill: color-mix(in srgb, var(--m) 30%, var(--b)); }
.lh-steps .node.cut rect { stroke-dasharray: 3 3; }
.lh-steps .node.cut { opacity: .45; }
.lh-steps .hide { visibility: hidden; }
.lh-steps.wide .side { order: -1; flex: 1 1 100%; }
.lh-steps.flat td { min-width: 2.8rem; height: 2.4rem; font-size: 15px; }
.lh-steps .key { display: flex; flex-wrap: wrap; gap: .25rem 1rem; margin-top: .4rem; color: var(--m); font-size: 12px; }
.lh-steps .key span { display: inline-flex; align-items: center; gap: .35rem; }
.lh-steps .key i { width: 14px; height: 10px; border: 1.4px solid var(--m); border-radius: 3px; }
.lh-steps .key .on i { background: var(--a); border-color: var(--a); }
.lh-steps .key .done i { background: color-mix(in srgb, var(--m) 30%, var(--b)); }
.lh-steps .key .cut i { border-style: dashed; opacity: .6; }
.lh-steps .key .path i { height: 0; border: 0; border-top: 3px solid var(--a); border-radius: 0; }
.lh-steps em { color: var(--m); font-style: normal; font-size: 13px; }
.lh-steps .vars { display: flex; flex-wrap: wrap; gap: .4rem 1.4rem; }
.lh-steps .vars span { display: inline-flex; flex-direction: column; }
.lh-steps .vars b { font-size: 17px; font-weight: 600; font-variant-numeric: tabular-nums; }
.lh-steps .changed, .lh-steps .changed b { color: var(--a) !important; font-weight: 700; }
.lh-steps .list > div { display: flex; flex-wrap: wrap; gap: .3rem; margin-top: .2rem; min-height: 1.8rem; align-items: center; }
.lh-steps .list span { padding: .1rem .5rem; border: 1px solid var(--l); border-radius: 5px; font-variant-numeric: tabular-nums; }
.lh-steps .list small, .lh-steps figure small { color: var(--m); font-size: 12px; font-weight: 400; }
.lh-steps .mark { border-color: var(--a) !important; background: color-mix(in srgb, var(--a) 24%, transparent); font-weight: 600; box-shadow: inset 0 0 0 1px var(--a); }
.lh-steps .grids { display: flex; flex-wrap: wrap; gap: 1rem 1.6rem; align-items: flex-start; }
.lh-steps figure { margin: 0; max-width: 100%; overflow-x: auto; }
.lh-steps figcaption { font-weight: 600; font-size: 13px; }
.lh-steps .axes { display: block; }
.lh-steps table { margin-top: .3rem; border-collapse: collapse; }
.lh-steps td { min-width: 2.3rem; height: 2rem; padding: 0 .4rem; border: 1px solid var(--l); text-align: center; font-variant-numeric: tabular-nums; }
.lh-steps th { padding: 0 .45rem; border: 0; color: var(--m); font-size: 12px; font-weight: 400; text-align: center; }
`;