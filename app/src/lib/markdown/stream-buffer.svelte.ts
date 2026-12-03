const CATCH_UP_PER_FRAME = 0.12;

function prefersReducedMotion(): boolean {
	return typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/** Reveals streamed text one animation frame at a time; the backlog drains faster as it grows. */
export class StreamBuffer {
	text = $state('');
	#target: string;
	#frame: number | null = null;

	constructor(initial: string) {
		this.text = initial;
		this.#target = initial;
	}

	/** Sets the full text; a finished stream, reduced motion, or no animation frames show it at once. */
	update(target: string, streaming: boolean): void {
		this.#target = target;
		const canAnimate = typeof requestAnimationFrame === 'function' && !prefersReducedMotion();
		if (!streaming || !canAnimate || !target.startsWith(this.text)) {
			this.#cancelFrame();
			this.text = target;
		} else if (this.#frame === null && this.text.length < target.length) {
			this.#frame = requestAnimationFrame(() => this.#reveal());
		}
	}

	destroy(): void {
		this.#cancelFrame();
	}

	#reveal(): void {
		this.#frame = null;
		const backlog = this.#target.length - this.text.length;
		let end = this.text.length + Math.max(1, Math.ceil(backlog * CATCH_UP_PER_FRAME));
		if (/[\uDC00-\uDFFF]/.test(this.#target[end] ?? '')) end++;
		this.text = this.#target.slice(0, end);
		if (this.text.length < this.#target.length)
			this.#frame = requestAnimationFrame(() => this.#reveal());
	}

	#cancelFrame(): void {
		if (this.#frame !== null) cancelAnimationFrame(this.#frame);
		this.#frame = null;
	}
}
