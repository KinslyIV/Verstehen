import { afterEach, beforeEach, expect, test, vi } from 'vitest';

beforeEach(() => {
	vi.resetModules();
	vi.useFakeTimers();
	vi.stubGlobal('gc', undefined);
});

afterEach(() => {
	vi.clearAllTimers();
	vi.useRealTimers();
	vi.unstubAllGlobals();
});

test('cleanup_waits_for_five_quiet_seconds_and_runs_before_gc', async () => {
	const { registerCacheCleanup, scheduleCleanup } = await import('./idle-cleanup');
	const calls: string[] = [];
	registerCacheCleanup(() => calls.push('cache'));
	const collect = vi.fn(() => calls.push('gc'));
	vi.stubGlobal('gc', collect);
	scheduleCleanup();
	vi.advanceTimersByTime(4_000);
	scheduleCleanup();
	vi.advanceTimersByTime(4_999);
	expect(calls).toEqual([]);
	vi.advanceTimersByTime(1);
	expect(calls).toEqual(['cache', 'gc']);
	expect(collect).toHaveBeenCalledWith({ type: 'major', execution: 'sync', flavor: 'last-resort' });
});

test('quiet_cleanup_runs_without_exposed_gc_and_preserves_settled_caches', async () => {
	const { registerCacheCleanup, scheduleCleanup } = await import('./idle-cleanup');
	const cleanup = vi.fn();
	registerCacheCleanup(cleanup);
	scheduleCleanup();
	vi.advanceTimersByTime(5_000);
	expect(cleanup).toHaveBeenCalledExactlyOnceWith(false);
});

test('eviction_survives_later_quiet_requests_and_resets_after_cleanup', async () => {
	const { registerCacheCleanup, scheduleCleanup } = await import('./idle-cleanup');
	const cleanup = vi.fn();
	registerCacheCleanup(cleanup);
	scheduleCleanup({ evictCaches: true });
	vi.advanceTimersByTime(3_000);
	scheduleCleanup();
	vi.advanceTimersByTime(5_000);
	expect(cleanup).toHaveBeenCalledExactlyOnceWith(true);
	scheduleCleanup();
	vi.advanceTimersByTime(5_000);
	expect(cleanup.mock.calls).toEqual([[true], [false]]);
});

test('markdown_releases_streaming_trees_on_quiet_cleanup_and_settled_trees_on_eviction', async () => {
	vi.useRealTimers();
	const { parseMarkdown } = await import('../markdown/pipeline');
	const { scheduleCleanup } = await import('./idle-cleanup');
	vi.useFakeTimers();
	const source = '**idle cleanup**';
	const streaming = parseMarkdown(source);
	const settled = parseMarkdown(source, false);
	expect(parseMarkdown(source)).toBe(streaming);
	expect(parseMarkdown(source, false)).toBe(settled);
	scheduleCleanup();
	vi.advanceTimersByTime(5_000);
	expect(parseMarkdown(source)).not.toBe(streaming);
	expect(parseMarkdown(source, false)).toBe(settled);
	scheduleCleanup({ evictCaches: true });
	vi.advanceTimersByTime(5_000);
	expect(parseMarkdown(source, false)).not.toBe(settled);
});
