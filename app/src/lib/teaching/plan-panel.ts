import { getContext, setContext, type Snippet } from 'svelte';
import type { SessionFilesController } from '#lib/files/store.svelte.js';
import type { SessionNotesController } from '#lib/files/notes.svelte.js';
import type { SessionController } from '#lib/session/controller.svelte.js';
import type { TeachingStep } from './plan-navigation.js';

export interface PlanPanel {
	/** Shows this session's plan; `jump` scrolls its transcript to a teaching step. */
	watch: (controller: SessionController, jump: (step: TeachingStep) => void) => () => void;
	/** Shows a folder's attached files and notes in the right panel (desktop only). */
	watchFolder?: (files: SessionFilesController, notes: SessionNotesController) => () => void;
	/** Sets the top-bar heading for the active Folder View. */
	setFolderName?: (name: string | undefined) => void;
	open: (tab?: 'plan' | 'side-chat' | 'files') => void;
	/** Shows a path in the Files tab, at a page when given (desktop only). */
	openFile?: (path: string, page?: number) => void;
	/** Picks files or a folder to attach to the session and shows them in the Files tab (desktop only). */
	attachFiles?: () => void;
	attachFolder?: () => void;
	/** The Code page's folder badge, tabs, and buttons, shown in the app's top bar. */
	setCodeControls?: (controls: Snippet | null) => void;
	/** Enables the Files panel once a Code session is confirmed local to this device. */
	setCodeFilesAvailable?: (available: boolean) => void;
}

const planPanelKey = Symbol('plan panel');
export const getPlanPanel = () => getContext<PlanPanel | undefined>(planPanelKey);
export const setPlanPanel = (panel: PlanPanel) => setContext(planPanelKey, panel);
