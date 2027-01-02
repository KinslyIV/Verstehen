import { ABORTED } from '#lib/abort.js';
import { getSession, type SessionDetail } from '#lib/api/client.js';

export const PRELOAD_TIMEOUT_MS = 2_000;
export const PRELOAD_FRESH_MS = 1_000;

export type PreloadedSession = { record: SessionDetail; loadedAt: number };

/** Preloads a session for route navigation, aborting if the backend takes too long. */
export async function preloadSession(
	id: string,
	timeoutMs = PRELOAD_TIMEOUT_MS
): Promise<PreloadedSession | undefined> {
	const controller = new AbortController();
	const timer = setTimeout(() => controller.abort(ABORTED), timeoutMs);
	try {
		return { record: await getSession(id, controller.signal), loadedAt: Date.now() };
	} catch {
		return undefined;
	} finally {
		clearTimeout(timer);
	}
}
