import { callPlugin } from '#lib/api/client.js';
import { lessonDemoPlacement } from '#lib/layout/lesson-demo-placement.svelte.js';
import { beforeRemoval } from '#lib/layout/before-removal.js';
import { layout } from '#lib/layout/tiers.svelte.js';
import { sidePanelHost } from '#lib/layout/side-panel-host.svelte.js';
import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';
import { drawingPad } from './drawing-pad-link.svelte.js';
import { panelTab } from './panels.js';
import { savedToolCalls } from './saved-tool-calls.js';
import type { PluginRuntime } from './runtime.svelte.js';
import { createPluginUi } from './ui/widgets.svelte.js';
import type {
	AttachDestination,
	AttachImagesResult,
	Cleanup,
	PluginAppControls,
	PluginFrontendContext,
	SettingsRegistration
} from './types.js';

export interface Navigation {
	openSession(id: string): void;
	openHome(): void;
	openView(pluginId: string, viewId: string): void;
	openSettings(pluginId: string): void;
}

/** A plugin's `backend` object: any property is a function that calls the backend function of that name. */
function backendProxy(runtime: PluginRuntime): PluginFrontendContext['backend'] {
	return new Proxy(
		{},
		{
			get: (_, name) =>
				typeof name === 'string' && name !== 'then'
					? async (input?: unknown) => {
							runtime.requireLive();
							try {
								const result = await callPlugin(
									runtime.info.id,
									name,
									input,
									runtime.controller.signal
								);
								runtime.requireLive();
								return result;
							} catch (error) {
								runtime.requireLive();
								throw error;
							}
						}
					: undefined
		}
	) as PluginFrontendContext['backend'];
}

export function createContext(
	runtime: PluginRuntime,
	navigation: Navigation,
	attachSessionImages: (files: File[], target: AttachDestination) => Promise<AttachImagesResult>
): PluginFrontendContext {
	const id = runtime.info.id;
	const canMove = (panelId: string, sessionId: string) =>
		layout.tier !== 'phone' &&
		sidePanelHost.sessionId === sessionId &&
		Boolean(
			runtime.panels
				.find((panel) => panel.id === panelId)
				?.sessions.includes(sidePanelHost.sessionKind as never)
		);
	const app: PluginAppControls = {
		pathname: () => window.location.pathname,
		openSession: (sessionId) => {
			runtime.requireLive();
			navigation.openSession(sessionId);
		},
		openHome: () => {
			runtime.requireLive();
			navigation.openHome();
		},
		openView: (viewId) => {
			runtime.requireLive();
			navigation.openView(id, viewId);
		},
		openSettings: () => {
			runtime.requireLive();
			navigation.openSettings(id);
		},
		attachSessionImages: async (files, { target = 'lesson' } = {}) => {
			runtime.requireLive();
			return attachSessionImages(files, target);
		},
		registerDrawingPadSender: (sender) => {
			runtime.requireLive();
			const unregister = drawingPad.register(sender);
			runtime.addCleanup(unregister);
			return unregister;
		},
		lessonItems: {
			placement: (panelId, sessionId) =>
				canMove(panelId, sessionId) ? lessonDemoPlacement.effective : 'conversation',
			canMove,
			onChange: (listener) =>
				runtime.watch(
					() =>
						[
							lessonDemoPlacement.effective,
							layout.tier,
							sidePanelHost.sessionId,
							sidePanelHost.sessionKind
						].join(),
					listener
				),
			watchSaved: (toolNames, listener) => {
				runtime.requireLive();
				const read = () => ({
					sessionId: sidePanelHost.sessionId,
					calls: savedToolCalls(sidePanelHost.entries, toolNames)
				});
				const key = ({ sessionId, calls }: ReturnType<typeof read>) =>
					JSON.stringify([sessionId, calls.map((call) => [call.toolCallId, call.result.details])]);
				let last = '';
				const report = (value: ReturnType<typeof read>) => {
					if (key(value) === last) return;
					last = key(value);
					listener(value.sessionId, value.calls);
				};
				report(read());
				return runtime.watch(read, report);
			}
		},
		panelHosted: (panelId) => sidePanelHost.hosts(panelTab(id, panelId)),
		onPanelHostChange: (panelId, listener) =>
			runtime.watch(() => sidePanelHost.hosts(panelTab(id, panelId)), listener),
		onBeforeRemoval: (element, listener) => {
			runtime.requireLive();
			const stop = beforeRemoval.listen(element, listener);
			runtime.addCleanup(stop);
			return stop;
		},
		showConversation: () => {
			runtime.requireLive();
			sidePanelHost.showLesson();
		},
		openPanel: (panelId, sessionId, itemId = '') => {
			runtime.requireLive();
			sidePanelNotices.open({ sessionId, tab: panelTab(id, panelId), itemId, label: '' });
		}
	};
	return {
		id,
		signal: runtime.controller.signal,
		backend: backendProxy(runtime),
		app,
		ui: createPluginUi(runtime.controller.signal),
		registerToolRenderer: (renderer) => runtime.registerToolRenderer(renderer),
		registerView: (view) => runtime.registerView(view),
		registerPanel: (panel) => runtime.registerPanel(panel),
		announceItem: (item) => runtime.announceItem(item),
		setPanelAvailable: (panelId, sessionId, available) =>
			runtime.setPanelAvailable(panelId, sessionId, available),
		registerAction: (action) => runtime.registerAction(action),
		placeAction: (placement) => runtime.placeAction(placement),
		registerSettings: ((settings: SettingsRegistration) =>
			runtime.registerSettings(settings)) as PluginFrontendContext['registerSettings'],
		refreshActions: () => runtime.revision++,
		onNotification: (topic, listener) => runtime.listen(runtime.notifications, topic, listener),
		onResync: (listener) => {
			runtime.requireLive();
			runtime.resyncs.add(listener);
			return () => runtime.resyncs.delete(listener);
		},
		onAppEvent: (event, listener) => runtime.listen(runtime.appEvents, event, listener),
		cleanup: (fn: Cleanup) => runtime.addCleanup(fn)
	};
}
