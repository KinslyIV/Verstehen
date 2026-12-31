/* eslint-disable svelte/prefer-svelte-reactivity -- the registry's own bookkeeping must not trigger effects */
import { untrack } from 'svelte';
import { demoSrcDoc, isDemoEscape, reduceDemoBridgeState } from './jobs.js';

/** Where a lesson demo's frame can sit: in its conversation card or in the Demos tab. */
export type DemoPlace = 'card' | 'panel';

export interface DemoSpec {
	html: string;
	title: string;
	inverted: boolean;
}

/** A demo that nobody shows is kept running this long, and only one demo is kept. */
export const HIDDEN_PARK_MS = 45_000;
const INVERT = 'invert(1) hue-rotate(180deg)';

/** What the cards and the tab read about a demo: its height as the card shows it, and its error. */
export class DemoFrameState {
	height = $state<number | null>(null);
	error = $state<string | null>(null);
}

interface Slot {
	element: HTMLElement;
	onescape: () => void;
}

interface Live {
	frame: HTMLIFrameElement;
	html: string;
	place: DemoPlace | null;
	/** Counts the parkings, so the latest parked demo is the one that stays. */
	parkedAt: number;
	onescape?: () => void;
	timer?: ReturnType<typeof setTimeout>;
}

type Movable = HTMLElement & { moveBefore?: (node: Node, child: Node | null) => void };

/** Moves a connected frame keeping it running; false when this browser cannot, so it would reload. */
function moveKeepingState(frame: HTMLIFrameElement, parent: HTMLElement): boolean {
	const target = parent as Movable;
	if (typeof target.moveBefore !== 'function' || !frame.isConnected || !parent.isConnected)
		return false;
	try {
		target.moveBefore(frame, null);
		return true;
	} catch {
		return false;
	}
}

/** The one live iframe of each demo of a lesson, owned here and attached to empty slot elements.
 * It sits in the card or in the Demos tab, waits off screen while nobody shows it, and is never two.
 */
export class DemoFrames {
	private readonly states = new Map<string, DemoFrameState>();
	private readonly specs = new Map<string, DemoSpec>();
	private readonly slots = new Map<string, Map<DemoPlace, Slot>>();
	private readonly live = new Map<string, Live>();
	private lot: HTMLElement | undefined;
	private listening = false;
	private parkings = 0;

	/** `wanted` says where the demo belongs now, or null once it is gone from the lesson. */
	constructor(private readonly wanted: (id: string) => DemoPlace | null) {}

	state(id: string): DemoFrameState {
		let state = this.states.get(id);
		if (!state) this.states.set(id, (state = new DemoFrameState()));
		return state;
	}

	/** The frame as the demo should look and read; a frame already running takes it at once. */
	describe(id: string, spec: DemoSpec): void {
		this.specs.set(id, spec);
		const live = this.live.get(id);
		if (!live) return;
		if (live.html !== spec.html) {
			this.destroy(id);
			return untrack(() => this.reconcile(id));
		}
		live.frame.title = spec.title;
		live.frame.style.filter = spec.inverted ? INVERT : '';
	}

	/** An empty element is where the demo may sit; the returned function takes the slot back. */
	mount(id: string, place: DemoPlace, element: HTMLElement, onescape: () => void): () => void {
		const slot = { element, onescape };
		this.slotsOf(id).set(place, slot);
		untrack(() => this.reconcile(id));
		return () => this.unmount(id, place, slot);
	}

	/** Called as a slot starts to leave the page: its frame steps out before the element is removed. */
	release(element: HTMLElement): void {
		for (const [id, slots] of this.slots) {
			for (const [place, slot] of slots) {
				if (slot.element === element) this.unmount(id, place, slot);
			}
		}
	}

	/** Puts the demo where it belongs now; idempotent. */
	reconcile(id: string): void {
		const want = this.wanted(id);
		if (!want) return this.destroy(id);
		const slot = this.slots.get(id)?.get(want);
		const spec = this.specs.get(id);
		if (slot && spec) return this.place(id, spec, want, slot);
		if (this.live.has(id)) this.park(id, want);
	}

	/** Stops every frame: the lesson was left or deleted. */
	dispose(): void {
		for (const id of [...this.live.keys()]) this.destroy(id);
		this.lot?.remove();
		this.lot = undefined;
		if (this.listening) window.removeEventListener('message', this.receive);
		this.listening = false;
	}

	/** The ids whose frames exist, for tests and diagnostics. */
	get running(): string[] {
		return [...this.live.keys()];
	}

	frameOf(id: string): HTMLIFrameElement | undefined {
		return this.live.get(id)?.frame;
	}

	private slotsOf(id: string): Map<DemoPlace, Slot> {
		let slots = this.slots.get(id);
		if (!slots) this.slots.set(id, (slots = new Map()));
		return slots;
	}

	private unmount(id: string, place: DemoPlace, slot: Slot): void {
		const slots = this.slots.get(id);
		if (slots?.get(place) !== slot) return;
		slots.delete(place);
		untrack(() => this.reconcile(id));
	}

	private place(id: string, spec: DemoSpec, want: DemoPlace, slot: Slot): void {
		let live = this.live.get(id);
		if (live && live.html !== spec.html) {
			this.destroy(id);
			live = undefined;
		}
		live ??= this.create(id, spec);
		clearTimeout(live.timer);
		live.timer = undefined;
		live.place = want;
		live.onescape = slot.onescape;
		live.frame.title = spec.title;
		live.frame.style.filter = spec.inverted ? INVERT : '';
		live.frame.style.removeProperty('width');
		live.frame.style.removeProperty('height');
		if (live.frame.parentElement !== slot.element) this.move(live.frame, slot.element);
	}

	private create(id: string, spec: DemoSpec): Live {
		const frame = document.createElement('iframe');
		frame.setAttribute('sandbox', 'allow-scripts');
		frame.setAttribute('data-testid', 'demo-iframe');
		frame.srcdoc = demoSrcDoc(spec.html);
		const live: Live = { frame, html: spec.html, place: null, parkedAt: 0 };
		this.live.set(id, live);
		this.state(id).error = null;
		if (!this.listening) window.addEventListener('message', this.receive);
		this.listening = true;
		return live;
	}

	private move(frame: HTMLIFrameElement, parent: HTMLElement): void {
		if (!moveKeepingState(frame, parent)) parent.append(frame);
	}

	/** Waits off screen: a moment for a frame about to be placed again, 45 s for the tab's demo. */
	private park(id: string, want: DemoPlace): void {
		const live = this.live.get(id);
		if (!live) return;
		const lot = this.ensureLot();
		if (live.frame.parentElement !== lot) {
			const { width, height } = live.frame.getBoundingClientRect();
			if (!live.frame.isConnected || !moveKeepingState(live.frame, lot)) return this.destroy(id);
			live.frame.style.width = `${width}px`;
			live.frame.style.height = `${height}px`;
		}
		live.place = null;
		live.parkedAt = ++this.parkings;
		live.onescape = undefined;
		clearTimeout(live.timer);
		live.timer = setTimeout(() => this.destroy(id), want === 'panel' ? HIDDEN_PARK_MS : 0);
		if (want === 'panel') setTimeout(() => this.keepOnlyNewestHidden(), 0);
	}

	/** Hidden demos keep using the processor, so only the latest one waits. */
	private keepOnlyNewestHidden(): void {
		const waiting = [...this.live].filter(([, live]) => live.frame.parentElement === this.lot);
		const newest = Math.max(...waiting.map(([, live]) => live.parkedAt));
		for (const [id, live] of waiting) if (live.parkedAt !== newest) this.destroy(id);
	}

	private ensureLot(): HTMLElement {
		if (this.lot?.isConnected) return this.lot;
		const lot = document.createElement('div');
		lot.inert = true;
		lot.setAttribute('aria-hidden', 'true');
		lot.setAttribute('data-testid', 'demo-frame-lot');
		lot.style.cssText =
			'position:fixed;top:0;left:-20000px;visibility:hidden;pointer-events:none;contain:strict;width:1px;height:1px';
		document.body.append(lot);
		return (this.lot = lot);
	}

	private destroy(id: string): void {
		const live = this.live.get(id);
		if (!live) return;
		clearTimeout(live.timer);
		live.frame.remove();
		this.live.delete(id);
		this.state(id).error = null;
		if (this.lot && this.lot.childElementCount === 0) {
			this.lot.remove();
			this.lot = undefined;
		}
	}

	private readonly receive = (event: MessageEvent): void => {
		for (const [id, live] of this.live) {
			if (event.source !== live.frame.contentWindow) continue;
			if (isDemoEscape(event.data)) return live.onescape?.();
			const state = this.state(id);
			const next = reduceDemoBridgeState({ height: state.height, error: state.error }, event.data);
			if (next.error !== state.error) state.error = next.error;
			if (live.place === 'card' && next.height !== state.height) state.height = next.height;
			return;
		}
	};
}
