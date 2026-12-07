import { expect, test, vi } from 'vitest';
import { runPolledRead, serialRead } from './serial-read.js';

const deferred = <T>() => {
	let resolve!: (value: T) => void;
	const promise = new Promise<T>((done) => (resolve = done));
	return { promise, resolve };
};

test('a_call_resolves_only_after_a_read_that_started_after_it_has_finished', async () => {
	const finishes = [deferred<void>(), deferred<void>()];
	const started: number[] = [];
	const settled: number[] = [];
	const read = serialRead(async () => {
		const index = started.length;
		started.push(index);
		await finishes[index]!.promise;
		settled.push(index);
	});

	void read();
	const afterPost = read();
	const sameFollowUp = read();
	expect(started).toEqual([0]);
	expect(sameFollowUp).toBe(afterPost);

	finishes[0]!.resolve();
	await new Promise((resolve) => setTimeout(resolve, 0));
	expect(started).toEqual([0, 1]);
	expect(settled).toEqual([0]);
	finishes[1]!.resolve();
	await afterPost;
	expect(settled).toEqual([0, 1]);
});

test('polling_repeats_while_the_last_read_is_running_and_stops_when_it_settles_or_is_stopped', async () => {
	vi.useFakeTimers();
	try {
		let running = true;
		const read = vi.fn(async () => {});
		const poll = runPolledRead(read, () => running, 2000);
		await poll.load();
		await vi.advanceTimersByTimeAsync(2000);
		expect(read).toHaveBeenCalledTimes(2);
		running = false;
		await vi.advanceTimersByTimeAsync(2000);
		expect(read).toHaveBeenCalledTimes(3);
		await vi.advanceTimersByTimeAsync(10000);
		expect(read).toHaveBeenCalledTimes(3);

		running = true;
		await poll.load();
		poll.stop();
		await vi.advanceTimersByTimeAsync(10000);
		expect(read).toHaveBeenCalledTimes(4);
	} finally {
		vi.useRealTimers();
	}
});

test('overlapping_polled_loads_keep_one_timer_so_stop_ends_every_read', async () => {
	vi.useFakeTimers();
	try {
		const finishes = [deferred<void>(), deferred<void>()];
		let calls = 0;
		const read = vi.fn(async () => {
			const finish = finishes[calls++];
			if (finish) await finish.promise;
		});
		const poll = runPolledRead(read, () => true, 2000);
		const first = poll.load();
		const second = poll.load();
		finishes[0]!.resolve();
		await vi.advanceTimersByTimeAsync(0);
		finishes[1]!.resolve();
		await Promise.all([first, second]);
		expect(read).toHaveBeenCalledTimes(2);

		poll.stop();
		await vi.advanceTimersByTimeAsync(10000);
		expect(read).toHaveBeenCalledTimes(2);
		await poll.load();
		expect(read).toHaveBeenCalledTimes(2);
	} finally {
		vi.useRealTimers();
	}
});

test('a_read_queued_behind_an_active_one_does_not_start_after_stop', async () => {
	const finish = deferred<void>();
	const read = vi.fn(async () => {
		if (read.mock.calls.length === 1) await finish.promise;
	});
	const poll = runPolledRead(read, () => false, 2000);
	const active = poll.load();
	const queued = poll.load();
	poll.stop();
	finish.resolve();
	await Promise.all([active, queued]);
	expect(read).toHaveBeenCalledTimes(1);
});
