import { getContext, setContext } from 'svelte';
import { IsMobile } from '#lib/components/ui/hooks/is-mobile.svelte.js';
import { SIDEBAR_KEYBOARD_SHORTCUT } from './constants.js';

type Getter<T> = () => T;

export type SidebarStateProps = {
	/**
	 * A getter function that returns the current open state of the sidebar.
	 * We use a getter function here to support `bind:open` on the `Sidebar.Provider`
	 * component.
	 */
	open: Getter<boolean>;

	/**
	 * A function that sets the open state of the sidebar. To support `bind:open`, we need
	 * a source of truth for changing the open state to ensure it will be synced throughout
	 * the sub-components and any `bind:` references.
	 */
	setOpen: (open: boolean) => void;

	/** True for a Ctrl+B that belongs to something else, such as an editor or a terminal. */
	ignoresShortcut?: (event: KeyboardEvent) => boolean;

	/** Compact mode: the sidebar floats over the page and `setRevealed` shows it, leaving `open` alone. */
	floating?: {
		active: Getter<boolean>;
		revealed: Getter<boolean>;
		setRevealed: (revealed: boolean) => void;
	};
};

class SidebarState {
	readonly props: SidebarStateProps;
	open = $derived.by(() => this.props.open());
	openMobile = $state(false);
	setOpen: SidebarStateProps['setOpen'];
	#isMobile: IsMobile;
	state = $derived.by(() => (this.open ? 'expanded' : 'collapsed'));

	constructor(props: SidebarStateProps) {
		this.setOpen = props.setOpen;
		this.#isMobile = new IsMobile();
		this.props = props;
	}

	// Convenience getter for checking if the sidebar is mobile
	// without this, we would need to use `sidebar.isMobile.current` everywhere
	get isMobile() {
		return this.#isMobile.current;
	}

	get floating(): boolean {
		return this.props.floating?.active() ?? false;
	}

	get revealed(): boolean {
		return this.props.floating?.revealed() ?? false;
	}

	// Event handler to apply to the `<svelte:window>`
	handleShortcutKeydown = (e: KeyboardEvent) => {
		if (e.key !== SIDEBAR_KEYBOARD_SHORTCUT || !(e.metaKey || e.ctrlKey)) return;
		if (this.props.ignoresShortcut?.(e)) return;
		e.preventDefault();
		this.toggle();
	};

	/** Shows the sidebar: the floating one in compact mode, else opens it (or the phone drawer). */
	show = () => {
		if (this.floating) this.props.floating?.setRevealed(true);
		else if (this.#isMobile.current) this.openMobile = true;
		else this.setOpen(true);
	};

	setOpenMobile = (value: boolean) => {
		this.openMobile = value;
	};

	toggle = () => {
		if (this.floating) return this.props.floating?.setRevealed(!this.revealed);
		return this.#isMobile.current ? (this.openMobile = !this.openMobile) : this.setOpen(!this.open);
	};
}

const SYMBOL_KEY = 'scn-sidebar';

/**
 * Instantiates a new `SidebarState` instance and sets it in the context.
 *
 * @param props The constructor props for the `SidebarState` class.
 * @returns  The `SidebarState` instance.
 */
export function setSidebar(props: SidebarStateProps): SidebarState {
	return setContext(Symbol.for(SYMBOL_KEY), new SidebarState(props));
}

/**
 * Retrieves the `SidebarState` instance from the context. This is a class instance,
 * so you cannot destructure it.
 * @returns The `SidebarState` instance.
 */
export function useSidebar(): SidebarState {
	return getContext(Symbol.for(SYMBOL_KEY));
}
