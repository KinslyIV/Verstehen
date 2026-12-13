import { untrack } from 'svelte';
import { SvelteSet } from 'svelte/reactivity';

/** Two 23rem columns: a card narrower than this stays stacked. */
export const COLUMNS_MIN_REM = 46;
/** How far the dock widens for a tall question, inside the transcript width. */
export const WIDE_DOCK_REM = 72;

export interface QuestionColumnsSource {
	/** Identity of the card; without one, or while disabled, it stays stacked. */
	id: string | undefined;
	enabled: boolean;
	card: HTMLElement | null;
	question: HTMLElement | null;
	answer: (HTMLElement | null)[];
}

const tallCards = new SvelteSet<string>();

function remember(id: string) {
	tallCards.add(id);
	if (tallCards.size > 256) tallCards.delete(tallCards.values().next().value!);
}

function rootRem(): number {
	return parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
}

/** A box's height, or its contents' for a `display: contents` wrapper. */
function partHeight(element: HTMLElement): number {
	const box = element.getBoundingClientRect().height;
	if (box) return box;
	const range = element.ownerDocument.createRange();
	range.selectNodeContents(element);
	return range.getBoundingClientRect().height;
}

/** A card goes to columns when its question part was at least as tall as its answer part while
 * stacked (kept per card, so columns never flip back on their own) and it is at least 46rem wide. */
export class QuestionColumns {
	tall = $state(false);
	#wide = $state(false);
	readonly columns = $derived(this.tall && this.#wide);

	constructor(source: () => QuestionColumnsSource) {
		$effect(() => {
			const { id, enabled, card, question, answer } = source();
			if (!enabled || !id || !card || !question) {
				this.tall = false;
				return;
			}
			this.tall = untrack(() => tallCards.has(id));
			const parts = answer.filter((part) => part !== null);
			const check = () => {
				this.#wide = card.clientWidth >= COLUMNS_MIN_REM * rootRem();
				if (untrack(() => this.tall) || !parts.length) return;
				const questionHeight = partHeight(question);
				const answerHeight = parts.reduce((sum, part) => sum + partHeight(part), 0);
				if (!questionHeight || !answerHeight || questionHeight + 1 < answerHeight) return;
				for (const part of parts) {
					if (part.querySelector('[aria-busy="true"]')) return;
					for (const image of part.querySelectorAll('img')) if (!image.complete) return;
				}
				remember(id);
				this.tall = true;
			};
			untrack(check);
			const observer = new ResizeObserver(() => untrack(check));
			for (const element of [card, question, ...parts]) observer.observe(element);
			return () => observer.disconnect();
		});
	}
}
