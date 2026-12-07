import { expect, test } from 'vitest';
import { serialRead } from './serial-read.js';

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
