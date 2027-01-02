import { CODE_PANEL, CODE_TOPICS, LINK_REFUSED_EVENT, RPC_OPS } from "./contract.js";
import { button, element, localExecutionChoice } from "./ui-frame.js";
import { message } from "./ui-state.js";
export const NOTEBOOK_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/></svg>';
/** Adds the Marimo tab to Code sessions and announces each new notebook through the shared notices. */
export function registerCodePanel(ctx, store) {
    ctx.onNotification(CODE_TOPICS.created, ({ sessionId, id, title }) => ctx.announceItem({ panelId: CODE_PANEL, sessionId, itemId: id, label: `New notebook: ${title}` }));
    return ctx.registerPanel({
        id: CODE_PANEL, name: "Marimo", icon: NOTEBOOK_ICON, sessions: ["code"],
        mount: (container, mount) => mountCodePanel(ctx, store, container, mount),
    });
}
/** The notebook each session last ran in the tab, and its server run: coming back to the tab shows it again. */
const running = new Map();
/** Without an opener the call never says whether it worked: the desktop shell reports a refusal by event. */
export function openInBrowser(url) {
    window.open(url, "_blank", "noopener,noreferrer");
}
function mountCodePanel(ctx, store, container, { sessionId, itemId, signal, onSelectItem }) {
    const root = element(container, "div", "code");
    const consent = element(root, "div", "code-consent");
    localExecutionChoice(consent, store, signal, ctx.app.openSettings);
    const notice = element(root, "div", "caption");
    notice.setAttribute("role", "status");
    const list = element(root, "ul", "code-list");
    const bar = element(root, "div", "code-bar");
    const failure = element(root, "div", "error");
    failure.setAttribute("role", "status");
    const refused = element(root, "div", "error");
    refused.setAttribute("role", "status");
    refused.hidden = true;
    const stage = element(root, "div", "code-stage");
    let data = { trusted: false, serving: false, instance: null, notebooks: [], note: null, environment: null };
    let selected = itemId;
    let wanted = itemId; // The notebook the learner asked to run; opening the tab alone starts nothing.
    let shown; // The notebook and revision the frame was loaded for.
    let shownInstance; // The server run that frame came from; its links die with it.
    let stopped; // The one whose server exited while it was shown; it starts again only when asked.
    let url = null;
    let loading = 0;
    let refreshes = 0;
    let opening = null; // The link last handed to the browser.
    const reload = button(bar, "Reload", signal, () => void reloadFile());
    const browser = button(bar, "Open in browser", signal, () => void openBrowser());
    const trusted = () => store.state.loaded ? store.state.settings.trustLocalPython : data.trusted;
    const current = () => data.notebooks.find(item => item.id === selected) ?? data.notebooks[0];
    function render() {
        const notebook = current();
        consent.hidden = trusted();
        notice.textContent = !trusted()
            ? "Trust local Python execution is off, so notebooks do not run. Turn it on in the Marimo Visualizer settings (Settings → Plugins)."
            : data.note ?? "";
        notice.hidden = !notice.textContent;
        list.replaceChildren();
        for (const item of data.notebooks) {
            const row = element(list, "li", "code-row");
            const choose = button(row, item.title, signal, () => select(item.id));
            choose.title = item.path;
            if (item === notebook) choose.setAttribute("aria-current", "true");
            if (item.error) element(row, "span", "error", "failed");
        }
        bar.hidden = !notebook;
        reload.disabled = !trusted() || loading > 0;
        browser.disabled = !trusted() || loading > 0;
        failure.textContent = notebook?.error ? `Reload failed, showing the last working version. ${notebook.error}` : "";
        failure.hidden = !failure.textContent;
        if (!notebook) {
            stage.replaceChildren(element(stage, "p", "caption", "No notebook yet. A Code agent can add one with marimo_show_notebook."));
        }
    }
    async function show() {
        const notebook = current();
        if (!notebook || !trusted()) {
            shown = undefined;
            url = null;
            stage.replaceChildren();
            return render();
        }
        const key = `${notebook.id}:${notebook.revision}`;
        if (data.serving && stopped === key) stopped = undefined;
        if (shown === key && !data.serving && loading === 0) return serverStopped(key);
        if (shown === key && loading === 0 && data.instance !== shownInstance) shown = undefined;
        if (shown === key || stopped === key) return render();
        const last = running.get(sessionId);
        if (wanted !== notebook.id && !(data.serving && last?.id === notebook.id && last.instance === data.instance)) return offerLoad(notebook);
        wanted = notebook.id;
        shown = key;
        loading += 1;
        render();
        try {
            const opened = await call(RPC_OPS.codeOpen, { sessionId, id: notebook.id });
            if (shown !== key || signal.aborted) return;
            url = opened.url;
            shownInstance = opened.instance;
            running.set(sessionId, { id: notebook.id, instance: opened.instance });
            data = { ...data, serving: true, instance: opened.instance, note: opened.note };
            const frame = element(stage, "iframe", "code-frame");
            frame.title = notebook.title;
            frame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms allow-downloads allow-popups");
            frame.referrerPolicy = "no-referrer";
            frame.src = opened.url;
            stage.replaceChildren(frame);
        }
        catch (error) {
            if (shown !== key || signal.aborted) return;
            shown = undefined;
            url = null;
            stage.replaceChildren(element(stage, "p", "error", message(error)));
        }
        finally {
            loading -= 1;
            if (!signal.aborted) render();
        }
    }
    function offerLoad(notebook) {
        shown = undefined;
        url = null;
        const offer = element(stage, "div", "code-stopped");
        element(offer, "p", "caption", "This notebook runs when you load it.");
        button(offer, "Load notebook", signal, () => select(notebook.id));
        stage.replaceChildren(offer);
        render();
    }
    function serverStopped(key) {
        shown = undefined;
        stopped = key;
        url = null;
        const offer = element(stage, "div", "code-stopped");
        element(offer, "p", "caption", "The notebook server stopped.");
        button(offer, "Start again", signal, () => {
            stopped = undefined;
            void show();
        });
        stage.replaceChildren(offer);
        render();
    }
    async function openBrowser() {
        const notebook = current();
        if (!notebook) return;
        refused.hidden = true;
        try {
            const opened = await call(RPC_OPS.codeOpen, { sessionId, id: notebook.id });
            opening = opened.url;
            if (!signal.aborted) openInBrowser(opened.url);
        }
        catch (error) {
            if (!signal.aborted) failure.textContent = message(error);
        }
    }
    function refuse() {
        refused.textContent = "Verstehen could not open the notebook in your browser.";
        refused.hidden = false;
    }
    function call(op, input) {
        return ctx.backend.request({ op, input });
    }
    async function refresh() {
        const turn = ++refreshes;
        let latest;
        try {
            latest = await call(RPC_OPS.codeState, { sessionId });
        }
        catch (error) {
            if (!signal.aborted) failure.textContent = message(error);
            return;
        }
        if (signal.aborted || turn !== refreshes) return;
        data = latest;
        if (selected && !data.notebooks.some(item => item.id === selected)) selected = undefined;
        await show();
    }
    function select(id) {
        selected = wanted = id;
        void show();
    }
    async function reloadFile() {
        const notebook = current();
        if (!notebook) return;
        loading += 1;
        render();
        try {
            await call(RPC_OPS.codeReload, { sessionId, id: notebook.id });
        }
        catch (error) {
            if (!signal.aborted) failure.textContent = message(error);
        }
        finally {
            loading -= 1;
        }
        shown = undefined;
        await refresh();
    }
    const stops = [
        ctx.onNotification(CODE_TOPICS.changed, data => { if (data.sessionId === sessionId) void refresh(); }),
        ctx.onNotification(CODE_TOPICS.servers, () => void refresh()),
        onSelectItem(select),
    ];
    const onRefused = (event) => { if (event.detail === opening) refuse(); };
    window.addEventListener(LINK_REFUSED_EVENT, onRefused);
    stops.push(() => window.removeEventListener(LINK_REFUSED_EVENT, onRefused));
    store.subscribe(signal, () => { if (data.notebooks.length) void show(); else render(); });
    void refresh();
    return () => {
        for (const stop of stops) stop();
        root.remove();
    };
}
