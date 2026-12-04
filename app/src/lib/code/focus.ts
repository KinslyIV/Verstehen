/** True when `target` (or the focused element) is inside a terminal pane. */
export function isTerminalFocused(target?: EventTarget | null): boolean {
	const element =
		target instanceof Element
			? target
			: typeof document !== 'undefined'
				? document.activeElement
				: null;
	return element instanceof Element && element.closest('[data-terminal-pane], .xterm') !== null;
}
