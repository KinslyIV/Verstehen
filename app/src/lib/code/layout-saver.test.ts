import { expect, test } from 'vitest';
import { createLatestWinsSaver } from './layout-saver.js';

test('overlapping_saves_send_one_at_a_time_and_end_with_the_newest', async () => {
	const sent: number[] = [];
	let inFlight = 0;
	let maxInFlight = 0;
	const save = createLatestWinsSaver<number>(async (value) => {
		inFlight++;
		maxInFlight = Math.max(maxInFlight, inFlight);
		await new Promise((resolve) => setTimeout(resolve, 5));
		sent.push(value);
		inFlight--;
	});
	const first = save(1);
	void save(2);
	void save(3);
	await first;
	expect(sent).toEqual([1, 3]);
	expect(maxInFlight).toBe(1);
});

test('a_failed_save_does_not_block_the_next_one', async () => {
	const sent: number[] = [];
	const save = createLatestWinsSaver<number>(async (value) => {
		if (value === 1) throw new Error('offline');
		sent.push(value);
	});
	await save(1);
	await save(2);
	expect(sent).toEqual([2]);
});

test('a_save_resolves_only_after_its_own_value_was_sent', async () => {
	const sent: number[] = [];
	const save = createLatestWinsSaver<number>(async (value) => {
		await new Promise((resolve) => setTimeout(resolve, 5));
		sent.push(value);
	});
	void save(1);
	await save(2);
	expect(sent).toEqual([1, 2]);
});
