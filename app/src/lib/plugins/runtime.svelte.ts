import { ABORTED } from '#lib/abort.js';
import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import type { PluginInfo } from '#lib/api/client.js';
import { watchValue } from '#lib/layout/side-panel-host.svelte.js';
import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';
import { panelTab, panelTabPrefix } from './panels.js';
import { checkRows } from './ui/widgets.svelte.js';
import type {
	ActionRegistration,
	AppEventName,
	Cleanup,
	PanelItem,
	PanelRegistration,
	PanelSession,
	PlacementRegistration,
	SettingsMountRegistration,
	SettingsRegistration,
	SettingsRowsProps,
	ToolRenderer,
	ViewRegistration,
	WidgetHandle
} from './types.js';

const PANEL_SESSIONS: PanelSession[] = ['teaching', 'practice', 'chat', 'code'];
const REGISTRATION_ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/;

function checkId(kind: string, id: unknown): asserts id is string {
	if (typeof id !== 'string' || !REGISTRATION_ID.test(id)) throw new Error(`Invalid ${kind} id`);
}

/** What one enabled plugin has registered in this window, and how to take it all back. */
export class PluginRuntime {
	readonly toolRenderers = new SvelteMap<string, ToolRenderer>();
	views = $state.raw<ViewRegistration[]>([]);
	panels = $state.raw<PanelRegistration[]>([]);
	actions = $state.raw<ActionRegistration[]>([]);
	placements = $state.raw<PlacementRegistration[]>([]);
	settings = $state.raw<SettingsRegistration>();
	failure = $state<string | null>(null);
	/** Bumped by `refreshActions` so placed actions read their `disabled` again. */
	revision = $state(0);
	readonly controller = new AbortController();
	readonly cleanups: Cleanup[] = [];
	readonly lateCleanups = new SvelteSet<Promise<void>>();
	readonly notifications = new SvelteMap<string, Set<(data: unknown) => void | Promise<void>>>();
	readonly resyncs = new SvelteSet<() => void | Promise<void>>();
	readonly appEvents = new SvelteMap<
		AppEventName,
		Set<(sessionId: string) => void | Promise<void>>
	>();

	constructor(public info: PluginInfo) {}

	/** Throws once the plugin was disabled or restarted, so a late registration cannot outlive its activation. */
	requireLive(): void {
		if (this.controller.signal.aborted) throw new Error('Plugin activation is no longer active');
	}

	registerToolRenderer(renderer: ToolRenderer): () => void {
		this.requireLive();
		const name = renderer?.toolName;
		checkId('tool', name);
		if (typeof renderer.mount !== 'function') throw new Error('Invalid tool renderer');
		if (this.toolRenderers.has(name)) throw new Error('Duplicate tool renderer: ' + name);
		const registration = { toolName: name, mount: renderer.mount.bind(renderer) };
		this.toolRenderers.set(name, registration);
		return () => {
			if (this.toolRenderers.get(name) === registration) this.toolRenderers.delete(name);
		};
	}

	registerView(view: ViewRegistration): () => void {
		this.requireLive();
		checkId('view', view?.id);
		if (!view.name?.trim() || typeof view.mount !== 'function') throw new Error('Invalid view');
		if (this.views.some((item) => item.id === view.id))
			throw new Error(`Duplicate view: ${view.id}`);
		this.views = [...this.views, view];
		return () => (this.views = this.views.filter((item) => item !== view));
	}

	registerPanel(panel: PanelRegistration): () => void {
		this.requireLive();
		checkId('panel', panel?.id);
		if (!panel.name?.trim() || typeof panel.icon !== 'string' || typeof panel.mount !== 'function')
			throw new Error('Invalid panel');
		if (
			!Array.isArray(panel.sessions) ||
			!panel.sessions.length ||
			panel.sessions.some((kind) => !PANEL_SESSIONS.includes(kind))
		)
			throw new Error('A panel needs sessions: teaching, practice, chat and/or code');
		if (this.panels.some((item) => item.id === panel.id))
			throw new Error(`Duplicate panel: ${panel.id}`);
		const frozen = { ...panel, sessions: [...panel.sessions] };
		this.panels = [...this.panels, frozen];
		return () => {
			this.panels = this.panels.filter((item) => item !== frozen);
			const tab = panelTab(this.info.id, frozen.id);
			sidePanelNotices.forgetTabs((candidate) => candidate === tab);
		};
	}

	/** The `onDemand` tabs this plugin shows, as `panelId` and `sessionId` joined by a space. */
	readonly availablePanels = new SvelteSet<string>();

	setPanelAvailable(panelId: string, sessionId: string, available: boolean): void {
		this.requireLive();
		const panel = this.panels.find((candidate) => candidate.id === panelId);
		if (!panel?.onDemand) throw new Error(`Not an onDemand panel: ${panelId}`);
		const key = `${panelId} ${sessionId}`;
		if (available) this.availablePanels.add(key);
		else this.availablePanels.delete(key);
	}

	/** Watches app state for the plugin until it stops. */
	watch<T>(read: () => T, listener: (value: T) => void): () => void {
		this.requireLive();
		const stop = watchValue(read, listener);
		this.addCleanup(stop);
		return stop;
	}

	/** Item `item.itemId` arrived in a panel this plugin registered: the learner is told, as for a demo. */
	announceItem(item: PanelItem): void {
		this.requireLive();
		const panel = this.panels.find((candidate) => candidate.id === item?.panelId);
		if (!panel) throw new Error(`Register the panel before announcing its items: ${item?.panelId}`);
		for (const key of ['sessionId', 'itemId', 'label'] as const)
			if (typeof item[key] !== 'string' || !item[key].trim()) throw new Error(`Invalid ${key}`);
		sidePanelNotices.arrived({
			sessionId: item.sessionId,
			tab: panelTab(this.info.id, panel.id),
			itemId: item.itemId,
			label: item.label,
			dot: `New in ${panel.name}`,
			opens: item.opens !== false
		});
	}

	registerAction(action: ActionRegistration): () => void {
		this.requireLive();
		checkId('action', action?.id);
		if (!action.name?.trim() || typeof action.run !== 'function') throw new Error('Invalid action');
		if (this.actions.some((item) => item.id === action.id))
			throw new Error(`Duplicate action: ${action.id}`);
		this.actions = [...this.actions, action];
		return () => (this.actions = this.actions.filter((item) => item !== action));
	}

	placeAction(placement: PlacementRegistration): () => void {
		this.requireLive();
		checkId('placement', placement?.id);
		if (!this.actions.some((item) => item.id === placement.actionId))
			throw new Error(`Register the action before placing it: ${placement.actionId}`);
		if (!['sidebar', 'graph', 'top-bar'].includes(placement.location))
			throw new Error(`Unknown placement location: ${placement.location}`);
		if (this.placements.some((item) => item.id === placement.id))
			throw new Error(`Duplicate placement: ${placement.id}`);
		if (placement.location === 'top-bar' && !placement.sessions?.length && !placement.views?.length)
			throw new Error('A top-bar placement needs sessions and/or views');
		const frozen = { ...placement };
		this.placements = [...this.placements, frozen];
		return () => (this.placements = this.placements.filter((item) => item !== frozen));
	}

	registerSettings(settings: SettingsRowsProps): WidgetHandle<SettingsRowsProps>;
	registerSettings(settings: SettingsMountRegistration): () => void;
	registerSettings(settings: SettingsRegistration): WidgetHandle<SettingsRowsProps> | (() => void);
	registerSettings(settings: SettingsRegistration): WidgetHandle<SettingsRowsProps> | (() => void) {
		this.requireLive();
		if (!settings || typeof settings !== 'object') throw new Error('Invalid settings registration');
		if (this.settings) throw new Error('Plugin settings are already registered');
		if ('rows' in settings) {
			checkRows(settings);
			let owned: SettingsRowsProps = { rows: [...settings.rows] };
			let active = true;
			const dispose = () => {
				if (!active) return;
				active = false;
				if (this.settings === owned) this.settings = undefined;
			};
			this.settings = owned;
			return {
				update: (next) => {
					if (!active || this.controller.signal.aborted || this.settings !== owned) return;
					const merged: SettingsRowsProps = { ...owned, ...next };
					checkRows(merged);
					owned = { rows: [...merged.rows] };
					this.settings = owned;
				},
				dispose
			};
		}
		if (typeof settings.mount !== 'function') throw new Error('Invalid settings registration');
		this.settings = settings;
		return () => {
			if (this.settings === settings) this.settings = undefined;
		};
	}

	listen<Key, Listener>(map: Map<Key, Set<Listener>>, key: Key, listener: Listener): () => void {
		this.requireLive();
		if (typeof listener !== 'function') throw new TypeError('A listener must be a function');
		const listeners = map.get(key) ?? new SvelteSet<Listener>();
		listeners.add(listener);
		map.set(key, listeners);
		return () => listeners.delete(listener);
	}

	addCleanup(fn: Cleanup): void {
		if (typeof fn !== 'function') throw new TypeError('A cleanup must be a function');
		if (!this.controller.signal.aborted) {
			this.cleanups.push(fn);
			return;
		}
		try {
			const pending = Promise.resolve(fn()).catch((error) =>
				console.error(`Plugin ${this.info.id} cleanup failed`, error)
			);
			this.lateCleanups.add(pending);
			void pending.finally(() => this.lateCleanups.delete(pending));
		} catch (error) {
			console.error(`Plugin ${this.info.id} cleanup failed`, error);
		}
	}

	/** Aborts the plugin's signal and drops everything it registered, at once. */
	retire(): void {
		this.controller.abort(ABORTED);
		this.toolRenderers.clear();
		this.views = [];
		this.panels = [];
		this.availablePanels.clear();
		const prefix = panelTabPrefix(this.info.id);
		sidePanelNotices.forgetTabs((tab) => tab.startsWith(prefix));
		this.actions = [];
		this.placements = [];
		this.settings = undefined;
		this.notifications.clear();
		this.resyncs.clear();
		this.appEvents.clear();
	}

	/** Retires the plugin and runs its cleanups, newest first; one failing cleanup does not stop the rest. */
	async dispose(): Promise<void> {
		this.retire();
		while (this.cleanups.length) {
			try {
				await this.cleanups.pop()!();
			} catch (error) {
				console.error(`Plugin ${this.info.id} cleanup failed`, error);
			}
		}
		while (this.lateCleanups.size) await Promise.all([...this.lateCleanups]);
	}
}
