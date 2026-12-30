import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { memoized } from '../markdown/lru';
import { parseMarkdown } from '../markdown/pipeline';
import { StreamBuffer } from '../markdown/stream-buffer.svelte';
import { holdCleanup, registerCacheCleanup, scheduleCleanup } from './idle-cleanup';

beforeEach(() => {
	vi.useFakeTimers();
	vi.stubGlobal('gc', undefined);
});

/** Stands in for the window's input events, which Node does not have. */
function stubInput() {
	const input = new EventTarget();
	vi.stubGlobal('addEventListener', input.addEventListener.bind(input));
	vi.stubGlobal('removeEventListener', input.removeEventListener.bind(input));
	return input;
}

afterEach(() => {
	vi.clearAllTimers();
	vi.useRealTimers();
	vi.unstubAllGlobals();
});

test('cleanup_waits_for_five_quiet_seconds_and_runs_before_gc', () => {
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

test('input_postpones_cleanup_until_the_learner_pauses', () => {
	const input = stubInput();
	const cleanup = vi.fn();
	registerCacheCleanup(cleanup);
	scheduleCleanup();
	for (const type of ['wheel', 'touchmove', 'pointerdown', 'keydown']) {
		vi.advanceTimersByTime(4_000);
		input.dispatchEvent(new Event(type));
	}
	vi.advanceTimersByTime(4_999);
	expect(cleanup).not.toHaveBeenCalled();
	vi.advanceTimersByTime(1);
	expect(cleanup).toHaveBeenCalledOnce();
});

test('the_lesson_scrolling_by_itself_does_not_postpone_cleanup', () => {
	const input = stubInput();
	const cleanup = vi.fn();
	registerCacheCleanup(cleanup);
	scheduleCleanup();
	vi.advanceTimersByTime(4_000);
	input.dispatchEvent(new Event('scroll'));
	vi.advanceTimersByTime(1_000);
	expect(cleanup).toHaveBeenCalledOnce();
});

test('a_reply_still_streaming_postpones_cleanup', () => {
	const cleanup = vi.fn();
	registerCacheCleanup(cleanup);
	const reply = new StreamBuffer('');
	scheduleCleanup();
	for (const text of ['A', 'A reply']) {
		vi.advanceTimersByTime(4_000);
		reply.update(text, true);
	}
	vi.advanceTimersByTime(4_999);
	expect(cleanup).not.toHaveBeenCalled();
	vi.advanceTimersByTime(1);
	expect(cleanup).toHaveBeenCalledOnce();
});

test('a_reply_without_text_yet_holds_cleanup_for_up_to_a_minute', () => {
	const cleanup = vi.fn();
	registerCacheCleanup(cleanup);
	scheduleCleanup();
	const release = holdCleanup();
	vi.advanceTimersByTime(30_000);
	release();
	vi.advanceTimersByTime(4_999);
	expect(cleanup).not.toHaveBeenCalled();
	vi.advanceTimersByTime(1);
	expect(cleanup).toHaveBeenCalledOnce();

	scheduleCleanup();
	const second = holdCleanup();
	vi.advanceTimersByTime(60_000);
	expect(cleanup).toHaveBeenCalledTimes(2);
	second();
});

test('cleanup_runs_within_a_minute_under_constant_input', () => {
	const input = stubInput();
	const cleanup = vi.fn();
	registerCacheCleanup(cleanup);
	scheduleCleanup();
	for (let second = 1; second < 60; second++) {
		vi.advanceTimersByTime(1_000);
		input.dispatchEvent(new Event('wheel'));
		if (second % 3 === 0) scheduleCleanup();
	}
	expect(cleanup).not.toHaveBeenCalled();
	vi.advanceTimersByTime(1_000);
	expect(cleanup).toHaveBeenCalledOnce();
});

test('quiet_cleanup_runs_without_exposed_gc_and_does_not_evict', () => {
	const cleanup = vi.fn();
	registerCacheCleanup(cleanup);
	scheduleCleanup();
	vi.advanceTimersByTime(5_000);
	expect(cleanup).toHaveBeenCalledExactlyOnceWith(false);
});

test('eviction_survives_later_quiet_requests_and_resets_after_cleanup', () => {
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

test('markdown_releases_streaming_and_settled_trees_on_quiet_cleanup', () => {
	const source = '**idle cleanup**';
	const streaming = parseMarkdown(source);
	const settled = parseMarkdown(source, false);
	expect(parseMarkdown(source)).toBe(streaming);
	expect(parseMarkdown(source, false)).toBe(settled);
	scheduleCleanup();
	vi.advanceTimersByTime(5_000);
	expect(parseMarkdown(source)).not.toBe(streaming);
	expect(parseMarkdown(source, false)).not.toBe(settled);
});

test('memoized_results_survive_quiet_cleanup_and_recompute_after_eviction', () => {
	const compute = vi.fn((text: string) => ({ text }));
	const cached = memoized(compute, 2);
	const first = cached('a');
	scheduleCleanup();
	vi.advanceTimersByTime(5_000);
	expect(cached('a')).toBe(first);
	scheduleCleanup({ evictCaches: true });
	vi.advanceTimersByTime(5_000);
	expect(cached('a')).not.toBe(first);
	expect(compute).toHaveBeenCalledTimes(2);
});
