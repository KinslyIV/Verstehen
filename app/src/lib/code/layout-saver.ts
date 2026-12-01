/** Send values one at a time; the returned promise settles once the newest value has been sent. */
export function createLatestWinsSaver<T>(send: (value: T) => Promise<void>) {
	let queued: { value: T } | null = null;
	let draining: Promise<void> | null = null;

	async function drain(): Promise<void> {
		try {
			while (queued) {
				const next = queued.value;
				queued = null;
				try {
					await send(next);
				} catch {
					/* A failed save must not block the next one. */
				}
			}
		} finally {
			draining = null;
		}
	}

	return function save(value: T): Promise<void> {
		queued = { value };
		draining ??= drain();
		return draining;
	};
}
