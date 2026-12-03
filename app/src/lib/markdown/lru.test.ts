import { expect, test } from 'vitest';
import { LruCache } from './lru';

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
