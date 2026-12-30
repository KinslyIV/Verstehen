const QUIET_MS = 5_000;
/** Constant input still gets one cleanup a minute, so freed memory cannot pile up. */
const MAX_WAIT_MS = 60_000;
/** Not `scroll`: the lesson following a reply scrolls by itself, which is not the learner. */
const INPUT = ['wheel', 'pointerdown', 'pointermove', 'touchstart', 'touchmove', 'keydown'];
const LISTEN = { capture: true, passive: true };
const LAST_RESORT = { type: 'major', execution: 'sync', flavor: 'last-resort' } as const;
const cacheCleanups = new Set<(evictCaches: boolean) => void>();
let timer: ReturnType<typeof setTimeout> | undefined;
let pendingSince: number | undefined;
let lastActivity: number;
let evictionPending = false;
let holds = 0;

type ExposedGc = (options: typeof LAST_RESORT) => void;

/** Registers a cache cleanup; `LruCache` registers every cache it creates. */
export function registerCacheCleanup(cleanup: (evictCaches: boolean) => void): void {
	cacheCleanups.add(cleanup);
}

/** Releases cache references and returns freed desktop memory once the page has been idle. */
export function scheduleCleanup({ evictCaches = false }: { evictCaches?: boolean } = {}): void {
	evictionPending ||= evictCaches;
	if (pendingSince === undefined) {
		pendingSince = performance.now();
		lastActivity = -Infinity;
		for (const type of INPUT) globalThis.addEventListener?.(type, noteActivity, LISTEN);
	}
	clearTimeout(timer);
	timer = setTimeout(cleanUp, Math.min(QUIET_MS, pendingSince + MAX_WAIT_MS - performance.now()));
}

/** Learner input, or a reply still arriving: the collection's pause would show in either. */
export function noteActivity(): void {
	lastActivity = performance.now();
}

/** Counts as activity until released: a turn whose reply has not started streaming yet. */
export function holdCleanup(): () => void {
	holds++;
	return () => {
		holds--;
		noteActivity();
	};
}

/** The collection blocks the page, so it waits for a pause in the activity. */
function cleanUp(): void {
	if (holds > 0) noteActivity();
	const due = Math.min(lastActivity + QUIET_MS, pendingSince! + MAX_WAIT_MS);
	const wait = due - performance.now();
	if (wait > 0) {
		timer = setTimeout(cleanUp, wait);
		return;
	}
	pendingSince = undefined;
	for (const type of INPUT) globalThis.removeEventListener?.(type, noteActivity, LISTEN);
	const evict = evictionPending;
	evictionPending = false;
	for (const cleanup of cacheCleanups) cleanup(evict);
	(globalThis as { gc?: ExposedGc }).gc?.(LAST_RESORT);
}
