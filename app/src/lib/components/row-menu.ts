/** Opens the same context menu as a right-click, anchored below the row actions button. */
export function openRowMenu(event: MouseEvent & { currentTarget: HTMLButtonElement }) {
	event.preventDefault();
	event.stopPropagation();
	const button = event.currentTarget;
	const box = button.getBoundingClientRect();
	button.dispatchEvent(
		new MouseEvent('contextmenu', { bubbles: true, clientX: box.left, clientY: box.bottom })
	);
}
