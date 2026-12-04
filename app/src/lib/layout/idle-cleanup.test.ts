import { afterEach, expect, test, vi } from 'vitest';
import { scheduleCleanup } from './idle-cleanup';

afterEach(() => {
	vi.useRealTimers();
	vi.unstubAllGlobals();
});

test('cleanup_runs_once_after_the_last_request_has_been_quiet_for_five_seconds', () => {
	vi.useFakeTimers();
	const gc = vi.fn();
	vi.stubGlobal('gc', gc);
	scheduleCleanup();
	vi.advanceTimersByTime(4_000);
	scheduleCleanup();
	vi.advanceTimersByTime(4_999);
	expect(gc).not.toHaveBeenCalled();
	vi.advanceTimersByTime(1);
	expect(gc).toHaveBeenCalledExactlyOnceWith({
		type: 'major',
		execution: 'sync',
		flavor: 'last-resort'
	});
});

test('cleanup_does_nothing_where_gc_is_not_exposed', () => {
	vi.useFakeTimers();
	scheduleCleanup();
	expect(vi.getTimerCount()).toBe(0);
});
