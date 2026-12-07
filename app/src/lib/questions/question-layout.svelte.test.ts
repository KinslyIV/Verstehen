import { afterEach, beforeEach, expect, test } from 'vitest';
import '../../routes/layout.css';
import { render } from 'vitest-browser-svelte';
import { page, userEvent } from 'vitest/browser';
import AnsweredCard from './answered-card.svelte';
import QuestionDock from './question-dock.svelte';
import { buildAnswer } from './question-core.js';
import { parseQuestionInput } from './question-input.js';
import { questionCardStandIn } from './question-card.js';
import {
	createQuestionProbe,
	questionContentFingerprint,
	type QuestionLayout
} from './question-layout.js';
import type { QuestionLayoutRequest } from './question-layout.svelte.js';
import { adaptiveQuestionLayout } from '#lib/layout/adaptive-question-layout.svelte.js';

const longQuestion = 'Consider the following long question text. '.repeat(40);
const input = {
	question: longQuestion,
	options: [
		{ label: 'Two', value: 'two' },
		{ label: 'Three', value: 'three' }
	],
	correctAnswer: 'two',
	explanation: 'Because.'
};
const request: QuestionLayoutRequest = { available: 1200, base: 718, floor: 368, key: 'font' };

let probes = 0;
let probeWatch: MutationObserver;
beforeEach(() => {
	probes = 0;
	probeWatch = new MutationObserver((records) => {
		for (const record of records) {
			for (const node of record.addedNodes) {
				if (node instanceof HTMLElement && node.hasAttribute('data-question-layout-probe'))
					probes++;
			}
		}
	});
	probeWatch.observe(document.body, { childList: true, subtree: true });
});
afterEach(() => {
	probeWatch.disconnect();
	adaptiveQuestionLayout.set(true);
});

function dockProps(
	layoutId: string,
	layoutRequest: QuestionLayoutRequest | null,
	layouts: (QuestionLayout | null)[] = [],
	tool: 'probe' | 'ask_user_question' = 'probe'
) {
	return {
		question: parseQuestionInput(
			tool,
			tool === 'probe' ? input : { question: longQuestion, options: input.options }
		)!,
		expanded: true,
		busy: false,
		modelMenuOpen: false,
		onexpand: () => {},
		onstop: () => {},
		onsubmit: () => {},
		layoutId,
		layoutRequest,
		onlayout: (layout: QuestionLayout | null) => layouts.push(layout)
	};
}
const frame = () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
/** Waits for fonts, then a few frames: the solver defers until content settles. */
async function settle() {
	await document.fonts.ready;
	await frame();
	await frame();
	await new Promise<void>((resolve) => setTimeout(resolve, 30));
}
const dockOf = (screen: { container: HTMLElement }) =>
	screen.container.querySelector<HTMLElement>('[data-testid="question-dock"]')!;

test('adaptation_off_keeps_the_stacked_card_and_measures_nothing', async () => {
	const layouts: (QuestionLayout | null)[] = [];
	const screen = await render(QuestionDock, dockProps('off-q', null, layouts));
	await settle();
	const dock = dockOf(screen);
	await expect.poll(() => dock.dataset.questionLayout).toBe('stacked');
	expect(dock.querySelector('[data-testid="question-columns"]')).toBeNull();
	const area = dock.querySelector('[data-dock-scroll-area]')!;
	expect(area.querySelector('[data-question-part]')).not.toBeNull();
	expect(area.querySelector('[data-question-options]')).not.toBeNull();
	expect(area.querySelector('[data-question-confidence]')).not.toBeNull();
	expect(probes).toBe(0);
	expect(layouts.every((layout) => layout === null)).toBe(true);
});

test('a_long_question_goes_to_columns_with_confidence_scrolling_with_the_options_and_thinking_below', async () => {
	const layouts: (QuestionLayout | null)[] = [];
	const screen = await render(QuestionDock, dockProps('columns-q', request, layouts));
	await settle();
	const dock = dockOf(screen);
	await expect.poll(() => dock.dataset.questionLayout).toBe('columns');
	expect(layouts.at(-1)?.kind).toBe('columns');
	const grid = dock.querySelector<HTMLElement>('[data-testid="question-columns"]')!;
	const [left, right] = [...grid.children] as HTMLElement[];
	expect(left!.querySelector('[data-question-part]')).not.toBeNull();
	expect(left!.querySelector('[data-question-options]')).toBeNull();
	const scroller = right!.querySelector<HTMLElement>('[data-dock-scroll-area]')!;
	expect(scroller.querySelector('[data-question-options]')).not.toBeNull();
	expect(scroller.querySelector('[data-question-confidence]')).not.toBeNull();
	expect(grid.querySelector('textarea')).toBeNull();
	expect(dock.querySelector('textarea[aria-label="Your thinking"]')).not.toBeNull();
	expect(dock.querySelector('[data-question-layout-probe]')).toBeNull();
	const host = dock.querySelector<HTMLElement>('[data-question-layout-host]')!;
	expect(host.style.contain).toBe('strict');
	expect(host.childElementCount).toBe(0);
});

test('selection_and_typing_never_measure_and_a_width_change_decides_from_the_saved_numbers', async () => {
	const layouts: (QuestionLayout | null)[] = [];
	const screen = await render(QuestionDock, dockProps('arith-q', request, layouts));
	await settle();
	const dock = dockOf(screen);
	await expect.poll(() => dock.dataset.questionLayout).toBe('columns');
	const measuredOnce = probes;
	expect(measuredOnce).toBeGreaterThan(0);
	await screen.getByRole('radio', { name: /Two/ }).click();
	await screen.getByRole('textbox', { name: 'Your thinking' }).fill('typing a thought');
	await settle();
	expect(probes).toBe(measuredOnce);
	await screen.rerender(dockProps('arith-q', { ...request, available: 1190 }, layouts));
	await screen.rerender(dockProps('arith-q', { ...request, available: 700 }, layouts));
	await settle();
	await expect.poll(() => dock.dataset.questionLayout).toBe('stacked');
	expect(layouts.at(-1)?.kind).toBe('stacked');
	await screen.rerender(dockProps('arith-q', { ...request, available: 1100 }, layouts));
	await settle();
	await expect.poll(() => dock.dataset.questionLayout).toBe('columns');
	expect(probes).toBe(measuredOnce);
	await screen.rerender(dockProps('arith-q', null, layouts));
	await settle();
	expect(layouts.at(-1)).toBeNull();
	await expect.poll(() => dock.dataset.questionLayout).toBe('stacked');
});

test('crossing_the_threshold_keeps_the_same_nodes_both_ways_so_focus_and_the_caret_survive', async () => {
	const screen = await render(QuestionDock, dockProps('identity-q', request));
	await settle();
	const dock = dockOf(screen);
	await expect.poll(() => dock.dataset.questionLayout).toBe('columns');
	const pick = () => ({
		radio: dock.querySelector('[role="radio"]'),
		question: dock.querySelector('[data-question-part]'),
		options: dock.querySelector('[data-question-options]'),
		slider: dock.querySelector('[data-testid="confidence-slider"]'),
		thinking: dock.querySelector('textarea[aria-label="Your thinking"]')
	});
	const wide = pick();
	for (const [key, node] of Object.entries(wide)) expect(node, key).not.toBeNull();
	const thinking = wide.thinking as HTMLTextAreaElement;
	thinking.focus();
	thinking.value = 'hello';
	thinking.setSelectionRange(2, 3);
	await screen.rerender(dockProps('identity-q', { ...request, available: 700 }));
	await settle();
	await expect.poll(() => dock.dataset.questionLayout).toBe('stacked');
	expect(pick()).toEqual(wide);
	for (const [key, node] of Object.entries(pick()))
		expect(node, key).toBe(wide[key as keyof typeof wide]);
	expect(document.activeElement).toBe(thinking);
	expect([thinking.selectionStart, thinking.selectionEnd]).toEqual([2, 3]);
	await screen.rerender(dockProps('identity-q', { ...request, available: 1100 }));
	await settle();
	await expect.poll(() => dock.dataset.questionLayout).toBe('columns');
	for (const [key, node] of Object.entries(pick()))
		expect(node, key).toBe(wide[key as keyof typeof wide]);
	await screen.rerender(dockProps('identity-q', { ...request, available: 700 }));
	await settle();
	expect(dock.querySelectorAll('[data-dock-scroll-area]')).toHaveLength(1);
});

test('a_remounted_question_reuses_its_solved_layout_without_measuring', async () => {
	const first: (QuestionLayout | null)[] = [];
	const a = await render(QuestionDock, dockProps('reuse-q', request, first));
	await settle();
	await a.unmount();
	const before = probes;
	const again: (QuestionLayout | null)[] = [];
	const b = await render(QuestionDock, dockProps('reuse-q', request, again));
	await settle();
	expect(probes).toBe(before);
	await expect.poll(() => dockOf(b).dataset.questionLayout).toBe('columns');
	expect(again.findLast((layout) => layout !== null)).toEqual(first.findLast((l) => l !== null));
});

test('an_other_draft_is_never_measured_so_typing_it_does_not_change_the_content_fingerprint', async () => {
	const screen = await render(QuestionDock, dockProps('other-q', request, [], 'ask_user_question'));
	await settle();
	const dock = dockOf(screen);
	await expect.poll(() => dock.dataset.questionLayout).toBe('columns');
	const parts = () => ({
		question: dock.querySelector<HTMLElement>('[data-question-part]')!,
		options: dock.querySelector<HTMLElement>('[data-question-options]')!
	});
	const before = questionContentFingerprint(parts());
	const measuredOnce = probes;
	const field = screen.getByRole('textbox', { name: 'Type your own answer' });
	await field.fill('A long draft with `code` and more words');
	await userEvent.keyboard('{Escape}');
	expect(questionContentFingerprint(parts())).toBe(before);
	await screen.rerender(
		dockProps('other-q', { ...request, available: 700 }, [], 'ask_user_question')
	);
	await settle();
	await expect.poll(() => dock.dataset.questionLayout).toBe('stacked');
	await screen.rerender(
		dockProps('other-q', { ...request, available: 1100 }, [], 'ask_user_question')
	);
	await settle();
	await expect.poll(() => dock.dataset.questionLayout).toBe('columns');
	expect(probes).toBe(measuredOnce);
	expect(dock.querySelector('input[aria-label="Type your own answer"]')).toBe(field.element());
});

test('a_font_that_finishes_loading_after_solving_measures_again_once', async () => {
	const screen = await render(QuestionDock, dockProps('font-q', request));
	await settle();
	await expect.poll(() => dockOf(screen).dataset.questionLayout).toBe('columns');
	const measuredOnce = probes;
	await screen.rerender(dockProps('font-q', { ...request, key: 'other-font' }));
	await settle();
	expect(probes).toBeGreaterThan(measuredOnce);
	const afterFont = probes;
	await screen.rerender(dockProps('font-q', { ...request, key: 'other-font', available: 1150 }));
	await settle();
	expect(probes).toBe(afterFont);
});

const answeredSource = () => parseQuestionInput('probe', input)!;
async function answered(cacheId: string | undefined, width = 1200) {
	const source = answeredSource();
	const screen = await render(AnsweredCard, {
		source,
		cacheId,
		answer: buildAnswer(source, { values: ['two'], confidence: 70, thinking: 'Because.' })
	});
	const card = screen.container.querySelector<HTMLElement>('[data-testid="answered-card"]')!;
	card.style.width = `${width}px`;
	return { screen, card };
}

test('an_answered_card_uses_the_question_cards_columns_at_full_width_and_keeps_thinking_below', async () => {
	const { card } = await answered('answered-columns-q');
	await settle();
	await settle();
	await expect.poll(() => card.dataset.questionLayout).toBe('columns');
	const grid = card.querySelector<HTMLElement>(':scope > .grid')!;
	expect(grid.style.gridTemplateColumns).toMatch(/minmax\(0(px)?, 1fr\) calc\(\d+px - 1\.75rem\)/);
	const [questionColumn, answers] = [...grid.children] as HTMLElement[];
	expect(questionColumn!.textContent).toContain('Consider the following');
	expect(answers!.querySelector('[data-testid="answered-confidence"]')).not.toBeNull();
	expect(grid.contains(card.querySelector('details'))).toBe(false);
	expect(document.querySelector('[data-question-layout-probe]')).toBeNull();
});

test('an_answered_card_without_adaptation_or_a_cache_identity_stays_stacked_and_measures_nothing', async () => {
	adaptiveQuestionLayout.set(false);
	const off = await answered('answered-off-q');
	await settle();
	await expect.poll(() => off.card.dataset.questionLayout).toBe('stacked');
	expect(off.card.querySelector(':scope > .grid')).toBeNull();
	await off.screen.unmount();
	adaptiveQuestionLayout.set(true);
	const anonymous = await answered(undefined);
	await settle();
	await expect.poll(() => anonymous.card.dataset.questionLayout).toBe('stacked');
	expect(probes).toBe(0);
});

test('a_remounted_answered_card_reuses_its_solved_layout', async () => {
	const first = await answered('answered-reuse-q');
	await settle();
	await settle();
	await expect.poll(() => first.card.dataset.questionLayout).toBe('columns');
	await first.screen.unmount();
	const before = probes;
	const again = await answered('answered-reuse-q');
	await settle();
	await settle();
	await expect.poll(() => again.card.dataset.questionLayout).toBe('columns');
	expect(probes).toBe(before);
});

test('the_stand_in_mirrors_the_pending_card_options_i_dont_know_and_confidence', () => {
	const live = (html: string) => {
		const node = document.createElement('div');
		node.innerHTML = html;
		return node;
	};
	const quiz = questionCardStandIn(document, {
		label: 'Prediction',
		kind: 'quiz',
		multiSelect: false,
		question: live('<p>Q</p>'),
		context: null,
		options: [live('<p>A</p>'), live('<p>B</p>')]
	});
	expect(quiz.question.textContent).toBe('PredictionQ');
	const rows = quiz.options.firstElementChild!.children;
	expect(rows).toHaveLength(3);
	expect(rows[2]!.className).toContain('border-dashed');
	expect(quiz.confidence?.textContent).toContain('Confidence');
	const ask = questionCardStandIn(document, {
		label: 'Question',
		kind: 'ask',
		multiSelect: true,
		question: live('<p>Q</p>'),
		context: live('<p>ctx</p>'),
		options: [live('<p>A</p>')]
	});
	expect(ask.question.textContent).toBe('Question · select all that applyQctx');
	expect(ask.options.firstElementChild!.children).toHaveLength(2);
	expect(ask.confidence).toBeNull();
});

const diagram = [
	'```mermaid',
	'graph LR',
	'  A[Observe the first thing] --> B[Explain what happened]',
	'  B --> C[Practice it a few times] --> D[Check the result]',
	'```'
].join('\n');

/** Renders a dock whose question or first option holds a Pele diagram; returns its column constraints. */
async function diagramColumns(where: 'question' | 'option') {
	const options = [
		{ label: where === 'option' ? diagram : 'Two', value: 'two' },
		{ label: 'Three', value: 'three' }
	];
	const question = parseQuestionInput('probe', {
		...input,
		question: where === 'question' ? `${longQuestion}\n\n${diagram}` : longQuestion,
		options
	})!;
	const screen = await render(QuestionDock, { ...dockProps('diagram-q', null), question });
	const dock = dockOf(screen);
	await expect
		.poll(() => dock.querySelector('[data-testid="md-mermaid"] .diagram > svg'), { timeout: 15000 })
		.not.toBeNull();
	const svg = dock.querySelector<SVGSVGElement>('[data-testid="md-mermaid"] .diagram > svg')!;
	const probe = createQuestionProbe({
		root: dock,
		question: dock.querySelector<HTMLElement>('[data-question-part]')!,
		options: dock.querySelector<HTMLElement>('[data-question-options]')!,
		confidence: null
	});
	try {
		probe.toColumns();
		const column = where === 'question' ? probe.question : probe.answer!;
		return { natural: svg.viewBox.baseVal.width, spec: probe.column(column, 368) };
	} finally {
		probe.dispose();
	}
}

test('a_question_diagrams_preferred_width_includes_its_panel_border_and_padding_and_the_columns_padding', async () => {
	const { natural, spec } = await diagramColumns('question');
	expect(natural).toBeGreaterThan(340);
	const panel = 2 * (1 + 12);
	const columnPadding = 16 + 12;
	expect(spec.preferredMin).toBe(Math.ceil(natural + panel + columnPadding));
});

test('an_option_diagrams_preferred_width_includes_the_rows_padding_gap_and_mark_and_the_answer_padding', async () => {
	const { natural, spec } = await diagramColumns('option');
	const panel = 2 * (1 + 12);
	const row = 2 * (1 + 12) + 16 + 12;
	const answerPadding = 12 + 16;
	expect(spec.preferredMin).toBe(Math.ceil(natural + panel + row + answerPadding));
});

/** Counts the observers created and disconnected while `run` executes. */
async function countingObservers(run: () => Promise<void>) {
	const Original = globalThis.ResizeObserver;
	let created = 0;
	let disconnected = 0;
	globalThis.ResizeObserver = class extends Original {
		constructor(callback: ResizeObserverCallback) {
			super(callback);
			created++;
		}
		disconnect() {
			disconnected++;
			super.disconnect();
		}
	};
	try {
		await run();
	} finally {
		globalThis.ResizeObserver = Original;
	}
	return { created, disconnected };
}

test('a_width_change_does_not_reconnect_the_docks_late_content_observers', async () => {
	const props = dockProps('observers-q', request);
	const screen = await render(QuestionDock, props);
	await settle();
	await expect.poll(() => dockOf(screen).dataset.questionLayout).toBe('columns');
	const counts = await countingObservers(async () => {
		await screen.rerender({ ...props, layoutRequest: { ...request, available: 1190 } });
		await screen.rerender({ ...props, layoutRequest: { ...request, available: 1150 } });
		await settle();
	});
	expect(counts).toEqual({ created: 0, disconnected: 0 });
});

test('a_width_change_does_not_reconnect_an_answered_cards_late_content_observers', async () => {
	const { card } = await answered('answered-observers-q', 1200);
	await settle();
	await settle();
	await expect.poll(() => card.dataset.questionLayout).toBe('columns');
	const counts = await countingObservers(async () => {
		card.style.width = '1180px';
		await settle();
		card.style.width = '1150px';
		await settle();
	});
	expect(counts).toEqual({ created: 0, disconnected: 0 });
});

test('an_answered_card_on_a_phone_runs_no_probes', async () => {
	await page.viewport(400, 800);
	try {
		const { card } = await answered('answered-phone-q', 360);
		await settle();
		await settle();
		await expect.poll(() => card.dataset.questionLayout).toBe('stacked');
		expect(probes).toBe(0);
	} finally {
		await page.viewport(1280, 800);
	}
});

test('a_wide_diagram_in_a_stacked_question_widens_the_card_up_to_the_budget', async () => {
	const wideDiagram = [
		'```mermaid',
		'graph LR',
		'  A[Observe the first thing carefully] --> B[Explain what happened in detail]',
		'  B --> C[Practice it several times] --> D[Check the final result]',
		'```'
	].join('\n');
	const question = parseQuestionInput('recall', {
		question: `Trace this pipeline:\n\n${wideDiagram}`,
		correctAnswer: 'A through D.'
	})!;
	const layouts: (QuestionLayout | null)[] = [];
	const screen = await render(QuestionDock, {
		...dockProps('stacked-diagram-q', request, layouts),
		question
	});
	const dock = dockOf(screen);
	await expect
		.poll(() => dock.querySelector('[data-testid="md-mermaid"] .diagram > svg'), { timeout: 15000 })
		.not.toBeNull();
	const svg = dock.querySelector<SVGSVGElement>('[data-testid="md-mermaid"] .diagram > svg')!;
	expect(svg.viewBox.baseVal.width).toBeGreaterThan(request.base);
	await expect.poll(() => layouts.at(-1)?.width ?? 0).toBeGreaterThan(request.base);
	expect(layouts.at(-1)?.kind).toBe('stacked');
	expect(layouts.at(-1)?.width).toBeLessThanOrEqual(request.available);
});

test('an_answered_card_measures_its_stand_in_at_the_pending_docks_base_text_size', async () => {
	const { card } = await answered('answered-base-font-q', 1200);
	await settle();
	await settle();
	await expect.poll(() => card.dataset.questionLayout).toBe('columns');
	const host = card.querySelector<HTMLElement>('[data-question-layout-host]')!;
	expect(getComputedStyle(card).fontSize).toBe('14px');
	expect(getComputedStyle(host).fontSize).toBe('16px');
});
