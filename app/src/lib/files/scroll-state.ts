/** Restores a scroll container's position once and reports later scrolling. */
export function scrollState(
	node: HTMLElement,
	options: { top?: number | null; onscroll: (top: number) => void }
) {
	node.scrollTop = options.top ?? 0;
	const report = () => options.onscroll(node.scrollTop);
	node.addEventListener('scroll', report, { passive: true });
	return { destroy: () => node.removeEventListener('scroll', report) };
}
