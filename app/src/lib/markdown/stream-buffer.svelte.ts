import { noteActivity } from '#lib/layout/idle-cleanup.js';

const STEP_MS = 33;
const CATCH_UP_PER_STEP = 0.3;

function prefersReducedMotion(): boolean {
	return typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
}

function commonPrefixLength(a: string, b: string): number {
	let i = 0;
	while (i < a.length && i < b.length && a[i] === b[i]) i++;
	return i;
}

/** Index of the first whitespace at or after `from`, or the end of `text`. */
function wordEnd(text: string, from: number): number {
	let i = from;
	while (i < text.length && !/\s/.test(text[i]!)) i++;
	return i;
}

/** Reveals streamed text in whole words about 30 times a second; the backlog drains faster as it grows. */
export class StreamBuffer {
	text = $state('');
	#target: string;
	#frame: number | null = null;
	#lastStep = -Infinity;

	constructor(initial: string) {
		this.text = initial;
		this.#target = initial;
	}

	/** Sets the full text; a finished stream, reduced motion, or no animation frames show it at once. */
	update(target: string, streaming: boolean): void {
		this.#target = target;
		if (streaming) noteActivity();
		const canAnimate = typeof requestAnimationFrame === 'function' && !prefersReducedMotion();
		if (!streaming || !canAnimate) {
			this.#cancelFrame();
			this.text = target;
			return;
		}
		if (!target.startsWith(this.text))
			this.text = target.slice(0, commonPrefixLength(this.text, target));
		if (this.#frame === null && this.text.length < target.length)
			this.#frame = requestAnimationFrame((time) => this.#reveal(time));
	}

	destroy(): void {
		this.#cancelFrame();
	}

	#reveal(time: number): void {
		this.#frame = null;
		if (time - this.#lastStep >= STEP_MS) {
			this.#lastStep = time;
			const backlog = this.#target.length - this.text.length;
			const step = Math.ceil(backlog * CATCH_UP_PER_STEP);
			this.text = this.#target.slice(0, wordEnd(this.#target, this.text.length + step));
		}
		if (this.text.length < this.#target.length)
			this.#frame = requestAnimationFrame((next) => this.#reveal(next));
	}

	#cancelFrame(): void {
		if (this.#frame !== null) cancelAnimationFrame(this.#frame);
		this.#frame = null;
	}
}
