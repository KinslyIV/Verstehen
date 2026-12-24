import { afterEach, expect, test } from 'vitest';
import '../../routes/layout.css';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import AnsweredCard from './answered-card.svelte';
import QuestionDock from './question-dock.svelte';
import { buildAnswer } from './question-core.js';
import { parseQuestionInput } from './question-input.js';
import { WIDE_DOCK_REM } from './question-layout.svelte.js';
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

const hosts: HTMLElement[] = [];
afterEach(() => {
	adaptiveQuestionLayout.set(true);
	for (const host of hosts.splice(0)) host.remove();
});

/** A transcript column of `width` px around the dock, widening it as session-thread does. */
function column(width: number) {
	const host = document.createElement('div');
	host.style.width = `${width}px`;
	document.body.append(host);
	hosts.push(host);
	const widens: boolean[] = [];
	const onwiden = (wide: boolean) => {
		widens.push(wide);
		if (wide) host.style.setProperty('--verstehen-dock-max', `${WIDE_DOCK_REM}rem`);
		else host.style.removeProperty('--verstehen-dock-max');
	};
	return { host, widens, onwiden };
}

function dockProps(
	layoutId: string,
	onwiden: (wide: boolean) => void,
	{ adaptive = true, question = longQuestion, expanded = true } = {}
) {
	return {
		question: parseQuestionInput('probe', { ...input, question })!,
		expanded,
		busy: false,
		modelMenuOpen: false,
		onexpand: () => {},
		onstop: () => {},
		onsubmit: () => {},
		layoutId,
		adaptive,
		onwiden
	};
}

async function dockIn(width: number, layoutId: string, options = {}) {
	const lane = column(width);
	const screen = await render(QuestionDock, {
		target: lane.host,
		props: dockProps(layoutId, lane.onwiden, options)
	});
	const dock = screen.container.querySelector<HTMLElement>('[data-testid="question-dock"]')!;
	return { ...lane, screen, dock };
}

test('shortening_a_new_two_column_dock_keeps_the_scrolled_paragraph_visible', async () => {
	const { host, onwiden } = column(1000);
	const question = Array.from(
		{ length: 14 },
		(_, i) => `Paragraph ${i + 1}. ${longQuestion.slice(0, 200)}`
	).join('\n\n');
	const props = dockProps('short-columns', onwiden, { question });
	const screen = await render(QuestionDock, {
		target: host,
		props: { ...props, columnHeight: 420 }
	});
	await expect
		.poll(() => host.querySelector('[data-question-layout]')?.getAttribute('data-question-layout'))
		.toBe('columns');
	const paragraph = screen.getByText(/Paragraph 8\./).element();
	const area = paragraph.closest<HTMLElement>('[data-dock-scroll-area]')!;
	const frame = host.querySelector<HTMLElement>('[data-dock-viewport]')!;
	area.scrollTop += paragraph.getBoundingClientRect().top - area.getBoundingClientRect().top;
	expect(area.scrollTop).toBeGreaterThan(0);
	await screen.rerender({ ...props, columnHeight: 200 });
	await expect.poll(() => frame.style.overflowY).toBe('auto');
	await expect
		.poll(() => {
			const p = paragraph.getBoundingClientRect();
			const box = frame.getBoundingClientRect();
			return p.top < box.bottom && p.bottom > box.top;
		})
		.toBe(true);
});

test('adaptation_off_keeps_the_stacked_card_at_the_default_width', async () => {
	const { dock, widens } = await dockIn(1200, 'off-q', { adaptive: false });
	await expect.poll(() => dock.getBoundingClientRect().width).toBe(720);
	expect(dock.dataset.questionLayout).toBe('stacked');
	const area = dock.querySelector('[data-dock-scroll-area]')!;
	expect(area.querySelector('[data-question-part]')).not.toBeNull();
	expect(area.querySelector('[data-question-options]')).not.toBeNull();
	expect(area.querySelector('[data-question-confidence]')).not.toBeNull();
	expect(widens.every((wide) => !wide)).toBe(true);
});

test('a_short_question_stays_stacked_and_never_widens_the_dock', async () => {
	const { dock, widens } = await dockIn(1200, 'short-q', { question: 'Which number is even?' });
	await expect.poll(() => dock.getBoundingClientRect().width).toBe(720);
	expect(dock.dataset.questionLayout).toBe('stacked');
	expect(widens.every((wide) => !wide)).toBe(true);
});

test('a_tall_question_widens_the_dock_into_columns_with_confidence_beside_and_thinking_below', async () => {
	const { dock, widens, screen } = await dockIn(1200, 'columns-q');
	await expect.poll(() => dock.dataset.questionLayout).toBe('columns');
	expect(widens.at(-1)).toBe(true);
	expect(dock.getBoundingClientRect().width).toBeGreaterThan(1000);
	const grid = dock.querySelector<HTMLElement>('[data-testid="question-columns"]')!;
	const [left, right] = [...grid.children] as HTMLElement[];
	expect(left!.querySelector('[data-question-part]')).not.toBeNull();
	expect(left!.querySelector('[data-question-options]')).toBeNull();
	expect(right!.getBoundingClientRect().width).toBeLessThan(left!.getBoundingClientRect().width);
	const scroller = right!.querySelector<HTMLElement>('[data-dock-scroll-area]')!;
	expect(scroller.querySelector('[data-question-options]')).not.toBeNull();
	expect(scroller.querySelector('[data-question-confidence]')).not.toBeNull();
	expect(grid.querySelector('[role="textbox"]')).toBeNull();
	await expect.element(screen.getByRole('textbox', { name: 'Your thinking' })).toBeInTheDocument();
});

test('selecting_and_typing_keep_the_columns_and_the_width', async () => {
	const { dock, screen } = await dockIn(1200, 'typing-q');
	await expect.poll(() => dock.dataset.questionLayout).toBe('columns');
	// 72rem less the dock's 1.5rem side padding.
	await expect.poll(() => dock.getBoundingClientRect().width).toBe(1104);
	await screen.getByRole('radio', { name: /Two/ }).click();
	await screen.getByRole('textbox', { name: 'Your thinking' }).fill('typing a thought');
	expect(dock.dataset.questionLayout).toBe('columns');
	expect(dock.getBoundingClientRect().width).toBe(1104);
});

test('narrowing_below_two_columns_stacks_the_same_nodes_so_focus_and_the_caret_survive', async () => {
	const { dock, host, screen } = await dockIn(1200, 'identity-q');
	await expect.poll(() => dock.dataset.questionLayout).toBe('columns');
	await screen.getByRole('textbox', { name: 'Your thinking' }).fill('hello');
	const pick = () => ({
		radio: dock.querySelector('[role="radio"]'),
		question: dock.querySelector('[data-question-part]'),
		options: dock.querySelector('[data-question-options]'),
		slider: dock.querySelector('[data-testid="confidence-slider"]'),
		thinking: dock.querySelector('[role="textbox"][aria-label="Your thinking"]')
	});
	const wide = pick();
	for (const [key, node] of Object.entries(wide)) expect(node, key).not.toBeNull();
	const thinking = wide.thinking as HTMLElement;
	const text = thinking.querySelector('p')!.firstChild!;
	thinking.focus();
	document.getSelection()!.setBaseAndExtent(text, 2, text, 3);
	host.style.width = '700px';
	await expect.poll(() => dock.dataset.questionLayout).toBe('stacked');
	expect(pick()).toEqual(wide);
	expect(document.activeElement).toBe(thinking);
	const selection = document.getSelection()!;
	expect([selection.anchorNode, selection.anchorOffset, selection.focusOffset]).toEqual([
		text,
		2,
		3
	]);
	expect(dock.querySelectorAll('[data-dock-scroll-area]')).toHaveLength(1);
	host.style.width = '1200px';
	await expect.poll(() => dock.dataset.questionLayout).toBe('columns');
	expect(pick()).toEqual(wide);
});

test('a_remounted_tall_question_widens_at_once', async () => {
	const first = await dockIn(1200, 'reuse-q');
	await expect.poll(() => first.dock.dataset.questionLayout).toBe('columns');
	await first.screen.unmount();
	expect(first.widens.at(-1)).toBe(false);
	const again = await dockIn(1200, 'reuse-q');
	expect(again.widens.find((wide) => wide)).toBe(true);
	expect(again.widens.indexOf(true)).toBe(0);
	await expect.poll(() => again.dock.dataset.questionLayout).toBe('columns');
});

test('a_folded_dock_does_not_widen', async () => {
	const { widens } = await dockIn(1200, 'folded-q', { expanded: false });
	expect(widens.every((wide) => !wide)).toBe(true);
});

const answeredSource = (question = longQuestion) =>
	parseQuestionInput('probe', { ...input, question })!;
async function answered(cacheId: string | undefined, width = 1200, question?: string) {
	const source = answeredSource(question);
	const screen = await render(AnsweredCard, {
		source,
		cacheId,
		answer: buildAnswer(source, { values: ['two'], confidence: 70, thinking: 'Because.' })
	});
	const card = screen.container.querySelector<HTMLElement>('[data-testid="answered-card"]')!;
	card.style.width = `${width}px`;
	return { screen, card };
}

test('a_distant_answer_waits_to_measure_until_the_learner_scrolls_near_it', async () => {
	const { host } = column(1200);
	host.dataset.slot = 'message-scroller-viewport';
	host.style.cssText = 'width:1200px;height:400px;overflow:auto';
	const spacer = document.createElement('div');
	spacer.style.height = '4000px';
	host.append(spacer);
	const source = answeredSource();
	const screen = await render(AnsweredCard, {
		target: host,
		props: {
			source,
			cacheId: 'distant-answer',
			answer: buildAnswer(source, { values: ['two'], confidence: 70 })
		}
	});
	const card = screen.container.querySelector<HTMLElement>('[data-testid="answered-card"]')!;
	await new Promise<void>((resolve) =>
		requestAnimationFrame(() => requestAnimationFrame(() => resolve()))
	);
	expect(card.dataset.questionLayout).toBe('stacked');
	host.scrollTop = spacer.offsetHeight;
	await expect.poll(() => card.dataset.questionLayout).toBe('columns');
});

test('a_tall_answered_card_goes_to_columns_at_full_width_and_keeps_thinking_below', async () => {
	const { card } = await answered('answered-columns-q');
	await expect.poll(() => card.dataset.questionLayout).toBe('columns');
	const grid = card.querySelector<HTMLElement>(':scope > .grid')!;
	const [questionColumn, answers] = [...grid.children] as HTMLElement[];
	expect(questionColumn!.textContent).toContain('Consider the following');
	expect(answers!.querySelector('[data-testid="answered-confidence"]')).not.toBeNull();
	expect(grid.contains(card.querySelector('details'))).toBe(false);
	card.style.width = '600px';
	await expect.poll(() => card.dataset.questionLayout).toBe('stacked');
});

test('an_answered_card_stays_stacked_when_short_off_without_identity_or_on_a_phone', async () => {
	const short = await answered('answered-short-q', 1200, 'Which number is even?');
	await expect.poll(() => short.card.querySelector('[data-answered-option-label]')).not.toBeNull();
	expect(short.card.dataset.questionLayout).toBe('stacked');
	await short.screen.unmount();
	adaptiveQuestionLayout.set(false);
	const off = await answered('answered-off-q');
	expect(off.card.dataset.questionLayout).toBe('stacked');
	expect(off.card.querySelector(':scope > .grid')).toBeNull();
	await off.screen.unmount();
	adaptiveQuestionLayout.set(true);
	const anonymous = await answered(undefined);
	expect(anonymous.card.dataset.questionLayout).toBe('stacked');
	await anonymous.screen.unmount();
	await page.viewport(400, 800);
	try {
		const phone = await answered('answered-phone-q', 1200);
		await new Promise((resolve) => setTimeout(resolve, 50));
		expect(phone.card.dataset.questionLayout).toBe('stacked');
	} finally {
		await page.viewport(1280, 800);
	}
});
