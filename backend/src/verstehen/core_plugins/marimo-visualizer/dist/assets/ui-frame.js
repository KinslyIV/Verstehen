import { buildNotebookUrl } from "./contract.js";
import { message } from "./ui-state.js";
import { AWAY_SECONDS, dropParkedOwned, finishOpening, isParked, parkFrame, recallHeight, rememberHeight, requestOpening, takeParked } from "./ui-keepalive.js";
export function element(parent, tag, name, text) {
    const node = parent.ownerDocument.createElement(tag);
    node.className = `lh-marimo-${name}`;
    if (text !== undefined)
        node.textContent = text;
    parent.append(node);
    return node;
}
export function button(parent, label, signal, click) {
    const node = element(parent, "button", "button", label);
    node.type = "button";
    node.addEventListener("click", click, { signal });
    return node;
}
// Host DOM only. Expanding discloses the full scope; only the explicit button persists trust.
export function localExecutionChoice(parent, store, signal, openSettings) {
    const gate = element(parent, "details", "consent");
    element(gate, "summary", "caption", "Run notebooks on this computer");
    element(gate, "p", "caption", "If you allow local Python, all notebooks in this plugin, including saved and future lessons, can run with your permissions. The code can read or change files, use the network and start programs. Turn it off in Marimo Visualizer settings to stop local notebooks.");
    let saving = false;
    const allow = button(gate, "Allow local Python for all notebooks", signal, async () => {
        if (!gate.open || gate.hidden || allow.disabled || store.state.loading || store.state.error || !store.state.loaded || store.state.settings.trustLocalPython)
            return;
        saving = allow.disabled = true;
        result.textContent = "";
        try {
            await store.updateSettings({ trustLocalPython: true }, signal);
        }
        catch (reason) {
            if (!signal.aborted)
                result.textContent = message(reason);
        }
        finally {
            saving = false;
            if (!signal.aborted)
                allow.disabled = store.state.loading || !!store.state.error;
        }
    });
    const result = element(parent, "div", "error");
    result.setAttribute("role", "status");
    const settings = openSettings && button(parent, "Open Settings", signal, openSettings);
    store.subscribe(signal, ({ loaded, loading, error, settings: state }) => {
        gate.hidden = !loaded || state.trustLocalPython;
        allow.disabled = saving || loading || !!error || gate.hidden;
        if (state.trustLocalPython) {
            gate.open = false;
            result.textContent = "";
        }
        if (settings)
            settings.hidden = !loaded || state.trustLocalPython;
    });
}
export function resolveDark(mode, hostDark) {
    return mode === "auto" ? hostDark : mode === "dark";
}
export function buildHostThemePalette(mode, hostDark, readStyles) {
    const dark = resolveDark(mode, hostDark);
    const fallback = dark
        ? { dark, bg: "#18181b", fg: "#fafafa", border: "#3f3f46", muted: "#27272a", mutedFg: "#a1a1aa" }
        : { dark, bg: "#ffffff", fg: "#18181b", border: "#e4e4e7", muted: "#f4f4f5", mutedFg: "#52525b" };
    if (dark !== hostDark)
        return fallback;
    const styles = readStyles();
    const token = (name) => styles.getPropertyValue(`--${name}`).trim();
    return {
        dark, bg: token("card") || token("background") || fallback.bg,
        fg: token("card-foreground") || token("foreground") || fallback.fg,
        border: token("border") || fallback.border, muted: token("muted") || fallback.muted,
        mutedFg: token("muted-foreground") || fallback.mutedFg,
        fontSans: token("font-sans"), fontMono: token("font-mono"),
    };
}
function createThemeSource(doc) {
    const win = doc.defaultView;
    const html = doc.documentElement;
    const listeners = new Set();
    const palettes = new Map();
    const observer = new win.MutationObserver(() => {
        palettes.clear();
        for (const listener of listeners)
            listener();
    });
    observer.observe(html, { attributes: true, attributeFilter: ["class", "style", "data-theme"] });
    return {
        get(mode) {
            const hostDark = html.classList.contains("dark");
            const dark = resolveDark(mode, hostDark);
            let palette = palettes.get(dark);
            if (!palette) {
                palette = buildHostThemePalette(mode, hostDark, () => win.getComputedStyle(html));
                palettes.set(dark, palette);
            }
            return palette;
        },
        subscribe(signal, listener) {
            listeners.add(listener);
            signal.addEventListener("abort", () => {
                listeners.delete(listener);
                if (!listeners.size) {
                    observer.disconnect();
                    themeSources.delete(doc);
                }
            }, { once: true });
        },
    };
}
const themeSources = new WeakMap();
function themeSourceFor(doc) {
    let source = themeSources.get(doc);
    if (!source)
        themeSources.set(doc, source = createThemeSource(doc));
    return source;
}
// The drawer is host UI. Its light-dark() highlight colors must not follow a notebook override.
export function followHostScheme(node, signal) {
    const themes = themeSourceFor(node.ownerDocument);
    const sync = () => { node.style.colorScheme = themes.get("auto").dark ? "dark" : "light"; };
    sync();
    themes.subscribe(signal, sync);
}
let traceId = 0;
function observeStage(stage, child, origin, signal, onResize) {
    const win = stage.ownerDocument.defaultView;
    if (typeof win.ResizeObserver !== "function")
        return;
    let lastStageWidth = Math.round(stage.getBoundingClientRect().width);
    let debounce;
    let trailing;
    function cancel() {
        win.clearTimeout(debounce);
        win.clearTimeout(trailing);
    }
    function relayout() {
        child.contentWindow?.postMessage({ type: "lh-marimo-relayout" }, origin);
    }
    const observer = new win.ResizeObserver(([entry]) => {
        if (!entry)
            return;
        onResize();
        const width = Math.round(entry.contentRect.width);
        if (Math.abs(width - lastStageWidth) < 2)
            return;
        lastStageWidth = width;
        cancel();
        debounce = win.setTimeout(relayout, 60);
        // Charts and grids can settle after the first measurement.
        trailing = win.setTimeout(relayout, 260);
    });
    observer.observe(stage);
    signal.addEventListener("abort", () => { observer.disconnect(); cancel(); }, { once: true });
}
// Tall enough for a stacked lesson at chat width without a second scrollbar.
/** The browser could not load one of the page's own script or style files. */
export const isScriptLoadFailure = text => typeof text === "string" &&
    /dynamically imported module|importing a module script failed|unable to preload css/i.test(text);
const MAX_HEIGHT = 2200;
function addResizeGrip(root, initial, signal, onAuto) {
    const footer = element(root, "div", "size");
    const grip = element(footer, "div", "grip");
    const label = element(footer, "label", "height", "Height (px)");
    const field = element(label, "input", "number");
    field.type = "number";
    field.min = "240";
    field.max = String(MAX_HEIGHT);
    field.placeholder = "Auto";
    field.title = "Set notebook height in pixels; clear for automatic height";
    grip.tabIndex = 0;
    grip.setAttribute("role", "separator");
    grip.setAttribute("aria-orientation", "horizontal");
    grip.setAttribute("aria-label", "Notebook height. Use Up or Down to resize; Home to restore auto-height.");
    grip.title = "Drag to resize · Double-click to reset auto-height";
    grip.setAttribute("aria-valuemin", "240");
    grip.setAttribute("aria-valuemax", String(MAX_HEIGHT));
    let height = initial;
    let lastAuto = initial;
    let manual = false;
    const resize = (px, user = false) => {
        if (user)
            manual = true;
        height = Math.max(240, Math.min(MAX_HEIGHT, Math.round(px)));
        const cssHeight = `${height}px`;
        if (root.style.height !== cssHeight)
            root.style.height = cssHeight;
        if (user)
            field.value = String(height);
        grip.setAttribute("aria-valuenow", String(height));
        grip.setAttribute("aria-valuetext", `${height} pixels, ${manual ? "manual" : "automatic"}`);
    };
    resize(initial);
    let offset = 0;
    const win = root.ownerDocument.defaultView;
    let pending;
    let target = initial;
    function cancelDrag() {
        if (pending !== undefined)
            win.cancelAnimationFrame(pending);
        pending = undefined;
    }
    function resetHeight() {
        cancelDrag();
        manual = false;
        field.value = "";
        resize(lastAuto);
    }
    button(footer, "Auto", signal, resetHeight).title = "Restore automatic notebook height";
    signal.addEventListener("abort", cancelDrag, { once: true });
    field.addEventListener("change", () => {
        cancelDrag();
        if (!field.value)
            resetHeight();
        else if (Number.isFinite(field.valueAsNumber))
            resize(field.valueAsNumber, true);
    }, { signal });
    grip.addEventListener("pointercancel", cancelDrag, { signal });
    grip.addEventListener("dblclick", resetHeight, { signal });
    grip.addEventListener("pointerdown", event => {
        if (!event.isPrimary || event.button !== 0)
            return;
        offset = height - event.clientY;
        grip.setPointerCapture(event.pointerId);
    }, { signal });
    grip.addEventListener("pointermove", event => {
        if (!grip.hasPointerCapture(event.pointerId))
            return;
        target = offset + event.clientY;
        pending ??= win.requestAnimationFrame(() => {
            pending = undefined;
            resize(target, true);
        });
    }, { signal });
    grip.addEventListener("keydown", event => {
        if (event.key === "Home") {
            event.preventDefault();
            resetHeight();
            return;
        }
        if (event.key !== "ArrowUp" && event.key !== "ArrowDown")
            return;
        event.preventDefault();
        cancelDrag();
        resize(height + (event.key === "ArrowDown" ? 20 : -20), true);
    }, { signal });
    return {
        autoResize(px) {
            const next = px + footer.offsetHeight;
            if (next === lastAuto)
                return;
            lastAuto = next;
            onAuto(next);
            if (!manual)
                resize(next);
        },
    };
}
/** Keeps the top edge of `root` where it was while `change` resizes it, by scrolling its scroll area. */
function holdTop(root, change) {
    const before = root.getBoundingClientRect().top;
    change();
    const moved = root.getBoundingClientRect().top - before;
    if (!moved)
        return;
    const win = root.ownerDocument.defaultView;
    for (let node = root.parentElement; node && node !== root.ownerDocument.documentElement; node = node.parentElement) {
        const overflow = win.getComputedStyle(node).overflowY;
        if ((overflow === "auto" || overflow === "scroll") && node.scrollHeight > node.clientHeight) {
            node.scrollTop += moved;
            return;
        }
    }
}
/** `options.owner` names the card whose frame this is, so removing the card can drop its parked frame.
 * `options.place` is `card` (in the conversation) or `panel` (docked in the tab). `options.start` is `near`
 * (a notebook that just arrived starts when it comes into view), `click` (it waits for Load notebook) or `now`.
 * `options.onEvicted` runs when a notebook is let go for good while the card stays. */
export function mountMarimoFrame(container, options) {
    const { store, signal } = options;
    const onState = options.onState ?? (() => { });
    const place = options.place ?? "card";
    signal.throwIfAborted();
    const root = element(container, "div", "frame");
    root.dataset.place = place;
    const doc = root.ownerDocument;
    const win = doc.defaultView;
    const banner = element(root, "div", "banner");
    banner.hidden = true;
    const summary = element(banner, "div", "info");
    const heading = element(summary, "strong", "title");
    heading.setAttribute("role", "alert");
    const feedback = element(summary, "div", "muted");
    const details = element(summary, "details", "details");
    element(details, "summary", "caption", "Technical details");
    const error = element(details, "pre", "diagnostic");
    const actions = element(banner, "div", "actions");
    const retry = button(actions, "Retry", signal, reload);
    const dismiss = button(actions, "Dismiss", signal, () => {
        if (!dismiss.hidden)
            banner.hidden = true;
    });
    const stage = element(root, "div", "stage");
    const status = element(stage, "div", "status");
    const progress = element(status, "span", "progress");
    progress.setAttribute("role", "status");
    localExecutionChoice(status, store, signal, options.openSettings);
    const themes = themeSourceFor(doc);
    let palette;
    let syncTheme;
    let expanded = false;
    let postLayout;
    let keep;
    function syncLayout(next) {
        if (expanded === next)
            return;
        expanded = next;
        // A full-screen card is outside the scroll area that decides which lessons start.
        if (next && !(started && near)) {
            started = near = true;
            render();
        }
        postLayout?.();
    }
    const rootWidth = () => root.getBoundingClientRect?.().width ?? 0;
    // A docked notebook fills the tab; its height is the card's to remember.
    const sizer = place === "panel" ? { autoResize() { } } :
        addResizeGrip(root, recallHeight(win, options.routeSlug, rootWidth()) ?? 540, signal, height => rememberHeight(win, options.routeSlug, rootWidth(), height));
    let frame;
    // A notebook let go for good ends its kernel now instead of after the server's reconnect wait.
    const endKernel = node => { if (node?.dataset.marimoSession)
        void store.endSession(node.dataset.marimoSession); };
    // Every frame this card lets go of for good ends its kernel with it, whatever replaced it.
    function discard(node) {
        node.remove();
        endKernel(node);
    }
    let queued = false, admitted = false;
    // The old lesson stays on screen until its reset copy is ready to replace it.
    let previous;
    function dropPrevious() {
        if (previous)
            discard(previous);
        previous = undefined;
    }
    let loadedRoute;
    let navigation;
    let starting = false;
    let connection = "waiting";
    let settingsTimer;
    let settingsStalled = false;
    function clearSettingsWait() {
        win.clearTimeout(settingsTimer);
        settingsTimer = undefined;
        settingsStalled = false;
    }
    let startupTimer;
    let startupStalled = false;
    function endStartupWait() {
        win.clearTimeout(startupTimer);
        startupTimer = undefined;
        startupStalled = false;
    }
    function watchStartup() {
        if (startupStalled || startupTimer !== undefined)
            return;
        startupTimer = win.setTimeout(() => {
            startupStalled = true;
            fail("The local Python runtime did not report ready within 60 seconds.", "Python is taking longer than expected. Setup may still be running. Retry to check the runtime.");
        }, 60_000);
    }
    let settling;
    let started = options.start === "now";
    let near = place === "panel" || started || typeof win.IntersectionObserver !== "function";
    let reloadedForScript = false;
    let evicted = false; // The notebook was let go to save memory while its card stays.
    let io;
    const loadHere = button(status, "Load notebook", signal, load);
    function load() {
        if (!trusted() || loadHere.hidden)
            return;
        holdTop(root, () => {
            started = near = true;
            evicted = false;
            render();
        });
    }
    loadHere.hidden = true;
    if (!near) {
        function containerOf(el) {
            const tree = el.getRootNode?.();
            return el.assignedSlot || el.parentElement || (tree && "host" in tree ? tree.host : null);
        }
        let scrollRoot = containerOf(root);
        while (scrollRoot && scrollRoot !== doc.documentElement) {
            const ov = win.getComputedStyle(scrollRoot).overflowY;
            if (ov === "auto" || ov === "scroll")
                break;
            scrollRoot = containerOf(scrollRoot);
        }
        io = new win.IntersectionObserver(entries => {
            if (!entries.length)
                return;
            win.clearTimeout(settling);
            const entry = entries[entries.length - 1];
            if (!entry.isIntersecting) {
                near = false;
                maybePark();
                render();
                return;
            }
            const rect = entry.boundingClientRect;
            // Only a notebook that just arrived starts by itself; the others wait for Load notebook.
            const admit = () => { near = true; if (options.start === "near" && !evicted) started = true; render(); };
            if (rect && rect.height > 0 && rect.bottom > 0 && rect.top < win.innerHeight)
                admit();
            else
                settling = win.setTimeout(admit, 120);
        }, { root: scrollRoot && scrollRoot !== doc.documentElement ? scrollRoot : null, rootMargin: "700px 0px" });
        io.observe(root);
    }
    // A finished notebook scrolled far away is parked, one at a time, and stopped for good when it expires.
    function maybePark() {
        const child = frame;
        if (!child || !keep || place === "panel" || expanded)
            return;
        if (doc.activeElement === child || child.contains(doc.activeElement))
            return;
        keep("away");
    }
    function applyTheme(node) {
        node.style.backgroundColor = palette.bg;
        node.style.colorScheme = palette.dark ? "dark" : "light";
    }
    function updateTheme(next) {
        palette = next;
        applyTheme(stage);
        stage.style.color = palette.mutedFg;
    }
    themes.subscribe(signal, render);
    function clearFrame() {
        if (!signal.aborted)
            onState("loading");
        syncTheme = undefined;
        postLayout = undefined;
        keep = undefined;
        navigation?.abort();
        if (frame)
            discard(frame);
        frame = undefined;
        loadedRoute = undefined;
        connection = "waiting";
        stage.dataset.preview = "false";
        banner.hidden = true;
        status.hidden = false;
    }
    function fail(text, action = "Some output may be unavailable. Retry to reload the notebook.", title = "Notebook couldn't render") {
        onState("error");
        dropPrevious();
        heading.textContent = title;
        retry.textContent = connection === "disconnected" ? "Reload" : "Retry";
        dismiss.hidden = connection !== "complete";
        feedback.textContent = action;
        error.textContent = text.slice(0, 1500);
        details.open = false;
        banner.hidden = false;
        status.hidden = true;
    }
    // Never launch Python from a cached card until the persisted local trust choice is known.
    const trusted = () => store.state.loaded && store.state.settings.trustLocalPython === true;
    async function start() {
        if (starting || signal.aborted || !trusted())
            return;
        starting = true;
        progress.textContent = "Warming Python & marimo runtime…";
        try {
            await store.ensureReady();
        }
        catch (reason) {
            if (!signal.aborted && trusted() && !frame) {
                endStartupWait();
                fail(message(reason));
            }
        }
        finally {
            starting = false;
        }
    }
    function render() {
        if (signal.aborted)
            return;
        const { runtime, loaded, loading, error } = store.state;
        const live = trusted();
        const next = themes.get(live ? store.state.settings.themeMode : "auto");
        const paletteChanged = palette !== next;
        if (paletteChanged)
            updateTheme(next);
        const theme = palette.dark ? "dark" : "light";
        const routeKey = `${runtime.baseUrl}|${options.routeSlug}|${theme}`;
        const paused = isParked(routeKey);
        // A copy waiting under another theme or server can't be resumed, so it must not run beside a new one.
        if (!frame && !paused && runtime.baseUrl && options.owner)
            dropParkedOwned(options.owner);
        const wanted = (started || paused) && near;
        const never = live && !wanted && !frame && !paused && !evicted;
        root.dataset.inactive = String(!live || never);
        loadHere.hidden = !live || wanted || paused;
        if (loaded || error)
            clearSettingsWait();
        if (!live) {
            endStartupWait();
            if (!loaded && settingsStalled && !error)
                return;
            clearFrame();
            if (error) {
                fail(error, "Retry to check your local Python permissions.", loaded ? "Couldn't refresh settings" : "Couldn't load settings");
                return;
            }
            if (!loaded && settingsTimer === undefined) {
                settingsTimer = win.setTimeout(() => {
                    settingsStalled = true;
                    fail("Settings did not load within 20 seconds. Python has not been started.", "Settings have not loaded. Retry to check again.");
                }, 20_000);
            }
            if (loaded)
                onState("idle");
            progress.textContent = !loaded ? "Loading visualizer settings…" :
                `Live Python is off. You can ${store.state.settings.includeCode ? "view or download" : "download"} the source without running it. Review the option below or open Marimo Visualizer settings.`;
            return;
        }
        if (!frame && !wanted) {
            endStartupWait();
            status.hidden = false;
            onState("idle");
            progress.textContent = paused ? "Paused while it is out of view." : evicted ?
                "Stopped to save memory. Changes you made in it are reset." : "This notebook runs when you load it.";
            return;
        }
        if (runtime.phase !== "ready" || !runtime.baseUrl) {
            if (error || runtime.phase === "error") {
                endStartupWait();
                clearFrame();
                return fail(error || runtime.error || "Runtime unavailable", "Python is not ready. Retry, or check the runtime in Settings.");
            }
            if (startupStalled)
                return;
            clearFrame();
            watchStartup();
            if (runtime.phase === "idle" && !loading)
                void start();
            progress.textContent = runtime.progressMessage || "Warming Python & marimo runtime…";
            return;
        }
        endStartupWait();
        if (frame && loadedRoute === routeKey) {
            if (paletteChanged) {
                applyTheme(frame);
                syncTheme?.();
            }
            return;
        }
        if (queued)
            return;
        const kept = takeParked(routeKey, stage);
        if (!kept && !admitted) {
            clearFrame();
            progress.textContent = "Opening notebook…";
            if (!requestOpening(signal, () => {
                queued = false;
                // The card may have left the screen, changed or closed while it waited.
                admitted = true;
                try {
                    render();
                }
                finally {
                    if (admitted) {
                        admitted = false;
                        finishOpening();
                    }
                }
            })) {
                queued = true;
                return;
            }
        }
        // Only a new navigation takes ownership of the admission. A resumed
        // notebook leaves it for the waiting callback to pass on.
        if (!kept)
            admitted = false;
        clearFrame();
        progress.textContent = "Opening notebook…";
        const url = buildNotebookUrl(runtime.baseUrl, options.routeSlug, true, theme, true);
        const origin = new URL(url).origin;
        navigation = new AbortController();
        const nav = navigation.signal;
        const child = frame = kept?.frame ?? doc.createElement("iframe");
        loadedRoute = routeKey;
        child.title = options.title;
        child.inert = true;
        child.referrerPolicy = "no-referrer";
        child.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms allow-downloads");
        applyTheme(child);
        let ready = !!kept;
        let revealed = !!kept;
        const id = ++traceId;
        const clock = win.performance;
        const navigationStart = clock?.now();
        // Diagnostic hints only: neither bridge receipt nor removing opacity proves pixels/input.
        // Bounded buffer per phase; live observers can correlate by this non-identifying navigation id.
        function note(phase) {
            if (navigationStart === undefined)
                return;
            const name = `lh-marimo:navigation:${phase}`;
            try {
                clock.clearMeasures(name);
                clock.measure(name, { start: navigationStart, end: clock.now(), detail: { id } });
            }
            catch { /* Unsupported User Timing API must not affect a card. */ }
        }
        let painted = !!kept;
        let fallbackElapsed = false;
        let renderFailed = false;
        let settled = !!kept;
        let slot = !kept;
        let nextHeight;
        let holdTimer;
        const freeSlot = () => { if (slot) {
            slot = false;
            finishOpening();
        } };
        let fallback;
        let renderWatchdog;
        let sent;
        let lastHeight = 0;
        function sendLayout(resized = false) {
            const availableHeight = expanded ? Math.round(stage.getBoundingClientRect().height || stage.clientHeight) : 0;
            if (resized && availableHeight === lastHeight)
                return;
            lastHeight = availableHeight;
            child.contentWindow?.postMessage({ type: "lh-marimo-layout", expanded, availableHeight }, origin);
        }
        postLayout = sendLayout;
        const watchStage = () => observeStage(stage, child, origin, nav, () => { if (expanded)
            sendLayout(true); });
        function applyHeight() {
            win.clearTimeout(holdTimer);
            holdTimer = undefined;
            if (nextHeight !== undefined && !expanded && place === "card")
                sizer.autoResize(nextHeight);
        }
        syncTheme = () => {
            if (!ready || !child.contentWindow)
                return;
            const key = JSON.stringify(palette);
            if (sent === key)
                return;
            child.contentWindow.postMessage({ type: "lh-marimo-theme", ...palette }, origin);
            sent = key;
        };
        function reveal() {
            if (revealed || connection === "disconnected" || (!ready && !settled) || (!painted && (renderFailed || !fallbackElapsed)))
                return;
            revealed = true;
            note(painted ? "reveal-after-hint" : "reveal-fallback");
            win.clearTimeout(fallback);
            win.clearTimeout(renderWatchdog);
            stage.dataset.preview = String(!settled);
            child.inert = false;
            child.classList.add("lh-marimo-loaded");
        }
        function timeoutFailure(text) {
            if (renderFailed || connection !== "waiting")
                return;
            // A deadline is not a navigation boundary: the same notebook can still finish.
            connection = "timed-out";
            freeSlot();
            fail(text, "You can keep waiting or retry to reload the notebook.", "Notebook is taking longer than expected");
        }
        // A bridge handshake, iframe load, or visible introduction is not completion.
        const completion = kept ? undefined : win.setTimeout(() => {
            timeoutFailure("No completed notebook output was reported in 45 seconds.");
        }, 45_000);
        const timeout = kept ? undefined : win.setTimeout(() => {
            timeoutFailure("No bridge handshake within 10 seconds.");
        }, 10_000);
        nav.addEventListener("abort", () => {
            win.clearTimeout(timeout);
            win.clearTimeout(completion);
            win.clearTimeout(holdTimer);
            freeSlot();
            win.clearTimeout(fallback);
            win.clearTimeout(renderWatchdog);
        }, { once: true });
        child.addEventListener("load", () => {
            if (!painted)
                fallback = win.setTimeout(() => { fallbackElapsed = true; reveal(); }, 1800);
        }, { signal: nav, once: true });
        win.addEventListener("message", event => {
            if (!child.contentWindow || event.source !== child.contentWindow || event.origin !== origin)
                return;
            const data = event.data;
            if (!data || typeof data !== "object" || Array.isArray(data) || connection === "disconnected")
                return;
            switch (data.type) {
                case "lh-marimo-ready":
                    if (ready)
                        return;
                    note("bridge-ready");
                    win.clearTimeout(timeout);
                    watchStage();
                    ready = true;
                    // One height change per card: hold early sizes until the output settles, but not forever.
                    holdTimer = win.setTimeout(applyHeight, 2500);
                    progress.textContent = "Waiting for notebook output…";
                    if (!painted && !renderFailed && renderWatchdog === undefined) {
                        renderWatchdog = win.setTimeout(() => {
                            if (fallback === undefined)
                                return timeoutFailure("No iframe load or paint within 4.5 seconds of connecting.");
                            fallbackElapsed = true;
                            reveal();
                        }, 4500);
                    }
                    syncTheme?.();
                    reveal();
                    sendLayout();
                    break;
                case "lh-marimo-session":
                    if (typeof data.id === "string")
                        child.dataset.marimoSession = data.id;
                    break;
                case "lh-marimo-escape":
                    options.onEscape?.();
                    break;
                case "lh-marimo-step":
                    if (expanded && (data.step === 1 || data.step === -1))
                        options.onStep?.(data.step);
                    break;
                case "lh-marimo-paint":
                case "lh-marimo-painted":
                    if (painted)
                        return;
                    note("paint-hint");
                    painted = true;
                    reveal();
                    break;
                case "lh-marimo-rendered":
                case "lh-marimo-settled":
                    if (!settled && (ready || data.type === "lh-marimo-rendered")) {
                        settled = painted = true;
                        dropPrevious();
                        freeSlot();
                        applyHeight();
                        win.clearTimeout(timeout);
                        win.clearTimeout(completion);
                        note("settled");
                        connection = "complete";
                        if (!renderFailed) {
                            banner.hidden = true;
                            onState("ready");
                        }
                        dismiss.hidden = false;
                        status.hidden = true;
                        reveal();
                        stage.dataset.preview = "false";
                        if (!near) {
                            maybePark();
                            render();
                        }
                    }
                    break;
                case "lh-marimo-disconnected":
                    connection = "disconnected";
                    freeSlot();
                    child.inert = true;
                    fail(typeof data.reason === "string" && data.reason.trim() ? data.reason : "Connection to the Python kernel lost.", "Reload to start a new Python session.", "Notebook session disconnected");
                    break;
                case "lh-marimo-height":
                case "lh-marimo-resize":
                    if (expanded || !Number.isFinite(data.height) || data.height <= 0)
                        break;
                    nextHeight = data.height;
                    if (settled || holdTimer === undefined)
                        applyHeight();
                    break;
                case "lh-marimo-error":
                    // A page never fetches a failed script again, so only a new page can recover; once, and never while in use.
                    if (!reloadedForScript && isScriptLoadFailure(data.message) && doc.activeElement !== child) {
                        reloadedForScript = true;
                        reload();
                        break;
                    }
                    if (!renderFailed) {
                        renderFailed = true;
                        freeSlot();
                        fail(typeof data.message === "string" && data.message ? data.message : "Notebook reported an error.");
                    }
                    break;
            }
        }, { signal: nav });
        keep = (kind = "leave") => {
            if (!settled || renderFailed || connection !== "complete")
                return false;
            const away = kind === "away";
            const onDrop = () => {
                endKernel(child);
                options.onEvicted?.();
                if (signal.aborted)
                    return;
                started = false;
                evicted = true;
                render();
            };
            if (!parkFrame(routeKey, child, origin, nextHeight ?? 0, away ? AWAY_SECONDS : store.state.settings.sessionTtlSeconds, { away, onDrop, owner: options.owner }))
                return false;
            frame = undefined;
            return true;
        };
        if (kept) {
            nextHeight = kept.height || undefined;
            connection = "complete";
            status.hidden = true;
            stage.dataset.preview = "false";
            child.inert = false;
            onState("ready");
            child.contentWindow?.postMessage({ type: "lh-marimo-resumed" }, origin);
            syncTheme();
            sendLayout();
            watchStage();
            applyHeight();
            return;
        }
        child.src = url;
        stage.append(child);
    }
    function reload() {
        if (signal.aborted)
            return;
        if (!store.state.loaded || store.state.error) {
            clearSettingsWait();
            void store.resync();
            return;
        }
        if (!trusted())
            return;
        const stalled = startupStalled;
        const refreshRuntime = connection === "timed-out" || connection === "disconnected" || store.state.runtime.phase !== "ready";
        endStartupWait();
        if (frame && connection === "complete" && !refreshRuntime && banner.hidden) {
            dropPrevious();
            previous = frame;
            frame = undefined;
            previous.inert = true;
            previous.classList.add("lh-marimo-previous");
        }
        clearFrame();
        if (stalled) {
            watchStartup();
            void store.resync();
            return;
        }
        if (refreshRuntime) {
            watchStartup();
            void start();
        }
        else
            render();
    }
    signal.addEventListener("abort", () => {
        clearSettingsWait();
        endStartupWait();
        win.clearTimeout(settling);
        io?.disconnect();
        dropPrevious();
        if (frame)
            options.onEvicted?.();
        clearFrame();
        root.remove();
    }, { once: true });
    const leave = store.ctx.onAppEvent('session-leaving', () => keep?.());
    signal.addEventListener('abort', leave, {once:true});
    store.subscribe(signal, render);
    // Running, or about to: a move to another place carries this on so it starts again there.
    const active = () => started || Boolean(frame);
    return { reload, load, syncLayout, keep: kind => keep?.(kind) ?? false, active, root };
}
