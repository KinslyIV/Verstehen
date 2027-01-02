export const SETTINGS_VERSION = 1;
export const TOOL_NAMES = {
    visualize: "marimo_visualize",
    update: "marimo_update_visualizer",
    read: "marimo_read_visualizer",
    widgetHelp: "marimo_widget_help",
    installPackage: "marimo_install_package",
};
export const RPC_OPS = {
    getState: "get-state",
    getSource: "get-source",
    deleteVisualizer: "delete-visualizer",
    pruneRevisions: "prune-revisions",
    ensureReady: "ensure-ready",
    restart: "restart",
    updateSettings: "update-settings",
    installPackages: "install-packages",
    discardStagedPackages: "discard-staged-packages",
    endSession: "end-session",
    codeState: "code-state",
    codeOpen: "code-open",
    codeReload: "code-reload",
};
export const TOPICS = {
    runtimeStatus: "runtime-status",
    settingsChanged: "settings-changed",
    visualizerCreated: "visualizer-created",
    visualizerUpdated: "visualizer-updated",
    visualizerDeleted: "visualizer-deleted",
};
/** The Marimo tab of Code sessions and the notices that feed it. */
export const CODE_PANEL = "code-notebooks";
/** The Marimo tab of Teaching sessions, shown once the lesson has a notebook. */
export const LESSON_PANEL = "lesson-notebooks";
/** The window event the desktop shell raises when it declines to open a link. */
export const LINK_REFUSED_EVENT = "verstehen:link-refused";
export const CODE_TOPICS = {
    created: "code-notebook-new",
    changed: "code-notebooks-changed",
    servers: "servers-changed",
};
export const DEFAULT_SETTINGS = {
    version: 1,
    revision: 0,
    trustLocalPython: false,
    allowedExtraPackages: [],
    preferOverDemo: true,
    includeCode: true,
    themeMode: "auto",
    sessionTtlSeconds: 300,
};
/** Pruning keeps this many of a lesson's newest revisions, so chat cards can rely on them. */
export const KEPT_REVISIONS = 5;
export const MAX_PACKAGES_PER_CALL = 8;
const VISUALIZER_ID_RE = /^[a-z0-9][a-z0-9-]{2,63}$/;
const PACKAGE_NAME_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
const ROUTE_SLUG_RE = /^[a-z0-9][a-z0-9-]{2,80}$/;
export function isValidVisualizerId(id) {
    return typeof id === "string" && VISUALIZER_ID_RE.test(id);
}
export function isValidRouteSlug(slug) {
    return typeof slug === "string" && ROUTE_SLUG_RE.test(slug);
}
export function isValidPackageName(name) {
    if (typeof name !== "string")
        return false;
    const trimmed = name.trim();
    if (!PACKAGE_NAME_RE.test(trimmed))
        return false;
    if (trimmed.startsWith("-") || trimmed.includes(".."))
        return false;
    return true;
}
export function normalizePackageList(input) {
    if (!Array.isArray(input))
        return [];
    const seen = new Set();
    const out = [];
    for (const item of input) {
        if (!isValidPackageName(item)) {
            throw new Error(`Invalid Python package name: ${String(item)}`);
        }
        const clean = item.trim().toLowerCase();
        if (!seen.has(clean)) {
            seen.add(clean);
            out.push(clean);
        }
        if (out.length > MAX_PACKAGES_PER_CALL) {
            throw new Error(`Too many packages requested at once (max ${MAX_PACKAGES_PER_CALL}).`);
        }
    }
    return out;
}
export function buildNotebookUrl(baseUrl, routeSlug, embed = true, theme, inline = false) {
    const cleanBase = baseUrl.replace(/\/+$/, "");
    const params = new URLSearchParams();
    if (embed) {
        params.set("embed", "true");
        params.set("show-chrome", "false");
    }
    if (inline) {
        params.set("inline", "1");
    }
    if (theme === "light" || theme === "dark") {
        params.set("theme", theme);
    }
    const qs = params.toString();
    return `${cleanBase}/nb/${encodeURIComponent(routeSlug)}/${qs ? `?${qs}` : ""}`;
}
export function isMarimoToolDetails(value) {
    if (!value || typeof value !== "object" || Array.isArray(value))
        return false;
    const v = value;
    return (isValidVisualizerId(v.visualizerId) &&
        typeof v.revision === "number" &&
        typeof v.title === "string" &&
        isValidRouteSlug(v.routeSlug));
}
