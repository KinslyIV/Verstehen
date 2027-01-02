const VIEWPORT = '[data-slot="message-scroller-viewport"]';
const ITEM = '[data-slot="message-scroller-item"]';

/** Remembers where the learner is reading before a card changes height; the returned function scrolls
 * back by whatever moved. A card in view keeps its top edge, a card above keeps the text being read.
 */
export function holdReading(card: HTMLElement): () => void {
	const viewport = card.closest<HTMLElement>(VIEWPORT);
	if (!viewport) return () => {};
	const top = viewport.getBoundingClientRect().top;
	const anchor =
		card.getBoundingClientRect().top >= top
			? card
			: [...viewport.querySelectorAll<HTMLElement>(ITEM)].find(
					(item) => item.getBoundingClientRect().bottom > top
				);
	if (!anchor) return () => {};
	const before = anchor.getBoundingClientRect().top;
	return () => {
		const moved = anchor.getBoundingClientRect().top - before;
		if (moved !== 0) viewport.scrollTop += moved;
	};
}
