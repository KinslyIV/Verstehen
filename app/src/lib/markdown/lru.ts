/** Bounded cache that drops the least recently used entry; a `Map` keeps insertion order. */
export class LruCache<K, V> {
	readonly maxSize: number;
	readonly #entries = new Map<K, V>();

	constructor(maxSize: number) {
		this.maxSize = maxSize;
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
		if (this.#entries.size > this.maxSize) this.#entries.delete(this.#entries.keys().next().value!);
	}

	delete(key: K): boolean {
		return this.#entries.delete(key);
	}

	clear(): void {
		this.#entries.clear();
	}
}

/** Wraps a pure one-argument function so the last `maxSize` distinct inputs reuse their result. */
export function memoized<K, V>(
	compute: (key: K) => V,
	maxSize: number
): ((key: K) => V) & { clear(): void } {
	const cache = new LruCache<K, V>(maxSize);
	const result = (key: K) => {
		if (cache.has(key)) return cache.get(key) as V;
		const value = compute(key);
		cache.set(key, value);
		return value;
	};
	return Object.assign(result, { clear: () => cache.clear() });
}
