import { SvelteSet } from 'svelte/reactivity';
import { layout } from './tiers.svelte.js';

export const REVEAL_DELAY_MS = 150;
export const HIDE_DELAY_MS = 250;
/** How close to the window's top edge the pointer reveals the bars, in CSS pixels. */
export const EDGE_PX = 3;
const storageKey = 'verstehen-top-bar-auto-hide';
/** A menu a bar opened, or a field being edited in it, keeps the bar open. */
const HOLD_SELECTOR = '[aria-haspopup][aria-expanded="true"], input, [role="alert"]';

function read(): boolean {
	try {
		return localStorage.getItem(storageKey) === 'on';
	} catch {
		return false;
	}
}

/** The desktop top bars (main area and right panel) and whether they hide until the pointer reaches the top edge.
 * The choice is kept per device in `localStorage`; both bars reveal and hide together.
 */
export class TopBar {
	autoHide = $state(read());
	revealed = $state(false);
	private bars = new SvelteSet<HTMLElement>();
	private pointers = new SvelteSet<object>();
	private timer: ReturnType<typeof setTimeout> | undefined;

	/** The slim bar is for a mouse on the desktop tier; phones, tablets and touch keep the tall one. */
	readonly compact = $derived(layout.tier === 'desktop' && !layout.coarse);
	readonly hides = $derived(this.compact && this.autoHide);

	set(next: boolean): void {
		this.autoHide = next;
		this.pointers.clear();
		this.cancel();
		this.revealed = next && this.held();
		try {
			if (next) localStorage.setItem(storageKey, 'on');
			else localStorage.removeItem(storageKey);
		} catch {
			/* The choice still applies for this visit. */
		}
	}

	/** Registers a bar; returns the function that removes it. */
	attach(bar: HTMLElement): () => void {
		this.bars.add(bar);
		const watcher = new MutationObserver(() => this.settle());
		watcher.observe(bar, {
			subtree: true,
			childList: true,
			attributes: true,
			attributeFilter: ['aria-expanded']
		});
		return () => {
			watcher.disconnect();
			this.bars.delete(bar);
			this.settle();
		};
	}

	/** `key` stands for one place the pointer can hold the bars open (a top edge, a bar and its notices). */
	pointerOver(key: object, over: boolean): void {
		if (over === this.pointers.has(key)) return;
		if (over) this.pointers.add(key);
		else this.pointers.delete(key);
		if (this.pointers.size === 0) this.settle();
		else if (this.revealed) this.cancel();
		else this.schedule(() => (this.revealed = true), REVEAL_DELAY_MS);
	}

	/** Keyboard focus (or a field) entering a bar reveals it; the focus a mouse or a script leaves does not. */
	focusIn(): void {
		if (!this.held()) return this.settle();
		this.cancel();
		this.revealed = true;
	}

	/** Hides after a short grace period unless the pointer, focus, or a menu holds the bars open. */
	settle(): void {
		if (this.pointers.size > 0 || this.held()) {
			if (this.revealed) this.cancel();
			return;
		}
		if (this.revealed) this.schedule(() => (this.revealed = false), HIDE_DELAY_MS);
		else this.cancel();
	}

	/** Keyboard focus counts, not the focus a mouse click leaves on a button. */
	private held(): boolean {
		const focused = document.activeElement;
		const typing = focused?.matches(':focus-visible') ?? false;
		return [...this.bars].some(
			(bar) =>
				(typing && focused !== null && bar.contains(focused)) ||
				bar.querySelector(HOLD_SELECTOR) !== null
		);
	}

	private schedule(action: () => void, delay: number): void {
		this.cancel();
		this.timer = setTimeout(() => {
			this.timer = undefined;
			action();
		}, delay);
	}

	private cancel(): void {
		clearTimeout(this.timer);
		this.timer = undefined;
	}
}

export const topBar = new TopBar();
