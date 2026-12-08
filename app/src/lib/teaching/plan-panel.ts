import { getContext, setContext, type Snippet } from 'svelte';
import type { SessionController } from '#lib/session/controller.svelte.js';

export interface PlanPanel {
	watch: (controller: SessionController) => () => void;
	open: (tab?: 'plan' | 'side-chat' | 'files') => void;
	/** Shows a path in the Files tab, at a page when given (desktop only). */
	openFile?: (path: string, page?: number) => void;
	/** Picks files or a folder to attach to the session and shows them in the Files tab (desktop only). */
	attachFiles?: () => void;
	attachFolder?: () => void;
	/** The Code page's folder badge, tabs, and buttons, shown in the app's top bar. */
	setCodeControls?: (controls: Snippet | null) => void;
	/** Marks whether a Code session's files and terminals live on another device. */
	setCodeHostedElsewhere?: (hostedElsewhere: boolean) => void;
}

const planPanelKey = Symbol('plan panel');
export const getPlanPanel = () => getContext<PlanPanel | undefined>(planPanelKey);
export const setPlanPanel = (panel: PlanPanel) => setContext(planPanelKey, panel);
