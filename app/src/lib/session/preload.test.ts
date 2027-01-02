import { afterEach, expect, test, vi } from 'vitest';
import { ABORTED } from '#lib/abort.js';
import * as api from '#lib/api/client.js';
import { preloadSession } from './preload.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSession: vi.fn()
}));

const sessionRecord: api.SessionDetail = {
	side_segments: { by_entry: {}, entry_points: {}, current: null },
	id: 'one',
	title: 'Lesson',
	kind: 'teach',
	entries: [],
	turn_in_flight: false,
	turn_error: null
};

afterEach(() => {
	vi.useRealTimers();
	vi.mocked(api.getSession).mockReset();
});

test('fast_preload_returns_record_and_timestamp', async () => {
	vi.mocked(api.getSession).mockResolvedValue(sessionRecord);
	const before = Date.now();
	const result = await preloadSession('one', 2_000);
	const after = Date.now();
	expect(result?.record).toEqual(sessionRecord);
	expect(result?.loadedAt).toBeGreaterThanOrEqual(before);
	expect(result?.loadedAt).toBeLessThanOrEqual(after);
});

test('stalled_preload_aborts_with_ABORTED_and_returns_undefined', async () => {
	vi.useFakeTimers();
	let capturedSignal: AbortSignal | undefined;
	vi.mocked(api.getSession).mockImplementation(
		(_id, signal) =>
			new Promise((_resolve, reject) => {
				capturedSignal = signal;
				signal?.addEventListener('abort', () => reject(signal.reason));
			})
	);
	const pending = preloadSession('one', 2_000);
	await vi.advanceTimersByTimeAsync(2_000);
	expect(await pending).toBeUndefined();
	expect(capturedSignal?.aborted).toBe(true);
	expect(capturedSignal?.reason).toBe(ABORTED);
});

test('preload_returns_undefined_when_getSession_fails', async () => {
	vi.mocked(api.getSession).mockRejectedValue(new Error('not found'));
	expect(await preloadSession('one', 2_000)).toBeUndefined();
});
