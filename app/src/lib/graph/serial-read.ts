/** Runs `read` one at a time; calls made meanwhile share one follow-up read that starts last. */
export function serialRead(read: () => Promise<void>): () => Promise<void> {
	let active: Promise<void> | null = null;
	let queued: Promise<void> | null = null;

	const start = () => {
		queued = null;
		const run = read().finally(() => {
			if (active === run) active = null;
		});
		active = run;
		return run;
	};

	return () => {
		if (queued) return queued;
		if (!active) return start();
		queued = active.then(start, start);
		return queued;
	};
}
