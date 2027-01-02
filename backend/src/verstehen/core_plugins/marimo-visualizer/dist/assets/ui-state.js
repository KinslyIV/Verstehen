import { DEFAULT_SETTINGS, RPC_OPS, TOPICS } from "./contract.js";
export function initialState() {
    return {
        settings: DEFAULT_SETTINGS, visualizers: [], loaded: false, loading: true, error: null,
        runtime: { phase: "idle", port: null, baseUrl: null, venvReady: false, marimoVersion: null,
            installedPackages: [], progressMessage: null, error: null },
    };
}
export function reduceNotification(state, { topic, data }) {
    switch (topic) {
        case TOPICS.runtimeStatus: return { ...state, runtime: data };
        case TOPICS.settingsChanged: {
            const settings = data;
            return settings.revision > state.settings.revision ? { ...state, settings } : state;
        }
        case TOPICS.visualizerCreated:
        case TOPICS.visualizerUpdated: {
            const record = data;
            const previous = state.visualizers.find(item => item.id === record.id);
            if (previous && previous.revision >= record.revision)
                return state;
            return { ...state, visualizers: [record, ...state.visualizers.filter(item => item !== previous)] };
        }
        case TOPICS.visualizerDeleted: {
            const { id } = data;
            return { ...state, visualizers: state.visualizers.filter(item => item.id !== id) };
        }
        default: return state;
    }
}
export function hydrate(state, snapshot, pending) {
    return pending.reduce(reduceNotification, { ...state, ...snapshot, loaded: true, loading: false, error: null });
}
export function message(error) {
    return error instanceof Error ? error.message : String(error);
}
export function runtimeLabel(runtime) {
    return runtime.phase === "ready" ? `Ready on 127.0.0.2:${runtime.port}` :
        runtime.phase.charAt(0).toUpperCase() + runtime.phase.slice(1);
}
export class PluginStore {
    ctx;
    current = initialState();
    listeners = new Set();
    pending;
    starting;
    constructor(ctx) {
        this.ctx = ctx;
        if (ctx.signal.aborted)
            return;
        const listeners = Object.values(TOPICS).map(topic => ctx.onNotification(topic, data => this.receive({topic,data})));
        const stop = ctx.onResync(() => void this.resync());
        ctx.signal.addEventListener("abort", () => {
            for (const off of listeners) off();
            stop();
            this.listeners.clear();
            this.pending = undefined;
        }, { once: true });
        void this.resync();
    }
    get state() { return this.current; }
    subscribe(signal, listener) {
        if (signal.aborted || this.ctx.signal.aborted)
            return;
        this.listeners.add(listener);
        signal.addEventListener("abort", () => this.listeners.delete(listener), { once: true });
        listener(this.current);
    }
    publish(state) {
        if (this.ctx.signal.aborted || state === this.current)
            return;
        this.current = state;
        for (const listener of this.listeners) {
            if (state !== this.current)
                break;
            listener(state);
        }
    }
    receive(event) {
        if (this.ctx.signal.aborted)
            return;
        this.pending?.push(event);
        this.publish(reduceNotification(this.current, event));
    }
    async resync() {
        if (this.ctx.signal.aborted)
            return;
        // Live hints can overtake the snapshot response. Replay only this request's hints.
        const pending = [];
        this.pending = pending;
        this.publish({ ...this.current, loading: true, error: null });
        try {
            const snapshot = await this.ctx.backend.request({op: RPC_OPS.getState});
            if (this.pending === pending)
                this.publish(hydrate(this.current, snapshot, pending));
        }
        catch (error) {
            if (this.pending === pending)
                this.publish({ ...this.current, loading: false, error: message(error) });
        }
        finally {
            if (this.pending === pending)
                this.pending = undefined;
        }
    }
    async request(op, input, signal) {
        this.ctx.signal.throwIfAborted();
        signal?.throwIfAborted();
        const value = await this.ctx.backend.request({op, input});
        this.ctx.signal.throwIfAborted();
        signal?.throwIfAborted();
        return value;
    }
    ensureReady() {
        if (!this.starting) {
            const before = this.current.runtime;
            this.starting = this.request(RPC_OPS.ensureReady).then(runtime => {
                if (this.current.runtime === before)
                    this.receive({ topic: TOPICS.runtimeStatus, data: runtime });
                return runtime;
            }).finally(() => { this.starting = undefined; });
        }
        return this.starting;
    }
    getSource(id, signal, expectedRevision) {
        return this.request(RPC_OPS.getSource, { id, expectedRevision }, signal);
    }
    deleteVisualizer(id, expectedRevision, signal) {
        return this.request(RPC_OPS.deleteVisualizer, { id, expectedRevision }, signal);
    }
    pruneRevisions(signal) {
        return this.request(RPC_OPS.pruneRevisions, undefined, signal);
    }
    async updateSettings(patch, signal) {
        const data = await this.request(RPC_OPS.updateSettings, { patch }, signal);
        this.receive({ topic: TOPICS.settingsChanged, data });
    }
    installPackages(packages, signal) {
        return this.request(RPC_OPS.installPackages, { packages }, signal);
    }
    discardStagedPackages(signal) { return this.request(RPC_OPS.discardStagedPackages, undefined, signal); }
    /** The notebook was let go for good: its kernel ends now, not after the reconnect wait. */
    endSession(session) { return this.request(RPC_OPS.endSession, { session }).catch(() => { }); }
    restart(signal) { return this.request(RPC_OPS.restart, undefined, signal); }
}
