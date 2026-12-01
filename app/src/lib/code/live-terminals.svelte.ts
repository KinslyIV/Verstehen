import { SvelteMap } from 'svelte/reactivity';
import type { CodeLayoutState } from './layout.js';

export interface LiveCodeSession {
	folder: string;
	layout: CodeLayoutState;
}

const liveSessions = new SvelteMap<string, LiveCodeSession>();

export function getLiveCodeSession(sessionId: string): LiveCodeSession | undefined {
	return liveSessions.get(sessionId);
}

export function setLiveCodeSession(sessionId: string, entry: LiveCodeSession): void {
	liveSessions.set(sessionId, entry);
}

export function forgetCodeSession(sessionId: string): void {
	liveSessions.delete(sessionId);
}
