import { registerCacheCleanup } from '#lib/layout/idle-cleanup.js';

/** Bounded cache that drops the least recently used entry; a `Map` keeps insertion order.
 * Idle cleanup clears it on eviction, and on every quiet cleanup when `clearWhenQuiet`. */
export class LruCache<K, V> {
	readonly #maxSize: number;
	readonly #entries = new Map<K, V>();

	constructor(maxSize: number, { clearWhenQuiet = false }: { clearWhenQuiet?: boolean } = {}) {
		this.#maxSize = maxSize;
		registerCacheCleanup((evictCaches) => {
			if (evictCaches || clearWhenQuiet) this.clear();
		});
	}

	get size(): number {
		return this.#entries.size;
	}

	has(key: K): boolean {
		return this.#entries.has(key);
	}

	get(key: K): V | undefined {
		if (!this.#entries.has(key)) return undefined;
		const value = this.#entries.get(key) as V;
		this.#entries.delete(key);
		this.#entries.set(key, value);
		return value;
	}

	set(key: K, value: V): void {
		this.#entries.delete(key);
		this.#entries.set(key, value);
		if (this.#entries.size > this.#maxSize)
			this.#entries.delete(this.#entries.keys().next().value!);
	}

	clear(): void {
		this.#entries.clear();
	}
}

/** Wraps a pure one-argument function so the last `maxSize` distinct inputs reuse their result. */
export function memoized<K, V>(compute: (key: K) => V, maxSize: number): (key: K) => V {
	const cache = new LruCache<K, V>(maxSize);
	return (key) => {
		if (cache.has(key)) return cache.get(key) as V;
		const value = compute(key);
		cache.set(key, value);
		return value;
	};
}
