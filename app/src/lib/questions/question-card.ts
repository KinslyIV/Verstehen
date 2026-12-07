import { cn } from '#lib/utils.js';
import { cloneWithImageSizes, CONFIDENCE_ROW_PAD } from './question-layout.js';

/** The question card's static geometry: the dock's markup and the answered card's stand-in share it. */
export const QC_LABEL = 'mb-1 text-xs font-medium tracking-wide text-muted-foreground uppercase';
export const QC_QUESTION = 'mb-3 font-medium';
export const QC_CONTEXT = 'mb-3 text-sm text-muted-foreground';
export const QC_OPTION_LIST = 'flex flex-col gap-2 pb-2';
export const QC_OPTION_ROW =
	'flex w-full items-center gap-3 rounded-lg border px-3 py-2 text-left text-sm';
export const QC_OPTION_MARK = 'flex size-4 shrink-0 items-center justify-center border select-none';
export const QC_OPTION_LETTER = 'text-[0.625rem] leading-none font-medium';
export const QC_OPTION_CONTENT = 'min-w-0 flex-1';
export const QC_OTHER_INPUT = 'h-5 min-w-0 flex-1 bg-transparent px-0 text-sm';
export const QC_CONFIDENCE_ROW = 'flex items-center gap-3 text-sm text-muted-foreground';
export const QC_CONFIDENCE_TRACK = 'relative h-4 min-w-0 flex-1';
export const QC_CONFIDENCE_VALUE = 'w-10 shrink-0 text-right font-mono text-xs tabular-nums';

/** What an answered card knows of the question it answered; its rendered content is cloned. */
export interface QuestionCardContent {
	label: string;
	kind: 'quiz' | 'ask';
	multiSelect: boolean;
	/** Containers whose children are the rendered markdown. */
	question: HTMLElement;
	context: HTMLElement | null;
	options: HTMLElement[];
	optionLetters?: readonly (string | undefined)[];
}

/** A detached stand-in of the pending card's question, options and confidence row, built from
 * the dock's classes, so an answered card measures what its question card did. */
export function questionCardStandIn(
	doc: Document,
	c: QuestionCardContent
): { question: HTMLElement; options: HTMLElement; confidence: HTMLElement | null } {
	const el = (tag: string, className: string, ...children: (Node | string)[]) => {
		const node = doc.createElement(tag);
		node.className = className;
		node.append(...children);
		return node;
	};
	const contents = (live: HTMLElement) =>
		[...live.childNodes].map((n) =>
			n instanceof HTMLElement ? cloneWithImageSizes(n) : n.cloneNode(true)
		);
	const question = el(
		'div',
		'',
		el('div', QC_LABEL, c.label + (c.multiSelect ? ' · select all that apply' : '')),
		el('div', QC_QUESTION, ...contents(c.question))
	);
	if (c.context) question.append(el('div', QC_CONTEXT, ...contents(c.context)));
	const mark = (round: boolean) =>
		el(
			'span',
			cn(QC_OPTION_MARK, round ? 'rounded-full' : 'rounded-sm', 'border-muted-foreground/40')
		);
	const list = el('div', QC_OPTION_LIST);
	for (const [i, option] of c.options.entries()) {
		const icon = mark(!c.multiSelect);
		const letter = c.optionLetters?.[i];
		if (letter) icon.append(el('span', QC_OPTION_LETTER, letter));
		list.append(el('div', QC_OPTION_ROW, icon, el('div', QC_OPTION_CONTENT, ...contents(option))));
	}
	if (c.kind === 'quiz') {
		list.append(
			el('div', cn(QC_OPTION_ROW, 'border-dashed'), mark(true), el('span', '', "I don't know"))
		);
	} else {
		const input = el('input', QC_OTHER_INPUT);
		list.append(
			el(
				'div',
				cn(QC_OPTION_ROW, 'border-dashed'),
				el('span', 'flex items-center gap-2', mark(!c.multiSelect), 'Other…'),
				input
			)
		);
	}
	const confidence =
		c.kind === 'quiz'
			? el(
					'div',
					CONFIDENCE_ROW_PAD,
					el(
						'div',
						QC_CONFIDENCE_ROW,
						el('span', '', 'Confidence'),
						el('div', QC_CONFIDENCE_TRACK),
						el('span', QC_CONFIDENCE_VALUE, '50%')
					)
				)
			: null;
	return { question, options: el('div', '', list), confidence };
}
