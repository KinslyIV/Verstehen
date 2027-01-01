import { KEPT_REVISIONS, isMarimoToolDetails } from "./contract.js";
import { button, element, followHostScheme, localExecutionChoice, mountMarimoFrame } from "./ui-frame.js";
import { message } from "./ui-state.js";
import { lessonSession } from "./ui-lesson.js";
export function extractToolDiagnostic(tool) {
    const details = tool.result?.details;
    const stage = typeof details?.stage === "string" ? details.stage.trim().slice(0, 32) : "";
    let error = typeof details?.error === "string" ? details.error.trim() : "";
    if (!error && !tool.result?.isError)
        return null;
    error ||= tool.result?.text.trim() ||
        "No diagnostic provided.";
    const summary = error.length > 300 ? `${error.slice(0, 299)}…` : error;
    return `${stage || "Visualizer error"}: ${summary}`;
}
/** A draft the tutor is about to fix, not something the learner has to act on. */
export function isFailedDraft(tool) {
    const details = tool.result?.details;
    return tool.result && !tool.result.isError && !!details && typeof details === "object" &&
        "stage" in details && typeof details.stage === "string" && !!details.stage && "error" in details && !!details.error;
}
export function extractToolDetails(tool, diagnostic = extractToolDiagnostic(tool)) {
    if (!tool.result || diagnostic)
        return null;
    const details = tool.result?.details;
    return isMarimoToolDetails(details) ? details : null;
}
const paths = {
    code: '<path d="m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16"/>',
    download: '<path d="M12 3v12m-5-5 5 5 5-5M3 16v3a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-3"/>',
    reload: '<path d="M3 12a9 9 0 1 1 3 6.7M3 4v8h8"/>',
    previous: '<path d="m15 5-7 7 7 7"/>',
    next: '<path d="m9 5 7 7-7 7"/>',
    maximize: '<path d="M9 3H3v6m12-6h6v6M3 15v6h6m12-6v6h-6"/>',
    toPanel: '<path d="M3 12h11m-4-4 4 4-4 4M17 4v16"/>',
    minimize: '<path d="M3 9h6V3m6 0v6h6M3 15h6v6m6 0v-6h6"/>',
};
function iconButton(parent, icon, label, signal, click) {
    const node = button(parent, "", signal, click);
    node.className = "lh-marimo-icon";
    node.title = label;
    node.setAttribute("aria-label", label);
    setIcon(node, icon);
    return node;
}
function setIcon(node, icon) {
    node.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[icon]}</svg>`;
}
// Lessons on the page, so full screen can move between them.
const lessons = new Map();
function lessonOrder() {
    return [...lessons.keys()].filter(card => card.isConnected)
        .sort((a, b) => a.compareDocumentPosition(b) & 4 /* DOCUMENT_POSITION_FOLLOWING */ ? -1 : 1);
}
function addExpandToggle(card, controls, signal, syncLayout) {
    const doc = card.ownerDocument;
    const win = doc.defaultView;
    let promoted = false;
    let returnFocus;
    const steps = element(controls, "div", "steps");
    iconButton(steps, "previous", "Previous lesson (Left arrow)", signal, () => step(-1));
    const place = element(steps, "span", "place");
    iconButton(steps, "next", "Next lesson (Right arrow)", signal, () => step(1));
    function step(by) {
        const all = lessonOrder(), next = all[(all.indexOf(card) + by + all.length) % all.length];
        if (!next || next === card || card.dataset.expanded !== "true")
            return;
        returnFocus = undefined;
        setExpanded(false);
        // Leaving full screen should land on the lesson that was open.
        next.scrollIntoView({ block: "nearest" });
        lessons.get(next)?.(true);
    }
    const toggle = iconButton(controls, "maximize", "Expand visualizer", signal, () => {
        setExpanded(card.dataset.expanded !== "true");
    });
    toggle.title = "Expand view (Esc to exit)";
    toggle.setAttribute("aria-pressed", "false");
    function onKey(event) {
        if (event.defaultPrevented)
            return;
        if ((event.key === "ArrowLeft" || event.key === "ArrowRight") && !event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey) {
            if (event.composedPath().some(node => "matches" in node && node.matches("input, pre, [role=separator]")))
                return;
            event.preventDefault();
            return step(event.key === "ArrowLeft" ? -1 : 1);
        }
        if (event.key !== "Escape")
            return;
        event.preventDefault();
        setExpanded(false);
    }
    function onBackdrop(event) {
        // Keyboard activations on controls can have synthetic (0, 0) coordinates.
        const path = event.composedPath();
        if (path[0] !== card && path.includes(card))
            return;
        const { left, right, top, bottom } = card.getBoundingClientRect();
        if (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom) {
            event.preventDefault();
            event.stopPropagation();
            setExpanded(false);
        }
    }
    function setExpanded(expanded) {
        if (expanded === (card.dataset.expanded === "true"))
            return;
        if (expanded) {
            const all = lessonOrder();
            steps.hidden = all.length < 2;
            place.textContent = `${all.indexOf(card) + 1} / ${all.length}`;
            const active = card.getRootNode?.()?.activeElement ?? doc.activeElement;
            returnFocus = active && active !== doc.body && "focus" in active ? active : toggle;
            card.dataset.expanded = "true";
            if (typeof card.showPopover === "function") {
                card.setAttribute("popover", "manual");
                try {
                    card.showPopover();
                    promoted = true;
                }
                catch {
                    card.removeAttribute("popover");
                }
            }
            win.addEventListener("keydown", onKey, { signal });
            win.addEventListener("click", onBackdrop, { capture: true, signal });
        }
        else {
            win.removeEventListener("keydown", onKey);
            win.removeEventListener("click", onBackdrop, true);
            if (promoted) {
                try {
                    card.hidePopover();
                }
                catch { /* The host may already have detached the card. */ }
                card.removeAttribute("popover");
                promoted = false;
            }
            delete card.dataset.expanded;
        }
        setIcon(toggle, expanded ? "minimize" : "maximize");
        if (expanded)
            element(toggle, "span", "exit-label", "Exit");
        toggle.title = expanded ? "Exit expanded view (Esc)" : "Expand view (Esc to exit)";
        toggle.setAttribute("aria-label", expanded ? "Exit expanded view" : "Expand visualizer");
        toggle.setAttribute("aria-pressed", String(expanded));
        syncLayout(expanded);
        if (expanded)
            toggle.focus({ preventScroll: true });
        else {
            if (!signal.aborted)
                (returnFocus?.isConnected === false ? toggle : returnFocus)?.focus({ preventScroll: true });
            returnFocus = undefined;
        }
    }
    lessons.set(card, setExpanded);
    signal.addEventListener("abort", () => { if (lessons.get(card) === setExpanded)
        lessons.delete(card); }, { once: true });
    return { exit: () => setExpanded(false), step };
}
const MAX_HIGHLIGHTED = 32_768;
// Colors are optional. Copy and download always use the original string, not this DOM.
async function highlightSource(pre, text, ui, signal) {
    if (!text || text.length > MAX_HIGHLIGHTED)
        return;
    try {
        const runs = await ui.highlightCode(text, "python");
        if (signal.aborted || runs.map(run => run.text).join("") !== text)
            return;
        pre.replaceChildren(...runs.map(run => {
            const span = pre.ownerDocument.createElement("span");
            span.textContent = run.text;
            span.style.color = `light-dark(${run.light || "currentColor"}, ${run.dark || "currentColor"})`;
            return span;
        }));
    }
    catch { /* The plain source stays readable. */ }
}
let drawerId = 0;
function mountNotebook(body, bar, dot, store, signal, record, openSettings, tool) {
    const controls = element(bar, "div", "controls");
    const feedback = element(body, "div", "error");
    feedback.setAttribute("role", "status");
    const drawer = element(body, "section", "drawer");
    followHostScheme(drawer, signal);
    drawer.id = `lh-marimo-source-${++drawerId}`;
    drawer.hidden = true;
    drawer.setAttribute("aria-label", "Python source");
    const header = element(drawer, "header", "source-bar");
    element(header, "strong", "caption", "Python source");
    const code = element(drawer, "pre", "source");
    code.tabIndex = 0;
    code.setAttribute("aria-label", "Notebook source code");
    let raw;
    let read;
    async function readRevision(request) {
        const result = await store.getSource(record.id, request, record.revision);
        if (result.id !== record.id || result.revision !== record.revision || result.file !== record.file ||
            result.routeSlug !== record.routeSlug || typeof result.code !== "string") {
            throw new Error("The returned source does not match this notebook revision.");
        }
        return result;
    }
    let reset;
    const copy = button(header, "Copy", signal, async () => {
        const current = read;
        if (raw === undefined)
            return;
        let label = "Copied";
        try {
            await body.ownerDocument.defaultView.navigator.clipboard.writeText(raw);
        }
        catch {
            label = "Copy failed";
        }
        if (signal.aborted || current !== read)
            return;
        copy.textContent = label;
        clearTimeout(reset);
        reset = setTimeout(() => { copy.textContent = "Copy"; }, 1500);
    });
    button(header, "Close", signal, () => { closeSource(); source.focus(); });
    function closeSource() {
        read?.abort();
        read = undefined;
        raw = undefined;
        clearTimeout(reset);
        copy.textContent = "Copy";
        drawer.hidden = true;
        code.setAttribute("aria-busy", "false");
        code.textContent = "";
        source.setAttribute("aria-expanded", "false");
    }
    // Unwind the top layer before the frame's abort handler removes the notebook.
    signal.addEventListener("abort", () => expand.exit(), { once: true });
    const slot = element(body, "div", "slot");
    const dock = element(body, "div", "dock");
    element(dock, "span", "caption", "In the Marimo panel");
    const lesson = tool.sessionId && tool.toolCallId ? lessonSession(store.ctx, tool.sessionId) : null;
    let item = null;
    let current = null;
    let built = 0;
    function build(host, place, resume = false, asked = false) {
        const own = new AbortController();
        // A notebook that arrives while the learner watches starts by itself, as does one that was running
        // before it moved and one the learner chose for the tab; others wait for Load notebook.
        const first = built++ === 0;
        const start = place === "panel" ? (resume || asked ? "now" : "click") : resume || (first && tool.arrived) ? "near" : "click";
        const api = mountMarimoFrame(host, { ...record, store, signal: AbortSignal.any([signal, own.signal]), openSettings, place, start, owner: lesson && `${tool.sessionId}|${tool.toolCallId}`,
            onEscape: () => expand.exit(), onStep: by => expand.step(by), onState(state) {
                dot.dataset.state = state;
                dot.title = `Notebook: ${state}`;
            } });
        return current = { api, stop: () => own.abort() };
    }
    const frame = { reload: () => current?.api.reload(), syncLayout: expanded => current?.api.syncLayout(expanded) };
    const moveToPanel = iconButton(controls, "toPanel", "Move to panel", signal, event => item && lesson.showInPanel(item.id, event.detail === 0));
    moveToPanel.hidden = true;
    if (lesson) {
        const id = tool.toolCallId;
        const show = button(dock, "Show", signal, event => lesson.showInPanel(id, event.detail === 0));
        const back = button(dock, "Move back", signal, event => lesson.moveBack(id, event.detail === 0));
        show.setAttribute("aria-label", `Show ${record.title} in the Marimo panel`);
        back.setAttribute("aria-label", `Move ${record.title} back to the conversation`);
        item = lesson.attachCard({ id, title: record.title, order: body, build, card: {
                slot,
                setDocked(docked) {
                    body.dataset.docked = String(docked);
                    moveToPanel.hidden = docked || !lesson.canMove();
                },
                beforeMove: () => expand.exit(),
                focusMove() {
                    moveToPanel.focus({ preventScroll: true });
                    return body.ownerDocument.activeElement === moveToPanel;
                },
            } });
        if (tool.arrived)
            lesson.announce(item);
        signal.addEventListener("abort", () => lesson.detachCard(item), { once: true });
    }
    else
        build(slot, "card");
    const source = iconButton(controls, "code", "View Python Source", signal, async () => {
        if (!drawer.hidden || source.hidden)
            return closeSource();
        drawer.hidden = false;
        source.setAttribute("aria-expanded", "true");
        copy.disabled = true;
        code.setAttribute("aria-busy", "true");
        code.textContent = "Loading Python source…";
        code.focus();
        read = new AbortController();
        const request = AbortSignal.any([signal, read.signal]);
        try {
            const result = await readRevision(request);
            if (request.aborted)
                return;
            code.textContent = raw = result.code;
            copy.disabled = false;
            void highlightSource(code, result.code, store.ctx.ui, request);
        }
        catch (error) {
            if (!request.aborted)
                code.textContent = message(error);
        }
        finally {
            if (!request.aborted)
                code.setAttribute("aria-busy", "false");
        }
    });
    drawer.addEventListener("keydown", event => {
        if (event.key === "Escape") {
            event.preventDefault();
            closeSource();
            source.focus();
        }
    }, { signal });
    source.setAttribute("aria-controls", drawer.id);
    source.setAttribute("aria-expanded", "false");
    element(source, "span", "source-label", "Source");
    const reload = iconButton(controls, "reload", "Reset all controls", signal, frame.reload);
    store.subscribe(signal, ({ settings, loaded }) => {
        reload.hidden = !loaded || !settings.trustLocalPython;
        source.hidden = !settings.includeCode;
        if (source.hidden && !drawer.hidden)
            closeSource();
    });
    const download = iconButton(controls, "download", "Download .py", signal, async () => {
        download.disabled = true;
        feedback.textContent = "";
        try {
            const result = await readRevision(signal);
            if (signal.aborted)
                return;
            const link = body.ownerDocument.createElement("a");
            link.href = URL.createObjectURL(new Blob([result.code], { type: "text/x-python;charset=utf-8" }));
            link.download = result.file;
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 0);
        }
        catch (error) {
            if (!signal.aborted)
                feedback.textContent = message(error);
        }
        finally {
            if (!signal.aborted)
                download.disabled = false;
        }
    });
    const expand = addExpandToggle(body, controls, signal, frame.syncLayout);
    signal.addEventListener("abort", () => { closeSource(); controls.remove(); feedback.remove(); drawer.remove(); }, { once: true });
}
export function toolRenderer(toolName, store, openSettings) {
    return { toolName, mount(container, tool) {
            if (tool.signal.aborted)
                return;
            const root = element(container, "section", "card");
            const bar = element(root, "header", "bar");
            const dot = element(bar, "span", "dot");
            dot.setAttribute("aria-hidden", "true");
            const title = element(bar, "strong", "title");
            const diagnostic = extractToolDiagnostic(tool);
            const details = extractToolDetails(tool, diagnostic);
            if (!details) {
                const input = tool.input;
                if (input && typeof input === "object" && "title" in input && typeof input.title === "string")
                    title.textContent = input.title;
                if (diagnostic && isFailedDraft(tool)) {
                    dot.dataset.state = "idle";
                    const more = element(root, "details", "draft");
                    element(more, "summary", "muted", "A first draft that did not pass its checks. The tutor can fix it.");
                    element(more, "pre", "diagnostic", diagnostic);
                    tool.signal.addEventListener("abort", () => root.remove(), { once: true });
                    return;
                }
                const busy = !tool.result && !tool.stopped;
                dot.dataset.state = diagnostic ? "error" : busy ? "loading" : "idle";
                const status = element(root, "div", "notice", diagnostic ?? (busy ?
                    "Validating Python & building interactive visualizer…" : tool.stopped ? "Stopped" : "No notebook details were returned."));
                status.setAttribute("role", "status");
                if (busy)
                    element(status, "div", "shimmer");
                // A first create can fail before there's a notebook (and before mountNotebook runs).
                // Preserve its diagnostic. Opening the plugin page never requests execution or retries the call.
                if (diagnostic) {
                    localExecutionChoice(root, store, tool.signal, openSettings);
                    const error = element(root, "div", "error");
                    error.setAttribute("role", "status");
                    const retry = button(root, "Retry", tool.signal, () => void store.resync());
                    store.subscribe(tool.signal, state => {
                        error.textContent = state.error ? `Couldn't refresh settings: ${state.error}` : "";
                        retry.hidden = !state.error;
                    });
                }
            }
            else {
                let active;
                let revision;
                let confirmedDeleted = false;
                const missing = element(root, "div", "notice", "This visualizer was deleted.");
                store.subscribe(tool.signal, state => {
                    const saved = state.visualizers.find(item => item.id === details.visualizerId);
                    if (confirmedDeleted && !saved)
                        return;
                    // Keep the version this message describes. Older ones may have been pruned, so those show the newest.
                    const record = saved && saved.revision - details.revision >= KEPT_REVISIONS ? saved : { ...details, id: details.visualizerId };
                    title.textContent = title.title = record.title;
                    confirmedDeleted = !saved && state.loaded && !state.loading && !state.error;
                    missing.hidden = !confirmedDeleted;
                    if (confirmedDeleted) {
                        active?.abort();
                        active = undefined;
                        revision = undefined;
                        dot.dataset.state = "idle";
                        dot.title = "";
                    }
                    else if (revision !== record.revision) {
                        active?.abort();
                        active = new AbortController();
                        revision = record.revision;
                        mountNotebook(root, bar, dot, store, AbortSignal.any([tool.signal, active.signal]), record, openSettings, tool);
                    }
                });
            }
            tool.signal.addEventListener("abort", () => root.remove(), { once: true });
        } };
}
