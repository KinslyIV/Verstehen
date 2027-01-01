import { panelTab } from './panels.js';
import { plugins } from './plugins.svelte.js';
import type { PanelSession } from './types.js';

export interface PluginPanelTab {
	value: string;
	label: string;
	svg: string;
	pluginId: string;
	panelId: string;
}

/** The tabs enabled plugins add for sessions of this kind, in plugin id order; none once a plugin is disabled.
 * An `onDemand` tab shows only in a session its plugin made it available for.
 */
export function pluginPanelTabs(
	kind: PanelSession | undefined,
	sessionId?: string
): PluginPanelTab[] {
	if (!kind) return [];
	return [...plugins.runtimes.values()]
		.sort((a, b) => a.info.id.localeCompare(b.info.id))
		.flatMap((runtime) =>
			runtime.panels
				.filter(
					(panel) =>
						panel.sessions.includes(kind) &&
						(!panel.onDemand || runtime.availablePanels.has(`${panel.id} ${sessionId}`))
				)
				.map((panel) => ({
					value: panelTab(runtime.info.id, panel.id),
					label: panel.name,
					svg: panel.icon,
					pluginId: runtime.info.id,
					panelId: panel.id
				}))
		);
}
