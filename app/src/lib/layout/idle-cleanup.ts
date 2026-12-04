const QUIET_MS = 5_000;
const LAST_RESORT = { type: 'major', execution: 'sync', flavor: 'last-resort' } as const;
let timer: ReturnType<typeof setTimeout> | undefined;

type ExposedGc = (options: typeof LAST_RESORT) => void;

/** Frees memory once nothing has asked for a cleanup for a few seconds; the last-resort flavor also
 * returns the freed memory to the system. Only the desktop shell exposes `gc`. */
export function scheduleCleanup(): void {
	const collect = (globalThis as { gc?: ExposedGc }).gc;
	if (!collect) return;
	clearTimeout(timer);
	timer = setTimeout(() => collect(LAST_RESORT), QUIET_MS);
}
