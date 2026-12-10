const QUIET_MS = 5_000;
const LAST_RESORT = { type: 'major', execution: 'sync', flavor: 'last-resort' } as const;
const cacheCleanups = new Set<(evictCaches: boolean) => void>();
let timer: ReturnType<typeof setTimeout> | undefined;
let evictionPending = false;

type ExposedGc = (options: typeof LAST_RESORT) => void;

/** Registers a module cache cleanup; settled caches clear only when `evictCaches` is true. */
export function registerCacheCleanup(cleanup: (evictCaches: boolean) => void): () => void {
	cacheCleanups.add(cleanup);
	return () => {
		cacheCleanups.delete(cleanup);
	};
}

/** Releases cache references after five quiet seconds, then returns freed desktop memory to the system. */
export function scheduleCleanup({ evictCaches = false }: { evictCaches?: boolean } = {}): void {
	evictionPending ||= evictCaches;
	clearTimeout(timer);
	timer = setTimeout(() => {
		const evict = evictionPending;
		evictionPending = false;
		for (const cleanup of cacheCleanups) cleanup(evict);
		(globalThis as { gc?: ExposedGc }).gc?.(LAST_RESORT);
	}, QUIET_MS);
}
