import { afterEach, expect, test } from 'vitest';
import '../../routes/layout.css';
import { render } from 'vitest-browser-svelte';
import PracticeDock from '#lib/practice/practice-dock.svelte';
import QuestionDock from './question-dock.svelte';
import { parseQuestionInput } from './question-input.js';
import { probeArguments } from './question-fixtures.js';
import {
	minContentHeight,
	naturalRegionHeight,
	regionChrome,
	syncDockHeight
} from './dock-height.js';

afterEach(() => document.body.replaceChildren());

function el(style: string, attrs: Record<string, string> = {}, text = '') {
	const node = document.createElement('div');
	node.setAttribute('style', style);
	for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
	node.textContent = text;
	document.body.append(node);
	return node;
}

test('three_lines_are_measured_from_the_regions_reading_text', () => {
	const region = el('');
	const prose = document.createElement('div');
	prose.className = 'markdown';
	prose.setAttribute('style', 'font:16px/24px sans-serif');
	region.append(prose);
	expect(minContentHeight(region)).toBe(72);
	prose.style.lineHeight = 'normal';
	prose.style.fontSize = '20px';
	prose.style.lineHeight = '';
	prose.setAttribute('style', 'font-size:20px;line-height:normal');
	expect(minContentHeight(region)).toBeGreaterThan(0);
});

test('two_column_chrome_is_the_costliest_columns_padding_and_pinned_rows_not_the_rows_zero_padding', () => {
	const region = el('', { 'data-dock-height-region': '' });
	const left = el('padding-top:12px', { 'data-dock-scroll-area': '' });
	const frame = el('');
	const scroller = el('padding-top:12px', { 'data-dock-scroll-area': '' });
	const pinned = el('height:37.5px');
	frame.append(scroller, pinned);
	region.append(left, frame);
	expect(regionChrome(region)).toBe(12 + 37.5);
	pinned.remove();
	expect(regionChrome(region)).toBe(12);
	expect(regionChrome(left)).toBe(12);
});

test('a_capped_scroll_areas_hidden_overflow_is_added_back_to_the_regions_natural_height', () => {
	const area = el('height:100px;overflow-y:auto', { 'data-dock-scroll-area': '' });
	area.append(el('height:400px'));
	expect(naturalRegionHeight(area, 100)).toBe(400);
});

function fixture(viewportCap?: string) {
	const block = el('position:relative');
	const viewport = document.createElement('div');
	const body = document.createElement('div');
	const card = document.createElement('div');
	card.setAttribute('style', 'border:1px solid');
	const area = el(
		'box-sizing:border-box;padding:6px 0 6px;overflow-y:auto;max-height:var(--dock-max-h,42dvh)',
		{
			'data-dock-scroll-area': ''
		}
	);
	area.append(el('height:600px'));
	card.append(area, el('height:80px'));
	body.append(el('height:50px'), card);
	viewport.append(body);
	if (viewportCap) viewport.style.setProperty('--dock-max-h', viewportCap);
	block.append(viewport, el('height:40px'));
	return { block, viewport, body, card, area };
}

test('the_scroll_area_is_capped_to_the_space_left_after_the_fixed_controls', () => {
	const parts = fixture();
	const budget = syncDockHeight(parts, 700, true);
	expect(budget.scrollWholeContent).toBe(false);
	const outside =
		parts.block.getBoundingClientRect().height - parts.viewport.getBoundingClientRect().height;
	expect(outside).toBe(40);
	expect(parts.viewport.style.overflowY).toBe('visible');
	const cap = parseFloat(parts.viewport.style.getPropertyValue('--dock-max-h'));
	expect(cap).toBeGreaterThan(0);
	expect(parts.card.getBoundingClientRect().height + 50 + 40).toBeLessThanOrEqual(700 - 32 + 1);
});

test('a_short_window_uncaps_the_area_and_scrolls_the_whole_card_then_restores_the_cap_on_growth', () => {
	const parts = fixture();
	expect(syncDockHeight(parts, 250, true).scrollWholeContent).toBe(true);
	expect(parts.viewport.style.getPropertyValue('--dock-max-h')).toBe('none');
	expect(parts.viewport.style.overflowY).toBe('auto');
	expect(parts.viewport.style.maxHeight).toBe(`${250 - 32 - 40}px`);
	expect(parts.viewport.style.getPropertyValue('--dock-overscroll')).toBe('auto');
	expect(syncDockHeight(parts, 700, true).scrollWholeContent).toBe(false);
	expect(parts.viewport.style.getPropertyValue('--dock-overscroll')).toBe('');
	expect(parts.viewport.style.overflowY).toBe('visible');
	expect(parts.viewport.style.getPropertyValue('--dock-max-h')).toMatch(/px$/);
});

test('syncing_again_with_unchanged_dimensions_decides_the_same', () => {
	const parts = fixture();
	expect(syncDockHeight(parts, 500, true)).toEqual(syncDockHeight(parts, 500, true));
});

test('a_collapsed_dock_sets_no_cap_variable', () => {
	const parts = fixture();
	parts.card.hidden = true;
	syncDockHeight(parts, 700, false);
	expect(parts.viewport.style.getPropertyValue('--dock-max-h')).toBe('');
});

test('a_dock_in_a_short_transcript_scrolls_its_whole_card_with_the_thinking_field_reachable', async () => {
	const long = 'A long question text for the dock. '.repeat(80);
	const screen = await render(QuestionDock, {
		question: parseQuestionInput('probe', { ...probeArguments, question: long })!,
		expanded: true,
		busy: false,
		modelMenuOpen: false,
		onexpand: () => {},
		onstop: () => {},
		onsubmit: () => {},
		columnHeight: 200
	});
	const viewport = screen.container.querySelector<HTMLElement>('[data-dock-viewport]')!;
	await expect.poll(() => viewport.style.overflowY).toBe('auto');
	expect(viewport.getBoundingClientRect().height).toBeLessThanOrEqual(200 - 32 + 1);
	const thinking = screen.getByRole('textbox', { name: 'Your thinking' }).element();
	viewport.scrollTop = viewport.scrollHeight;
	const view = viewport.getBoundingClientRect();
	expect(thinking.getBoundingClientRect().bottom).toBeLessThanOrEqual(view.bottom + 1);
	await screen.rerender({
		question: parseQuestionInput('probe', { ...probeArguments, question: long })!,
		expanded: true,
		busy: false,
		modelMenuOpen: false,
		onexpand: () => {},
		onstop: () => {},
		onsubmit: () => {},
		columnHeight: 900
	});
	await expect.poll(() => viewport.style.overflowY).toBe('visible');
});

test('shortening_to_whole_card_scroll_keeps_the_reading_position_and_focused_thinking_field', async () => {
	const paragraphs = Array.from(
		{ length: 14 },
		(_, i) =>
			`Paragraph ${i + 1}. The company records every delivery in a ledger for the morning route.`
	).join('\n\n');
	const question = parseQuestionInput('probe', { ...probeArguments, question: paragraphs })!;
	const baseProps = {
		question,
		expanded: true,
		busy: false,
		modelMenuOpen: false,
		onexpand: () => {},
		onstop: () => {},
		onsubmit: () => {}
	};
	const screen = await render(QuestionDock, { ...baseProps, columnHeight: 520 });
	const viewport = screen.container.querySelector<HTMLElement>('[data-dock-viewport]')!;
	const area = screen.container.querySelector<HTMLElement>('[data-dock-scroll-area]')!;
	await expect.poll(() => viewport.style.overflowY).toBe('visible');
	await expect.poll(() => area.scrollHeight > area.clientHeight).toBe(true);

	const p8 = screen.getByText(/Paragraph 8\./).element();
	area.scrollTop += p8.getBoundingClientRect().top - area.getBoundingClientRect().top;
	await expect.poll(() => area.scrollTop).toBeGreaterThan(0);

	// Shrink into whole-card scrolling: Paragraph 8 stays inside the viewport rather than jumping back.
	await screen.rerender({ ...baseProps, columnHeight: 200 });
	await expect.poll(() => viewport.style.overflowY).toBe('auto');
	await expect.poll(() => viewport.scrollTop).toBeGreaterThan(0);
	const inBox = (box: DOMRect, el: Element) => {
		const r = el.getBoundingClientRect();
		return r.bottom > box.top && r.top < box.bottom;
	};
	expect(inBox(viewport.getBoundingClientRect(), p8)).toBe(true);

	// Grow back to capped inner scrolling: Paragraph 8 stays in view inside the inner area.
	await screen.rerender({ ...baseProps, columnHeight: 520 });
	await expect.poll(() => viewport.style.overflowY).toBe('visible');
	await expect.poll(() => area.scrollTop).toBeGreaterThan(0);
	expect(inBox(area.getBoundingClientRect(), p8)).toBe(true);

	// Focusing Your thinking before switching to whole-card scroll keeps the editor and submit revealed.
	const thinking = screen.getByRole('textbox', { name: 'Your thinking' }).element() as HTMLElement;
	const submit = screen.getByRole('button', { name: 'Submit answer' }).element();
	thinking.focus();
	await screen.rerender({ ...baseProps, columnHeight: 240 });
	await expect.poll(() => viewport.style.overflowY).toBe('auto');
	await expect
		.poll(
			() => submit.getBoundingClientRect().bottom <= viewport.getBoundingClientRect().bottom + 1
		)
		.toBe(true);
	expect(inBox(viewport.getBoundingClientRect(), thinking)).toBe(true);
});

test('switching_to_whole_card_scroll_keeps_a_focused_reading_thinking_editor_in_view', async () => {
	const paragraphs = Array.from(
		{ length: 14 },
		(_, i) =>
			`Paragraph ${i + 1}. The company records every delivery in a ledger for the morning route.`
	).join('\n\n');
	const question = parseQuestionInput('quiz', {
		...probeArguments,
		type: 'check',
		question: paragraphs
	})!;
	const baseProps = {
		question,
		expanded: true,
		teach: true,
		requiresReveal: true,
		busy: false,
		modelMenuOpen: false,
		onexpand: () => {},
		onstop: () => {},
		onsubmit: () => {}
	};
	const screen = await render(QuestionDock, { ...baseProps, columnHeight: 560 });
	await screen.getByTestId('teach-check-reveal').click();
	const viewport = screen.container.querySelector<HTMLElement>('[data-dock-viewport]')!;
	const area = screen.container.querySelector<HTMLElement>('[data-dock-scroll-area]')!;
	await expect.poll(() => viewport.style.overflowY).toBe('visible');
	await expect.poll(() => area.scrollHeight > area.clientHeight).toBe(true);

	const p8 = screen.getByText(/Paragraph 8\./).element();
	area.scrollTop += p8.getBoundingClientRect().top - area.getBoundingClientRect().top;
	const reading = screen
		.getByRole('textbox', { name: 'Thinking while reading' })
		.element() as HTMLElement;
	reading.focus();

	await screen.rerender({ ...baseProps, columnHeight: 240 });
	await expect.poll(() => viewport.style.overflowY).toBe('auto');
	const box = viewport.getBoundingClientRect();
	const rect = reading.getBoundingClientRect();
	expect(rect.bottom > box.top && rect.top < box.bottom).toBe(true);
});

test('a_practice_dock_in_a_short_transcript_uses_the_same_whole_card_scroll_budget', async () => {
	const statement = Array.from(
		{ length: 14 },
		(_, i) => `Step ${i + 1}. Derive the invariant and check the boundary case.`
	).join('\n\n');
	const baseProps = {
		statement,
		expanded: true,
		busy: false,
		modelMenuOpen: false,
		onexpand: () => {},
		onsubmit: () => {},
		onstop: () => {}
	};
	const screen = await render(PracticeDock, { ...baseProps, columnHeight: 200 });
	const viewport = screen.container.querySelector<HTMLElement>('[data-dock-viewport]')!;
	await expect.poll(() => viewport.style.overflowY).toBe('auto');
	expect(viewport.getBoundingClientRect().height).toBeLessThanOrEqual(200 - 32 + 1);
	await screen.rerender({ ...baseProps, columnHeight: 800 });
	await expect.poll(() => viewport.style.overflowY).toBe('visible');
});
