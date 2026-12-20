import { Dumbbell, GraduationCap, MessageSquare, Terminal } from '@lucide/svelte';
import { clientMode } from '#lib/api/connection.js';

export type NewSessionMode = 'teach' | 'practice' | 'chat' | 'code';

/** Each session kind's label and icon, shared by the sidebar's menus, filter, and rows. */
export const sessionKindChoices = [
	{ mode: 'teach', label: 'Teaching', icon: GraduationCap },
	{ mode: 'practice', label: 'Practice', icon: Dumbbell },
	{ mode: 'chat', label: 'Chat', icon: MessageSquare },
	{ mode: 'code', label: 'Code', icon: Terminal }
] as const satisfies readonly { mode: NewSessionMode; label: string; icon: unknown }[];

export type SessionKindChoice = (typeof sessionKindChoices)[number];

/** The kinds this client can create; Code sessions run only on the desktop. */
export const creatableKinds = (remote = clientMode() === 'remote') =>
	sessionKindChoices.filter((choice) => !remote || choice.mode !== 'code');

export const kindChoice = (mode: NewSessionMode) =>
	sessionKindChoices.find((choice) => choice.mode === mode)!;

/** The query string that opens the new-session page for a kind, optionally into a folder. */
export function newSessionQuery(mode: NewSessionMode, folderId?: string): string {
	const parts = [
		...(mode !== 'teach' ? [`mode=${mode}`] : []),
		...(folderId ? [`folder=${encodeURIComponent(folderId)}`] : [])
	];
	return parts.length ? `?${parts.join('&')}` : '';
}
