/** Send values one at a time; while one is in flight only the newest later value is kept. */
export function createLatestWinsSaver<T>(send: (value: T) => Promise<void>) {
	let running = false;
	let queued: { value: T } | null = null;
	return async function save(value: T): Promise<void> {
		queued = { value };
		if (running) return;
		running = true;
		try {
			while (queued) {
				const next = queued.value;
				queued = null;
				await send(next).catch(() => undefined);
			}
		} finally {
			running = false;
		}
	};
}
