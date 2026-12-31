import { hasOpenOverlay } from '#lib/questions/keyboard.js';
import { HidingEdge } from './hiding-edge.svelte.js';
import { layout } from './tiers.svelte.js';

/** Kept from when the choice only hid the top bar, so a device that chose it starts in compact mode. */
const storageKey = 'verstehen-top-bar-auto-hide';
const MENU_OPEN = '[aria-haspopup][aria-expanded="true"]';

function read(): boolean {
	try {
		return localStorage.getItem(storageKey) === 'on';
	} catch {
		return false;
	}
}

/** Compact mode: the sidebar and the top bars leave the layout and float in from their window edge.
 * The choice is kept per device in `localStorage`; the two edges reveal and hide independently.
 */
export class CompactMode {
	on = $state(read());
	/** Both bars (main area and right panel) reveal and hide together at the window's top edge. */
	readonly top = new HidingEdge({ holdSelector: `${MENU_OPEN}, input, [role="alert"]` });
	/** The sidebar floats in at the left edge; dialogs and menus it launched hold it open. */
	readonly left = new HidingEdge({
		holdSelector: MENU_OPEN,
		holdWhile: () => hasOpenOverlay({ ignoreDrawer: true })
	});

	/** The slim bar is for a mouse on the desktop tier; phones, tablets and touch keep the tall one. */
	readonly slim = $derived(layout.tier === 'desktop' && !layout.coarse);
	readonly active = $derived(this.slim && this.on);

	set(next: boolean): void {
		this.on = next;
		this.top.dismiss();
		this.left.dismiss();
		try {
			if (next) localStorage.setItem(storageKey, 'on');
			else localStorage.removeItem(storageKey);
		} catch {
			/* The choice still applies for this visit. */
		}
	}
}

export const compactMode = new CompactMode();
