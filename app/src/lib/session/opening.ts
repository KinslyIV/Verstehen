import { ApiError, type Entry, type UserImage } from '#lib/api/client.js';
import { models as modelCatalog } from '#lib/models/catalog.svelte.js';
import { slotsComplete } from '#lib/models/picks.js';

export const OPENING_FAILURE =
	'Couldn’t open the session. Your message is still here. Try sending again.';
const key = (id: string) => `verstehen.opening.${id}`;
export function stashOpening(
	id: string,
	text: string,
	attempted = false,
	notice?: string | null,
	images: UserImage[] = []
): void {
	const value = JSON.stringify({
		text,
		attempted,
		...(notice ? { notice } : {}),
		...(images.length ? { images } : {})
	});
	sessionStorage.setItem(key(id), value);
	if (sessionStorage.getItem(key(id)) !== value) throw new Error(OPENING_FAILURE);
}
export function readOpening(
	id: string
): { text: string; attempted: boolean; notice?: string; images?: UserImage[] } | undefined {
	try {
		const value = JSON.parse(sessionStorage.getItem(key(id)) ?? 'null');
		if (typeof value?.text === 'string' && typeof value?.attempted === 'boolean') {
			return {
				text: value.text,
				attempted: value.attempted,
				...(Array.isArray(value.images) && value.images.length ? { images: value.images } : {}),
				...(typeof value.notice === 'string' && value.notice ? { notice: value.notice } : {})
			};
		}
	} catch {
		return;
	}
}

export function clearOpeningNotice(id: string): void {
	const current = readOpening(id);
	if (!current?.notice) return;
	try {
		stashOpening(id, current.text, current.attempted, null, current.images);
	} catch {
		return;
	}
}

/** Retires a stashed opening's text and images once recovered, keeping any unread notice. */
export function clearOpeningDraft(id: string): void {
	const current = readOpening(id);
	if (!current) return;
	try {
		if (current.notice) stashOpening(id, '', true, current.notice, []);
		else sessionStorage.removeItem(key(id));
	} catch {
		return;
	}
}

/** A session still awaits its opening message when it holds nothing but a graph-context marker. */
export function awaitsOpening(entries: Entry[]): boolean {
	return entries.every((entry) => entry.kind === 'marker' && entry.marker_type === 'graph-context');
}

/** Whether every model slot is set before a session starts; throws when the catalog cannot load. */
export async function modelsReady(): Promise<boolean> {
	const catalog = await modelCatalog.load();
	if (!catalog) throw new Error(modelCatalog.error ?? 'Models could not be loaded.');
	return slotsComplete(catalog.slots);
}

export const needsModelSetup = (cause: unknown): boolean =>
	cause instanceof ApiError && cause.code === 'models_not_configured';

/** What a failed session start shows: the server's reason, or the generic opening failure. */
export const launchFailure = (cause: unknown): string =>
	cause instanceof ApiError ? (cause.reason ?? cause.message) : OPENING_FAILURE;
