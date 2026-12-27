
export function render({ model, el }) {
  const NS = "http://www.w3.org/2000/svg", make = (name, attrs, parent) => { const n = document.createElementNS(NS, name); for (const k in attrs) n.setAttribute(k, attrs[k]); parent?.append(n); return n; };
  const v = model.get("view"), [x0, x1] = v.xlim, [y0, y1] = v.ylim, S = 600 / Math.max(x1 - x0, y1 - y0), W = (x1 - x0) * S, H = (y1 - y0) * S;
  const X = x => (x - x0) * S, Y = y => (y1 - y) * S, fit = (value, lo, hi) => Math.min(hi, Math.max(lo, value));
  const snap = value => v.snap ? Math.round(value / v.snap) * v.snap : Math.round(value * 1000) / 1000;
  const box = document.createElement("div");
  box.className = "lh-board";
  box.style.cssText = "width:100%;max-width:min(100%, calc(var(--lh-board-height, 560px) * " + W / H + "));margin-inline:auto";
  const svg = make("svg", { viewBox: "0 0 " + W + " " + H, role: "group", "aria-label": v.label });
  svg.style.cssText = "display:block;width:100%;height:auto;touch-action:none;user-select:none;border-radius:6px;background:color-mix(in srgb, currentColor 5%, transparent)";
  make("style", {}, svg).textContent = "[role=button]{outline:none}[role=button]:focus-visible>.pin,rect:focus-visible{stroke:var(--lh-tangle,#60a5fa);stroke-width:4;stroke-opacity:1}.pin{transition:r .12s ease-out}g:hover>.pin{r:16px}g:active>.pin{r:17px}.pulse{opacity:0;pointer-events:none}" +
    "@media (prefers-reduced-motion:no-preference){.lh-board:not([data-used]) .pulse{animation:lh-pulse 2.2s ease-out 4}}@keyframes lh-pulse{0%{r:14px;opacity:.7}70%,100%{r:30px;opacity:0}}";
  const heat = make("image", { width: W, height: H, preserveAspectRatio: "none", style: "image-rendering:pixelated" }, svg);
  const paths = make("g", { "pointer-events": "none" }, svg), blocks = make("g", {}, svg), pins = make("g", {}, svg);
  box.append(svg);
  if (v.label && !["Drag board", "Map"].includes(v.label)) {
    const note = document.createElement("div");
    note.style.cssText = "margin-top:0.5rem;font-size:0.82rem;line-height:1.4;opacity:0.72;text-align:center";
    note.textContent = v.label;
    box.append(note);
  }
  el.replaceChildren(box);
  let points = structuredClone(model.get("points")), boxes = structuredClone(model.get("boxes")), timer, active;
  // Python redraws while you drag: send the next position once the last drawing arrives, or after 60 ms if nothing was drawn.
  let busy = false, moved = false;
  const send = () => { clearTimeout(timer); timer = undefined; moved = false; busy = true; model.set("points", structuredClone(points)); model.set("boxes", structuredClone(boxes)); model.save_changes(); };
  const later = () => { moved = true; busy ? timer ??= setTimeout(send, 60) : send(); };
  const drawn = () => { layers(); busy = false; if (moved) send(); };
  const layers = () => {
    const { heat: src = "", lines = [] } = model.get("layers") || {};
    if (heat.getAttribute("href") !== src) heat.setAttribute("href", src);
    paths.replaceChildren(...lines.map(l => {
      if (l.dots) {
        // A few dots are joints or markers and need to be seen; many dots are a cloud.
        const few = l.x.length < 13, g = make("g", { fill: l.color });
        if (few) g.setAttribute("style", "stroke:var(--lh-bg, #1b1b1b);stroke-width:2.5");
        l.x.forEach((x, i) => make("circle", { cx: X(x), cy: Y(l.y[i]), r: few ? Math.max(7.5, l.width / 2) : l.width / 2 }, g));
        return g;
      }
      const p = make("polyline", { points: l.x.map((x, i) => X(x) + "," + Y(l.y[i])).join(" "), fill: "none", stroke: l.color, "stroke-width": l.width * 1.4, "stroke-linejoin": "round", "stroke-linecap": "round" });
      if (l.dash) p.setAttribute("stroke-dasharray", "2 9");
      return p;
    }));
  };
  const place = () => {
    for (const n of pins.children) {
      const [x, y] = points[n.dataset.key];
      n.setAttribute("transform", "translate(" + X(x) + " " + Y(y) + ")");
      n.setAttribute("aria-label", n.dataset.key + " at " + x + ", " + y);
    }
    [...blocks.children].forEach((n, i) => {
      const [l, r, b, t] = boxes[i];
      for (const [k, a] of Object.entries({ x: X(l), y: Y(t), width: (r - l) * S, height: (t - b) * S })) n.setAttribute(k, a);
      n.setAttribute("aria-label", "Obstacle " + (i + 1) + " at " + l + ", " + b);
    });
  };
  const at = e => { const r = svg.getBoundingClientRect(); return [x0 + (e.clientX - r.left) / r.width * (x1 - x0), y1 - (e.clientY - r.top) / r.height * (y1 - y0)]; };
  const origin = item => item.key !== undefined ? points[item.key] : [boxes[item.index][0], boxes[item.index][2]];
  const move = (item, x, y) => {
    if (item.key !== undefined) points[item.key] = [snap(fit(x, v.reach[0], v.reach[1])), snap(fit(y, v.reach[2], v.reach[3]))];
    else {
      const [l, r, b, t] = boxes[item.index], w = r - l, h = t - b;
      const left = fit(l + snap(x - l), x0, x1 - w), low = fit(b + snap(y - b), y0, y1 - h);
      boxes[item.index] = [left, left + w, low, low + h];
    }
    place();
    later();
  };
  const grab = (node, item) => {
    node.style.cursor = "grab";
    node.setAttribute("tabindex", "0");
    node.setAttribute("role", "button");
    node.addEventListener("pointerdown", e => {
      if (e.button) return;
      e.preventDefault();
      node.focus({ preventScroll: true });
      node.setPointerCapture(e.pointerId);
      const [x, y] = at(e), o = origin(item);
      active = [node, x - o[0], y - o[1]];
      node.style.cursor = "grabbing";
      box.dataset.used = "";
    });
    node.addEventListener("pointermove", e => { if (active?.[0] !== node) return; const [x, y] = at(e); move(item, x - active[1], y - active[2]); });
    const drop = () => { if (active?.[0] !== node) return; active = undefined; node.style.cursor = "grab"; send(); };
    node.addEventListener("pointerup", drop);
    node.addEventListener("pointercancel", drop);
    node.addEventListener("keydown", e => {
      const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key];
      if (!d) return;
      e.preventDefault();
      e.stopPropagation();
      box.dataset.used = "";
      const s = v.snap || (x1 - x0) / 50, o = origin(item);
      move(item, o[0] + d[0] * s, o[1] + d[1] * s);
    });
  };
  boxes.forEach((_, index) => grab(make("rect", { rx: 4, fill: "currentColor", "fill-opacity": 0.16, stroke: "currentColor", "stroke-opacity": 0.45, "stroke-width": 1.5 }, blocks), { index }));
  const tint = ["#60A5FA", "#F472B6", "#2DD4BF", "#FBBF24", "#C084FC"];
  Object.keys(points).forEach((key, i) => {
    const g = make("g", {}, pins);
    g.dataset.key = key;
    make("circle", { r: 24, fill: "transparent" }, g);
    // One lone handle is white, so its color never hints at a line it has nothing to do with.
    const fill = Object.keys(points).length > 1 ? tint[i % 5] : "#f8fafc";
    make("circle", { class: "pulse", r: 14, fill: "none", stroke: fill, "stroke-width": 2 }, g);
    make("circle", { class: "pin", r: 14, fill, stroke: fill === "#f8fafc" ? "#64748b" : "#fff", "stroke-width": 2 }, g);
    make("text", { "text-anchor": "middle", dy: "0.36em", fill: "#0b0f16", style: "font:700 15px system-ui,sans-serif;pointer-events:none" }, g).textContent = key.slice(0, 2);
    grab(g, { key });
  });
  const sync = () => { if (active || timer) return; points = structuredClone(model.get("points")); boxes = structuredClone(model.get("boxes")); place(); };
  place();
  layers();
  model.on("change:layers", drawn);
  model.on("change:points", sync);
  model.on("change:boxes", sync);
  return () => { clearTimeout(timer); model.off("change:layers", drawn); model.off("change:points", sync); model.off("change:boxes", sync); };
}