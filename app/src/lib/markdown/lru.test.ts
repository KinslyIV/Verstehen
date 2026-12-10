import { expect, test, vi } from 'vitest';
import { LruCache, memoized } from './lru';

test('lru_drops_the_least_recently_used_entry_when_full', () => {
	const cache = new LruCache<string, number>(2);
	cache.set('a', 1);
	cache.set('b', 2);
	expect(cache.get('a')).toBe(1);
	cache.set('c', 3);
	expect(cache.has('b')).toBe(false);
	expect([cache.get('a'), cache.get('c')]).toEqual([1, 3]);
	expect(cache.size).toBe(2);
});

test('lru_set_refreshes_an_existing_key_without_growing', () => {
	const cache = new LruCache<string, number>(2);
	cache.set('a', 1);
	cache.set('b', 2);
	cache.set('a', 10);
	cache.set('c', 3);
	expect(cache.get('a')).toBe(10);
	expect(cache.has('b')).toBe(false);
});

test('lru_keeps_falsy_values_and_supports_delete_and_clear', () => {
	const cache = new LruCache<string, number>(3);
	cache.set('zero', 0);
	expect(cache.get('zero')).toBe(0);
	expect(cache.get('missing')).toBeUndefined();
	expect(cache.delete('zero')).toBe(true);
	expect(cache.delete('zero')).toBe(false);
	cache.set('a', 1);
	cache.clear();
	expect(cache.size).toBe(0);
});

test('memoized_reuses_results_and_recomputes_inputs_it_dropped', () => {
	const compute = vi.fn((text: string) => text.toUpperCase());
	const upper = memoized(compute, 2);
	expect([upper('a'), upper('a'), upper('b')]).toEqual(['A', 'A', 'B']);
	expect(compute).toHaveBeenCalledTimes(2);
	upper('c');
	upper('a');
	expect(compute).toHaveBeenCalledTimes(4);
});

test('memoized_clear_releases_results_and_recomputes_them', () => {
	const compute = vi.fn((text: string) => ({ text }));
	const cached = memoized(compute, 2);
	const first = cached('a');
	expect(cached('a')).toBe(first);
	cached.clear();
	expect(cached('a')).toEqual(first);
	expect(cached('a')).not.toBe(first);
	expect(compute).toHaveBeenCalledTimes(2);
});
