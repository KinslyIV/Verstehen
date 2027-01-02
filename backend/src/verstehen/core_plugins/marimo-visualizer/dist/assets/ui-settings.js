import { normalizePackageList } from "./contract.js";
import { button, element } from "./ui-frame.js";
import { message, runtimeLabel } from "./ui-state.js";
export function renderSettings(container, signal, store, ui) {
    if (signal.aborted)
        return;
    const root = element(container, "div", "settings");
    const loadError = element(root, "div", "error");
    loadError.setAttribute("role", "status");
    const retry = button(root, "Retry", signal, () => void store.resync());
    retry.hidden = true;
    async function save(patch) {
        if (signal.aborted)
            return;
        await store.updateSettings(patch, signal);
    }
    function buildRows(state) {
        const disabled = !state.loaded || state.loading || !!state.error;
        const parseNames = (value) => normalizePackageList(value.split(",").map(v => v.trim()).filter(Boolean));
        return [
            { key: "trustLocalPython", type: "toggle", label: "Trust local Python execution",
                description: "Off by default. Validation and live notebooks can read or change your files, use the network and start processes. Turning this off stops all live notebooks.",
                value: state.settings.trustLocalPython, disabled, onChange: value => save({ trustLocalPython: value }) },
            { key: "allowedExtraPackages", type: "text", label: "Approved extra Python packages",
                description: "Up to eight comma-separated names. Installers run with your permissions. Revoking a staged name discards the entire pending batch, not the active environment.",
                value: state.settings.allowedExtraPackages.join(", "), disabled,
                validate: value => { try {
                    parseNames(value);
                }
                catch (e) {
                    return message(e);
                } },
                onChange: value => save({ allowedExtraPackages: parseNames(value) }) },
            {
                key: "themeMode",
                type: "dropdown",
                label: "Appearance",
                description: "Follow Verstehen’s appearance or lock interactive notebooks to light or dark mode.",
                value: state.settings.themeMode,
                disabled,
                options: [
                    { value: "auto", label: "Auto" },
                    { value: "light", label: "Light" },
                    { value: "dark", label: "Dark" },
                ],
                onChange: value => save({ themeMode: value }),
            },
            {
                key: "preferOverDemo",
                type: "toggle",
                label: "Prefer Marimo over built-in HTML demos",
                description: "Steer teaching and practice agents to use reactive Python visualizers instead of HTML demos.",
                value: state.settings.preferOverDemo,
                disabled,
                onChange: checked => save({ preferOverDemo: checked }),
            },
            {
                key: "includeCode",
                type: "toggle",
                label: "Show Python source drawer",
                description: "Show source on chat cards. If a server is running, its own source setting changes only after restart.",
                value: state.settings.includeCode,
                disabled,
                onChange: checked => save({ includeCode: checked }),
            },
            {
                key: "sessionTtlSeconds",
                type: "dropdown",
                label: "Keep lessons live after leaving a chat",
                description: "Coming back within this time restores a lesson instantly, with its controls where you left them. Applies fully at next server start.",
                value: String(state.settings.sessionTtlSeconds),
                disabled,
                options: [1, 2, 5, 10].map(minutes => ({
                    label: `${minutes} minute${minutes === 1 ? "" : "s"}`,
                    value: String(minutes * 60),
                })),
                onChange: value => save({ sessionTtlSeconds: Number(value) }),
            },
        ];
    }
    const rowsHost = element(root, "div", "settings-rows");
    const settingsRows = ui.mountSettingsRows(rowsHost, { rows: buildRows(store.state) }, { signal });
    const runtime = element(root, "div", "runtime");
    const header = element(runtime, "div", "health");
    const labelWrap = element(header, "div", "info");
    element(labelWrap, "div", "runtime-label", "Python runtime");
    const version = element(labelWrap, "div", "muted");
    const badge = ui.mountBadge(element(header, "div", "slot"), { text: runtimeLabel(store.state.runtime) }, { signal });
    let busy = false;
    const restart = ui.mountButton(element(header, "div", "slot"), {
        label: "Restart",
        size: "sm",
        variant: "outline",
        onClick: () => void runtimeAction("restart"),
    }, { signal });
    const progress = element(runtime, "div", "muted");
    progress.setAttribute("role", "status");
    const actionError = element(runtime, "div", "error");
    actionError.setAttribute("role", "alert");
    const notice = element(runtime, "div", "muted");
    notice.setAttribute("role", "status");
    const discard = button(runtime, "Discard staged packages", signal, () => void runtimeAction("discard"));
    function updateRuntimeActions(state) {
        const blocked = busy || !state.loaded || state.loading || !!state.error;
        const pending = !!state.runtime.pendingPackages?.length;
        restart.update({ disabled: blocked || !state.settings.trustLocalPython,
            label: state.runtime.phase === "error" && !pending ? "Retry" : "Restart" });
        discard.hidden = !pending;
        discard.disabled = blocked || !pending;
    }
    async function runtimeAction(which) {
        const state = store.state;
        if (signal.aborted || busy || !state.loaded || state.loading || state.error)
            return;
        if (which === "discard" ? !state.runtime.pendingPackages?.length : !state.settings.trustLocalPython)
            return;
        busy = true;
        actionError.textContent = "";
        updateRuntimeActions(state);
        try {
            if (which === "discard")
                await store.discardStagedPackages(signal);
            else if (state.runtime.phase === "error" && !state.runtime.pendingPackages?.length)
                await store.ensureReady();
            else
                await store.restart(signal);
        }
        catch (e) {
            if (!signal.aborted)
                actionError.textContent = message(e);
        }
        finally {
            busy = false;
            if (!signal.aborted)
                updateRuntimeActions(store.state);
        }
    }
    const pkgWrap = element(runtime, "div", "runtime-packages");
    let installed = [];
    const disclosure = element(pkgWrap, "details", "disclosure");
    const count = element(disclosure, "summary", "label");
    const list = element(disclosure, "div", "packages");
    pkgWrap.hidden = true;
    const maintenance = element(root, "details", "maintenance");
    element(maintenance, "summary", "label", "Notebook maintenance");
    element(maintenance, "p", "muted", "Download a copy first. Turn off local Python to stop all kernels before maintenance.");
    let selected = "";
    const choose = ui.mountSelect(element(maintenance, "div", "notebook-select"), {
        "aria-label": "Saved notebook to delete",
        placeholder: "Choose a notebook",
        options: [],
        value: selected,
        onValueChange(value) {
            selected = value;
            choose.update({ value });
            reset();
        },
    }, { signal });
    const status = element(maintenance, "p", "muted");
    status.setAttribute("role", "status");
    let armed = "", changing = false, signature = "";
    function reset() {
        armed = "";
        remove.textContent = "Delete…";
        prune.textContent = "Keep last five revisions per notebook…";
        status.textContent = "";
    }
    async function perform(kind) {
        const state = store.state;
        if (signal.aborted || changing || !state.loaded || state.loading || state.error || state.settings.trustLocalPython || state.runtime.phase !== "idle")
            return;
        const item = state.visualizers.find(v => v.id === selected);
        if (kind === "delete" && !item)
            return;
        const key = kind === "prune" ? "prune" : `${item.id}/${item.revision}`;
        if (armed !== key) {
            reset();
            armed = key;
            status.textContent = kind === "prune" ? "Remove older revisions for all notebooks? Those older downloads will no longer work."
                : `Permanently remove “${item.title}” and its revisions? This cannot be undone.`;
            (kind === "prune" ? prune : remove).textContent = "Confirm permanent removal";
            return;
        }
        reset();
        changing = true;
        draw(state);
        try {
            if (kind === "prune") {
                const r = await store.pruneRevisions(signal);
                status.textContent = `Removed ${r.removed}; retained ${r.retained}; errors ${r.errors}.`;
            }
            else {
                const r = await store.deleteVisualizer(item.id, item.revision, signal);
                status.textContent = r.errors ? `Removed from the library; ${r.errors} file(s) could not be unlinked.` : "Notebook removed.";
            }
        }
        catch (e) {
            if (!signal.aborted)
                status.textContent = message(e);
        }
        finally {
            changing = false;
            if (!signal.aborted)
                draw(store.state);
        }
    }
    const remove = button(maintenance, "Delete…", signal, () => void perform("delete"));
    const prune = button(maintenance, "Keep last five revisions per notebook…", signal, () => void perform("prune"));
    maintenance.addEventListener("toggle", () => { if (!maintenance.open)
        reset(); }, { signal });
    function draw(state) {
        const key = JSON.stringify(state.visualizers.map(v => [v.id, v.revision]));
        if (key !== signature) {
            signature = key;
            reset();
            if (!state.visualizers.some(v => v.id === selected))
                selected = state.visualizers[0]?.id ?? "";
            choose.update({
                options: state.visualizers.map(v => ({
                    value: v.id, label: `${v.title} · r${v.revision} · ${v.id.slice(-6)}`,
                })),
                value: selected,
            });
        }
        prune.disabled = changing || !state.loaded || state.loading || !!state.error || state.settings.trustLocalPython || state.runtime.phase !== "idle";
        choose.update({ disabled: prune.disabled || !state.visualizers.length });
        remove.disabled = prune.disabled || !selected;
        if (prune.disabled && armed)
            reset();
    }
    store.subscribe(signal, state => {
        draw(state);
        retry.hidden = !state.error;
        loadError.textContent = state.error;
        settingsRows.update({ rows: buildRows(state) });
        const current = state.runtime;
        badge.update({ text: runtimeLabel(current) });
        updateRuntimeActions(state);
        const envKind = current.packageManager === "pip" ? "Local Python (pip)"
            : current.packageManager === "uv" ? "Local uv"
                : "Local Python";
        version.textContent = current.marimoVersion
            ? `${envKind} environment · marimo ${current.marimoVersion}`
            : "Local Python environment (uses uv if available, otherwise Python + pip)";
        progress.textContent = current.error || current.progressMessage || "";
        notice.textContent = [
            current.restartRequired ? "Restart required to apply saved session retention or source settings." : "",
            current.pendingPackages?.length ? `Staged: ${current.pendingPackages.join(", ")}. Restart to activate, or discard to keep the current environment.` : "",
            current.restartRequired || current.pendingPackages?.length ? "Restart stops live sessions." : "",
        ].filter(Boolean).join(" ");
        progress.classList.toggle("lh-marimo-error", !!current.error);
        const next = current.installedPackages;
        if (installed.length !== next.length || next.some((name, index) => name !== installed[index])) {
            installed = [...next];
            pkgWrap.hidden = installed.length === 0;
            count.textContent = `${installed.length} installed package${installed.length === 1 ? "" : "s"}`;
            list.replaceChildren();
            for (const name of installed) element(list, "span", "chip", name);
        }
    });
    signal.addEventListener("abort", () => root.remove(), { once: true });
}
