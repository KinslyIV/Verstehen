const MAX_PARKED = 8;
const MAX_OPENING = 2;
/** A notebook scrolled far away waits this long, and only one does. */
export const AWAY_SECONDS = 60;
/** Move a live frame; returns false when this browser would have to reload it. */
export function moveFrame(parent, frame) {
    const target = parent;
    if (typeof target.moveBefore !== "function" || !parent.isConnected || !frame.isConnected)
        return false;
    try {
        target.moveBefore(frame, null);
        return true;
    }
    catch {
        return false;
    }
}
const parked = [];
let lot;
function release(entry) {
    const index = parked.indexOf(entry);
    if (index < 0)
        return false;
    parked.splice(index, 1);
    entry.stop();
    return true;
}
function removeEmptyLot() {
    if (!parked.length) {
        lot?.remove();
        lot = undefined;
    }
}
function drop(entry) {
    if (release(entry)) {
        entry.frame.remove();
        entry.onDrop?.();
    }
    removeEmptyLot();
}
export function dropParked() { for (const entry of [...parked])
    drop(entry); }
/** Keep a finished notebook running off screen for `ttlSeconds`; `away` parks are the notebooks scrolled out of
 * view, of which one waits. `onDrop` runs when it is let go for good: expiry, the limit, or a lost connection. */
export function parkFrame(key, frame, origin, height, ttlSeconds, { away = false, onDrop, owner } = {}) {
    const doc = frame.ownerDocument;
    const win = doc.defaultView;
    if (!lot?.isConnected) {
        lot = doc.createElement("div");
        lot.inert = true;
        lot.setAttribute("aria-hidden", "true");
        lot.style.cssText = "position:fixed;top:0;left:-20000px;visibility:hidden;pointer-events:none;contain:strict;width:1px;height:1px";
        doc.body.append(lot);
    }
    // Keep the exact size so nothing inside lays out or redraws while it is away.
    const { width, height: tall } = frame.getBoundingClientRect();
    if (!width || !moveFrame(lot, frame)) {
        removeEmptyLot();
        return false;
    }
    frame.style.width = `${width}px`;
    frame.style.height = `${tall}px`;
    frame.style.maxWidth = "none";
    frame.contentWindow?.postMessage({ type: "lh-marimo-parked" }, origin);
    // A frame waits under one entry only: parking it again replaces the first, so one timer owns it.
    for (const earlier of parked.filter(item => item.frame === frame))
        release(earlier);
    const events = new AbortController();
    const timer = win.setTimeout(() => drop(entry), ttlSeconds * 1000);
    const entry = { key, frame, height, away, onDrop, owner, stop() { win.clearTimeout(timer); events.abort(); } };
    win.addEventListener("message", event => {
        if (event.source === frame.contentWindow && event.origin === origin &&
            (event.data?.type === "lh-marimo-disconnected" || event.data?.type === "lh-marimo-error"))
            drop(entry);
    }, { signal: events.signal });
    parked.push(entry);
    if (away)
        for (const other of parked.filter(item => item.away && item !== entry))
            drop(other);
    while (parked.length > MAX_PARKED)
        drop(parked[0]);
    return true;
}
/** Lets go of every frame `owner` has waiting, as when its card is removed. */
export function dropParkedOwned(owner) {
    for (const entry of parked.filter(item => item.owner === owner))
        drop(entry);
}
export const isParked = (key) => parked.some(entry => entry.key === key);
/** Move a kept notebook into `stage`. */
export function takeParked(key, stage) {
    const entry = parked.find(item => item.key === key);
    if (!entry || !stage.isConnected)
        return;
    release(entry);
    const moved = moveFrame(stage, entry.frame);
    removeEmptyLot();
    if (!moved) {
        entry.frame.remove();
        return;
    }
    for (const name of ["width", "height", "max-width"])
        entry.frame.style.removeProperty(name);
    return entry;
}
// Opening every card in a long chat at once makes them all slow. The most recently seen card goes first.
const waiting = [];
let opening = 0;
export function requestOpening(signal, open) {
    if (signal.aborted)
        return false;
    if (opening < MAX_OPENING) {
        opening++;
        return true;
    }
    const entry = { signal, open, cancel() {
            const index = waiting.indexOf(entry);
            if (index >= 0)
                waiting.splice(index, 1);
        } };
    waiting.push(entry);
    signal.addEventListener("abort", entry.cancel, { once: true });
    return false;
}
export function finishOpening() {
    while (waiting.length) {
        const next = waiting.pop();
        next.signal.removeEventListener("abort", next.cancel);
        // Transfer the occupied slot; the next card does not request it again.
        if (!next.signal.aborted) {
            next.open();
            return;
        }
    }
    opening = Math.max(0, opening - 1);
}
// Reserving a card's last height keeps the chat still while its notebook loads.
const STORAGE_KEY = "lh-marimo-heights";
const MAX_HEIGHTS = 150;
const heightsByWindow = new WeakMap();
function readHeights(win) {
    const known = heightsByWindow.get(win);
    if (known)
        return known;
    const heights = {};
    heightsByWindow.set(win, heights);
    try {
        const saved = JSON.parse(win.localStorage.getItem(STORAGE_KEY) ?? "{}");
        if (saved && typeof saved === "object") {
            for (const [slug, sizes] of Object.entries(saved)) {
                if (Array.isArray(sizes) && sizes.every(size => Array.isArray(size) && size.length === 2 && size.every(Number.isFinite)))
                    heights[slug] = sizes;
            }
        }
    }
    catch { /* Storage can be blocked. Heights then last for this window only. */ }
    return heights;
}
export function recallHeight(win, slug, width) {
    const best = readHeights(win)[slug]?.reduce((a, b) => !a || Math.abs(b[0] - width) < Math.abs(a[0] - width) ? b : a, undefined);
    return best && Math.abs(best[0] - width) <= width * 0.12 ? best[1] : undefined;
}
export function rememberHeight(win, slug, width, height) {
    if (width < 1)
        return;
    const all = readHeights(win);
    const roundedWidth = Math.round(width), roundedHeight = Math.round(height);
    if (all[slug]?.some(([w, h]) => w === roundedWidth && h === roundedHeight))
        return;
    const sizes = (all[slug] ?? []).filter(([w]) => Math.abs(w - width) > 24);
    delete all[slug];
    sizes.push([roundedWidth, roundedHeight]);
    all[slug] = sizes.slice(-4);
    for (const old of Object.keys(all).slice(0, -MAX_HEIGHTS))
        delete all[old];
    try {
        win.localStorage.setItem(STORAGE_KEY, JSON.stringify(all));
    }
    catch { /* See readHeights. */ }
}
