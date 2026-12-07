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

export interface RunPolledRead {
	load: () => Promise<void>;
	stop: () => void;
}

/** A serialRead with one timer that repeats every `intervalMs` while the last successful read says a run is active. */
export function runPolledRead(
	read: () => Promise<void>,
	isRunning: () => boolean,
	intervalMs = 2000
): RunPolledRead {
	let timer: ReturnType<typeof setTimeout> | undefined;
	let stopped = false;
	const serial = serialRead(() => (stopped ? Promise.resolve() : read()));

	const load = async () => {
		if (stopped) return;
		clearTimeout(timer);
		await serial();
		clearTimeout(timer);
		if (!stopped && isRunning()) timer = setTimeout(() => void load(), intervalMs);
	};
	const stop = () => {
		stopped = true;
		clearTimeout(timer);
	};
	return { load, stop };
}
