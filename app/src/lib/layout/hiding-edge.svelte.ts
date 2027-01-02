import { SvelteSet } from 'svelte/reactivity';

export const REVEAL_DELAY_MS = 150;
export const HIDE_DELAY_MS = 250;
/** How close to the window's edge the pointer reveals what hides there, in CSS pixels. */
export const EDGE_PX = 3;

type Options = {
	/** Elements inside a region that hold it open while they exist, such as an open menu. */
	holdSelector: string;
	/** Anything else that holds the regions open, such as a dialog they launched. */
	holdWhile?: () => boolean;
};

/** One thing that hides until the pointer reaches a window edge (the top bars, the sidebar).
 * The regions it hides reveal after a short delay, and hide again once nothing holds them open.
 */
export class HidingEdge {
	revealed = $state(false);
	private regions = new SvelteSet<HTMLElement>();
	private pointers = new SvelteSet<object>();
	private timer: ReturnType<typeof setTimeout> | undefined;
	private latched = false;

	constructor(private options: Options) {}

	/** Registers a region; returns the function that removes it. */
	attach(region: HTMLElement): () => void {
		this.regions.add(region);
		const watcher = new MutationObserver(() => this.settle());
		watcher.observe(region, {
			subtree: true,
			childList: true,
			attributes: true,
			attributeFilter: ['aria-expanded']
		});
		return () => {
			watcher.disconnect();
			this.regions.delete(region);
			this.settle();
		};
	}

	/** `key` stands for one place the pointer can hold the regions open (an edge, a region, a frame strip). */
	pointerOver(key: object, over: boolean): void {
		if (over === this.pointers.has(key)) return;
		this.latched = false;
		if (over) this.pointers.add(key);
		else this.pointers.delete(key);
		if (this.pointers.size === 0) this.settle();
		else if (this.revealed) this.cancel();
		else this.schedule(() => (this.revealed = true), REVEAL_DELAY_MS);
	}

	/** Keyboard focus (or a field) entering a region reveals it; the focus a mouse or a script leaves does not. */
	focusIn(): void {
		if (!this.held()) return this.settle();
		this.cancel();
		this.revealed = true;
	}

	/** Hides after a short grace period unless the pointer, focus, or a menu holds the regions open.
	 * A hide already on its way keeps its deadline, so page updates cannot postpone it.
	 */
	settle(): void {
		if (this.latched || this.pointers.size > 0 || this.held()) {
			if (this.revealed) this.cancel();
			return;
		}
		if (!this.revealed) this.cancel();
		else if (this.timer === undefined) this.schedule(() => (this.revealed = false), HIDE_DELAY_MS);
	}

	/** Reveals at once and keeps the regions open until `release`, `dismiss` or `close`. */
	open(): void {
		this.cancel();
		this.latched = true;
		this.revealed = true;
	}

	/** Ends what `open` kept; the regions hide unless something else holds them. */
	release(): void {
		this.latched = false;
		this.settle();
	}

	/** Hides at once and forgets every hold except keyboard focus. */
	dismiss(): void {
		this.pointers.clear();
		this.latched = false;
		this.cancel();
		this.revealed = false;
	}

	/** Dismisses and takes focus out of the regions, so that focus does not keep them open. */
	close(): void {
		const focused = document.activeElement;
		if (focused instanceof HTMLElement && [...this.regions].some((r) => r.contains(focused)))
			focused.blur();
		this.dismiss();
	}

	/** Keyboard focus counts, not the focus a mouse click leaves on a button. */
	private held(): boolean {
		const focused = document.activeElement;
		const typing = focused?.matches(':focus-visible') ?? false;
		return (
			[...this.regions].some(
				(region) =>
					(typing && focused !== null && region.contains(focused)) ||
					region.querySelector(this.options.holdSelector) !== null
			) ||
			(this.options.holdWhile?.() ?? false)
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
