import { KEPT_REVISIONS, LESSON_PANEL, TOOL_NAMES, isMarimoToolDetails } from "./contract.js";
import { button, element, mountMarimoFrame } from "./ui-frame.js";
import { NOTEBOOK_ICON } from "./ui-code.js";
import { dropParkedOwned } from "./ui-keepalive.js";

/** The notebooks one lesson's conversation shows, where each runs, and the Marimo tab that lists them.
 * A notebook has one running frame: in its card, or in the tab while it is docked there. */
const sessions = new WeakMap();

export function lessonSession(ctx, sessionId) {
    let all = sessions.get(ctx);
    if (!all)
        sessions.set(ctx, all = new Map());
    let session = all.get(sessionId);
    if (!session)
        all.set(sessionId, session = new LessonSession(ctx, sessionId));
    return session;
}

class LessonSession {
    constructor(ctx, sessionId) {
        this.ctx = ctx;
        this.sessionId = sessionId;
        this.items = new Map();
        this.announced = new Set();
        this.docked = null; // Conversation setting: the notebook docked in the open tab.
        this.returned = new Set(); // Side panel setting: kept in the conversation for this visit.
        this.selected = null;
        this.panel = null;
        this.listeners = new Set();
        this.pendingFocus = null;
        this.saved = new Map(); // id -> the notebooks the lesson saved, whether or not their card is on screen.
        this.runtime = null; // The store and settings link that frames without a card need.
        const hosting = ctx.app.onPanelHostChange(LESSON_PANEL, hosted => {
            // Closing the panel returns the docked notebook; another tab keeps it docked.
            if (hosted)
                return;
            for (const item of this.items.values())
                if (!item.card)
                    item.release();
            if (this.docked) {
                this.docked = null;
                this.sync();
            }
        });
        const setting = ctx.app.lessonItems.onChange(() => {
            this.docked = this.selected = null;
            this.returned.clear();
            this.sync();
        });
        ctx.signal.addEventListener("abort", () => { hosting(); setting(); }, { once: true });
    }
    get inPanelSetting() { return this.ctx.app.lessonItems.placement(LESSON_PANEL, this.sessionId) === "panel"; }
    /** False where there is no tab to move to: on the phone, or in a session without this tab. */
    canMove() { return this.ctx.app.lessonItems.canMove(LESSON_PANEL, this.sessionId); }
    homeOf(id) {
        if (this.inPanelSetting)
            return this.returned.has(id) ? "card" : "panel";
        return this.docked === id ? "panel" : "card";
    }
    /** What the lesson holds, newest first: its saved notebooks, then cards that are still arriving. */
    ordered() {
        return [...this.items.values()].filter(item => item.rank >= 0 || item.order?.isConnected)
            .sort((a, b) => {
            if (a.rank >= 0 && b.rank >= 0)
                return b.rank - a.rank;
            if (a.rank >= 0 || b.rank >= 0)
                return a.rank >= 0 ? 1 : -1;
            return a.order.compareDocumentPosition(b.order) & 4 /* FOLLOWING */ ? 1 : -1;
        });
    }
    /** The notebook the open tab holds. */
    shownId() {
        if (!this.inPanelSetting)
            return this.docked && this.items.has(this.docked) ? this.docked : null;
        const inPanel = this.ordered().filter(item => this.homeOf(item.id) === "panel");
        return (inPanel.find(item => item.id === this.selected) ?? inPanel[0])?.id ?? null;
    }
    subscribe(listener) {
        this.listeners.add(listener);
        return () => this.listeners.delete(listener);
    }
    /** A card appeared for this notebook: it takes over the one the lesson already lists, if any. */
    attachCard(parts) {
        const item = this.items.get(parts.id) ?? new LessonItem(this, parts);
        item.attach(parts);
        this.items.set(item.id, item);
        this.available();
        this.sync();
        return item;
    }
    /** The card went away; a notebook the lesson still saves stays listed without it. */
    detachCard(item) {
        if (this.items.get(item.id) !== item)
            return;
        item.release();
        item.detach();
        if (this.saved.has(item.id))
            // A rewind drops the card a moment before the saved list; wait so the notebook does not restart just to end.
            return void requestAnimationFrame(() => this.ctx.signal.aborted || this.sync());
        this.forget(item);
        this.sync();
    }
    forget(item) {
        item.release();
        this.items.delete(item.id);
        if (this.docked === item.id)
            this.docked = null;
        if (this.selected === item.id)
            this.selected = null;
        this.available();
    }
    available() {
        this.ctx.setPanelAvailable(LESSON_PANEL, this.sessionId, this.items.size > 0);
    }
    /** The notebooks the whole lesson saved, oldest first, including those above the messages the thread shows.
     * `library` holds the notebooks that still exist, once known; deleted ones are not listed. */
    setSaved(calls, library = null) {
        this.saved = new Map();
        calls.forEach((call, rank) => {
            const details = call.result.details;
            if (call.result.isError || !isMarimoToolDetails(details) || (library && !library.has(details.visualizerId)))
                return;
            this.saved.set(call.toolCallId, { details, rank });
        });
        for (const item of [...this.items.values()]) {
            const saved = this.saved.get(item.id);
            item.rank = saved?.rank ?? -1;
            if (!saved && !item.card)
                this.forget(item);
        }
        for (const [id, { details, rank }] of this.saved)
            if (!this.items.has(id)) {
                const item = new LessonItem(this, { id, title: details.title });
                item.details = details;
                item.rank = rank;
                this.items.set(id, item);
            }
        this.available();
        this.sync();
    }
    /** A frame for a notebook whose card is not on screen: it only ever runs in the tab. */
    buildWithoutCard(item, host, place) {
        const { store, openSettings } = this.runtime;
        const own = new AbortController();
        const saved = store.state.visualizers.find(visualizer => visualizer.id === item.details.visualizerId);
        const record = saved && saved.revision - item.details.revision >= KEPT_REVISIONS ? saved : { ...item.details, id: item.details.visualizerId };
        const api = mountMarimoFrame(host, { ...record, store, signal: AbortSignal.any([this.ctx.signal, own.signal]), openSettings, place, start: item.asked || item.wantsRunning ? "now" : "click", owner: item.owner });
        return { api, stop: () => own.abort() };
    }
    /** A new notebook: dot the tab, and with the Side panel setting open a closed panel on it. */
    announce(item) {
        if (this.announced.has(item.id))
            return;
        this.announced.add(item.id);
        this.ctx.announceItem({
            panelId: LESSON_PANEL, sessionId: this.sessionId, itemId: item.id,
            label: `New notebook: ${item.title}`, opens: this.inPanelSetting,
        });
    }
    /** The learner chose this notebook for the tab. */
    choose(id) {
        if (!this.items.has(id))
            return;
        this.returned.delete(id);
        this.items.get(id).ask();
        this.selected = id;
        if (!this.inPanelSetting)
            this.docked = id;
        this.sync();
    }
    moveBack(id, keyboard = false) {
        this.items.get(id)?.card?.beforeMove();
        this.returned.add(id);
        if (this.docked === id)
            this.docked = null;
        if (this.selected === id)
            this.selected = null;
        this.pendingFocus = keyboard ? { id, side: "card" } : null;
        // A tab shown in the main pane hides the conversation; the notebook went back to a card nobody can see.
        this.ctx.app.showConversation();
        this.sync();
    }
    showInPanel(id, keyboard = false) {
        this.items.get(id)?.card?.beforeMove();
        this.choose(id);
        this.pendingFocus = keyboard ? { id, side: "panel" } : null;
        this.ctx.app.openPanel(LESSON_PANEL, this.sessionId, id);
    }
    /** The tab's stage is on screen; the notebook it holds starts there. */
    attachPanel(panel) {
        this.panel = panel;
        if (!this.inPanelSetting && !this.docked)
            this.docked = this.selected && this.items.has(this.selected) ? this.selected : this.ordered()[0]?.id ?? null;
        this.sync();
    }
    /** Another tab or the closed panel took the stage: the notebook steps aside before it goes. */
    parkPanel() {
        for (const item of this.items.values())
            if (item.place === "panel")
                item.relocate(null);
    }
    detachPanel() {
        this.panel = null;
        // On the phone, or with the panel closed, the notebook goes home with the tab.
        if (!this.inPanelSetting && !this.ctx.app.panelHosted(LESSON_PANEL))
            this.docked = null;
        this.sync();
    }
    sync() {
        for (const item of [...this.items.values()])
            item.sync();
        for (const listener of [...this.listeners])
            listener();
        const wanted = this.pendingFocus;
        if (wanted) {
            this.pendingFocus = null;
            // The control may still be coming back on screen, so it is tried for a few frames.
            const attempt = left => {
                const done = wanted.side === "card" ? this.items.get(wanted.id)?.card?.focusMove() : this.panel?.focusBack?.();
                if (!done && left > 0)
                    requestAnimationFrame(() => attempt(left - 1));
            };
            queueMicrotask(() => attempt(20));
        }
    }
}

/** One conversation card's notebook: where it runs now, and how to start it there. */
export class LessonItem {
    constructor(session, { id, title }) {
        Object.assign(this, { session, id, title });
        this.card = this.order = this.build = this.details = null;
        this.rank = -1; // Where the lesson saved it; -1 while only a card that is still arriving shows it.
        this.owner = `${session.sessionId}|${id}`;
        this.wantsRunning = false; // The last frame was running or opening, so the next place starts it too.
        this.asked = false; // The learner chose it for the tab; merely opening the tab starts nothing.
        this.place = null;
        this.host = null;
        this.instance = null;
    }
    ask() {
        this.asked = true;
        if (this.place === "panel")
            this.instance?.api.load();
    }
    attach({ title, order, card, build }) {
        Object.assign(this, { title, order, card, build });
    }
    detach() {
        this.card = this.order = this.build = null;
    }
    sync() {
        const { session } = this;
        const home = session.homeOf(this.id);
        const shown = home === "panel" && session.panel && session.shownId() === this.id;
        if (!this.card) {
            // Without a card the notebook only runs in the tab; going home just ends it.
            if (shown)
                this.relocate({ place: "panel", host: session.panel.host });
            else if (home === "card")
                this.release();
            else
                this.relocate(null);
            return;
        }
        // The card's slot must be on screen while the frame leaves it, and hidden only afterwards.
        if (home === "card")
            this.card.setDocked(false);
        this.relocate(home === "card" ? { place: "card", host: this.card.slot } : shown ? { place: "panel", host: session.panel.host } : null);
        if (home === "panel")
            this.card.setDocked(true);
    }
    /** The card is gone: its frame stops, and one waiting in the parking lot goes with it. */
    release() {
        this.instance?.stop();
        this.instance = this.host = this.place = null;
        this.asked = this.wantsRunning = false;
        dropParkedOwned(this.owner);
    }
    /** Moves the running frame: the old copy is parked and stopped, and the new one takes it, so there is only one. */
    relocate(want) {
        if ((want?.host ?? null) === this.host)
            return;
        if (this.instance) {
            this.wantsRunning = this.instance.api.active();
            this.instance.api.keep("move");
            this.instance.stop();
            this.instance = null;
        }
        this.host = want?.host ?? null;
        this.place = want?.place ?? null;
        if (want)
            this.instance = this.card ? this.build(want.host, want.place, this.wantsRunning, this.asked) : this.session.buildWithoutCard(this, want.host, want.place);
    }
}

function fillHeight(root, signal) {
    const win = root.ownerDocument.defaultView;
    let host = root.parentElement;
    while (host && !["auto", "scroll"].includes(win.getComputedStyle(host).overflowY))
        host = host.parentElement;
    if (!host)
        return;
    const apply = () => { root.style.height = `${host.clientHeight}px`; };
    apply();
    if (typeof win.ResizeObserver !== "function")
        return;
    const watch = new win.ResizeObserver(apply);
    watch.observe(host);
    signal.addEventListener("abort", () => watch.disconnect(), { once: true });
}

export function registerLessonPanel(ctx) {
    return ctx.registerPanel({
        id: LESSON_PANEL, name: "Marimo", icon: NOTEBOOK_ICON, sessions: ["teaching"], onDemand: true,
        mount: (container, mount) => mountLessonPanel(ctx, container, mount),
    });
}

function mountLessonPanel(ctx, container, { sessionId, itemId, signal, onSelectItem }) {
    const session = lessonSession(ctx, sessionId);
    const root = element(container, "div", "lesson");
    const bar = element(root, "div", "lesson-bar");
    const choose = element(bar, "select", "lesson-choose");
    choose.setAttribute("aria-label", "Choose notebook");
    choose.addEventListener("change", () => session.choose(choose.value), { signal });
    const back = button(bar, "Move back to conversation", signal, event => {
        const id = session.shownId();
        if (id)
            session.moveBack(id, event?.detail === 0);
    });
    back.setAttribute("aria-label", "Move back to conversation");
    const focusBack = () => {
        back.focus({ preventScroll: true });
        return back.ownerDocument.activeElement === back;
    };
    const empty = element(root, "p", "caption", "Choose a notebook to show it here, or press Move to panel on one in the conversation.");
    const stage = element(root, "div", "lesson-stage");
    fillHeight(root, signal);
    function render() {
        const shown = session.shownId();
        choose.replaceChildren();
        for (const item of session.ordered()) {
            const option = element(choose, "option", "lesson-option", item.title);
            option.value = item.id;
            option.selected = item.id === shown;
        }
        if (!shown) {
            const none = element(choose, "option", "lesson-option", "Choose a notebook");
            none.value = "";
            none.selected = true;
        }
        back.disabled = !shown;
        empty.hidden = Boolean(shown);
        stage.hidden = !shown;
    }
    const stops = [
        session.subscribe(render),
        onSelectItem(id => session.choose(id)),
        // The tab leaves the page before this cleanup runs, so the notebook steps out first.
        ctx.app.onBeforeRemoval(container, () => session.parkPanel()),
    ];
    if (itemId)
        session.choose(itemId);
    session.attachPanel({ host: stage, focusBack });
    render();
    signal.addEventListener("abort", () => {
        for (const stop of stops)
            stop();
        session.detachPanel();
        root.remove();
    }, { once: true });
}

/** Lists the notebooks the lesson saved in the Marimo tab, even those whose messages the thread has not loaded. */
export function watchSavedNotebooks(ctx, store, openSettings) {
    let shown = null;
    let saved = [];
    let library = null;
    store.subscribe(ctx.signal, state => {
        if (!state.loaded || state.loading || state.error)
            return;
        const ids = new Set(state.visualizers.map(item => item.id));
        if (library && ids.size === library.size && [...ids].every(id => library.has(id)))
            return;
        library = ids;
        if (shown)
            lessonSession(ctx, shown).setSaved(saved, library);
    });
    ctx.app.lessonItems.watchSaved([TOOL_NAMES.visualize, TOOL_NAMES.update], (sessionId, calls) => {
        if (shown && shown !== sessionId)
            lessonSession(ctx, shown).setSaved([]);
        shown = sessionId;
        saved = calls;
        if (!sessionId)
            return;
        const session = lessonSession(ctx, sessionId);
        session.runtime = { store, openSettings };
        session.setSaved(calls, library);
    });
}
