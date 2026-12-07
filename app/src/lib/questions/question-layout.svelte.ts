import { untrack } from 'svelte';
import {
	createProbeHost,
	measureQuestionLayout,
	measuredLayouts,
	onFontsLoaded,
	questionContentFingerprint,
	questionContentReady,
	solveMeasured,
	type QuestionLayout,
	type QuestionParts
} from './question-layout.js';

/** Adaptive layout inputs in px; a null request means adaptation is off. */
export interface QuestionLayoutRequest {
	/** Maximum card inner width: the transcript width less chrome. */
	available: number;
	/** The default card inner width. */
	base: number;
	/** Column floor (23rem). */
	floor: number;
	/** Reading font identity: a change measures again. */
	key: string;
}

export function sameLayout(a: QuestionLayout | null, b: QuestionLayout | null): boolean {
	if (a === null || b === null) return a === b;
	if (a.kind === 'stacked' || b.kind === 'stacked') return a.kind === b.kind && a.width === b.width;
	return a.question === b.question && a.answer === b.answer;
}

/** The live rendered question: what readiness, the fingerprint and late-content detection read. */
export interface LiveQuestion {
	root: HTMLElement;
	/** Label, question and context. */
	question: HTMLElement;
	options: HTMLElement | null;
	/** Boxes whose height change at an unchanged width is late content. */
	observe: (HTMLElement | null)[];
}

export interface QuestionLayoutSource {
	/** Cache identity, unique per question and card kind. */
	cacheId: string;
	request: QuestionLayoutRequest | null;
	/** A different identity solves again. */
	identity: unknown;
	live: () => LiveQuestion | null;
	/** The parts measured: normally the live parts and the confidence row. */
	parts: (live: LiveQuestion) => QuestionParts;
	/** Called just before the arrangement changes, while the DOM still shows the old one. */
	onSwitch?: (from: QuestionLayout | null, to: QuestionLayout | null) => void;
}

const arrangement = (layout: QuestionLayout | null) =>
	layout?.kind === 'columns' ? 'columns' : 'stacked';

/** The adaptive layout of one question card (dock or answered card): measured once per question
 * and font after content settles, then decided from those numbers on every width change. */
export class QuestionLayoutState {
	layout = $state.raw<QuestionLayout | null>(null);
	#current: QuestionLayout | null = null;
	#version = $state(0);
	#seenVersion = 0;
	#stale = false;
	#deferred = false;
	#host: HTMLElement | null = null;

	/** Late-content watching follows these three alone; a width change is the solver's business. */
	readonly #enabled: boolean;
	readonly #identity: unknown;
	readonly #arrangement: 'columns' | 'stacked';

	constructor(source: () => QuestionLayoutSource) {
		this.#enabled = $derived(source().request !== null);
		this.#identity = $derived(source().identity);
		this.#arrangement = $derived(arrangement(this.layout));
		$effect(() => {
			const src = source();
			const version = this.#version;
			untrack(() => this.#decide(src, version));
		});
		$effect(() => {
			if (!this.#enabled) return;
			void this.#identity;
			void this.#arrangement;
			return untrack(() => this.#watchLateContent(source()));
		});
		$effect(() => () => {
			this.#host?.remove();
			this.#host = null;
		});
	}

	#decide(src: QuestionLayoutSource, version: number) {
		const { request } = src;
		const now = src.live();
		let next: QuestionLayout | null = null;
		if (request && now) {
			const key = `${src.cacheId}|${request.base}|${request.floor}|${request.key}`;
			if (version !== this.#seenVersion) {
				this.#seenVersion = version;
				this.#stale = true;
			}
			const content = questionContentFingerprint(now);
			const known = measuredLayouts.get(key);
			if (!this.#stale && known && known.content === content) {
				this.#deferred = false;
				next = solveMeasured(known.measure, request);
			} else if (!questionContentReady(now)) {
				// Until the content settles, the current budget still rules.
				this.#deferred = true;
				const current = this.#current;
				if (known) next = solveMeasured(known.measure, request);
				else if (current?.kind === 'columns' && current.width > request.available + 0.5) {
					next = {
						kind: 'stacked',
						width: Math.max(request.base, Math.min(current.width, request.available)),
						binding: true
					};
				} else return;
			} else {
				this.#deferred = false;
				if (!this.#host || this.#host.parentNode !== now.root) {
					this.#host = createProbeHost(now.root);
				}
				const result = measureQuestionLayout(src.parts(now), request, this.#host);
				next = result.layout;
				this.#stale = false;
				measuredLayouts.remember(key, { measure: result.measure, content });
			}
		}
		if (sameLayout(this.#current, next)) return;
		if (arrangement(this.#current) !== arrangement(next)) src.onSwitch?.(this.#current, next);
		this.#current = next;
		this.layout = next;
	}

	/** A height change at an unchanged width is content (late diagrams, images, fonts). */
	#watchLateContent(src: QuestionLayoutSource) {
		const now = src.live();
		if (!now) return;
		const seen = new WeakMap<Element, { w: number; h: number }>();
		let frame = 0;
		const schedule = () => {
			if (frame) return;
			frame = requestAnimationFrame(() => {
				frame = 0;
				this.#version++;
			});
		};
		const observer = new ResizeObserver((entries) => {
			for (const entry of entries) {
				const { width: w, height: h } = entry.contentRect;
				const last = seen.get(entry.target);
				seen.set(entry.target, { w, h });
				if (last && Math.abs(last.w - w) < 0.5 && Math.abs(last.h - h) > 0.5) schedule();
			}
		});
		for (const el of now.observe) if (el) observer.observe(el);
		const fonts = document.fonts;
		const offFonts = onFontsLoaded(fonts, schedule);
		let alive = true;
		const onFontsSettled = () => {
			if (alive && this.#deferred && fonts?.status !== 'loading') schedule();
		};
		fonts?.addEventListener?.('loadingdone', onFontsSettled);
		fonts?.addEventListener?.('loadingerror', onFontsSettled);
		void fonts?.ready?.then(onFontsSettled, onFontsSettled);
		const onLoad = (event: Event) => {
			if ((event.target as Element | null)?.tagName === 'IMG') schedule();
		};
		now.root.addEventListener('load', onLoad, true);
		now.root.addEventListener('error', onLoad, true);
		return () => {
			alive = false;
			observer.disconnect();
			offFonts();
			fonts?.removeEventListener?.('loadingdone', onFontsSettled);
			fonts?.removeEventListener?.('loadingerror', onFontsSettled);
			now.root.removeEventListener('load', onLoad, true);
			now.root.removeEventListener('error', onLoad, true);
			if (frame) cancelAnimationFrame(frame);
		};
	}
}
