import { afterEach, expect, test } from 'vitest';
import {
	captureReadingPosition,
	holdAcrossSwitch,
	restoreReadingPosition,
	revealFocused,
	scrollNearest,
	trackReadingPosition,
	visibleFocused
} from './dock-switch.js';

afterEach(() => document.body.replaceChildren());

function el(tag: string, style: string, attrs: Record<string, string> = {}, text = '') {
	const node = document.createElement(tag);
	node.setAttribute('style', style);
	for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
	node.textContent = text;
	return node;
}

/** A dock: a viewport around a 300px scroll area holding 1000px of content with an editor inside. */
function dock(editorTop: number) {
	const viewport = el('div', 'position:relative;height:400px;overflow:hidden', {
		'data-dock-viewport': ''
	});
	const root = el('div', 'position:relative;height:400px');
	const area = el('div', 'position:relative;height:300px;overflow-y:auto', {
		'data-dock-scroll-area': ''
	});
	const content = el('div', 'position:relative;height:1000px');
	const editor = el('div', `position:absolute;top:${editorTop}px;height:20px;width:100px`, {
		role: 'textbox',
		tabindex: '0'
	});
	content.append(editor);
	area.append(content);
	root.append(area);
	viewport.append(root);
	document.body.append(viewport);
	return { viewport, root, area, editor };
}

const frame = () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));

test('scroll_nearest_moves_the_least_that_shows_the_element_with_a_margin_and_nothing_when_visible', () => {
	const { area, editor } = dock(772);
	scrollNearest(area, editor);
	const first = area.scrollTop;
	expect(first).toBeGreaterThan(0);
	expect(editor.getBoundingClientRect().bottom).toBeCloseTo(
		area.getBoundingClientRect().bottom - 8,
		0
	);
	scrollNearest(area, editor);
	expect(area.scrollTop).toBe(first);
	editor.style.top = '100px';
	scrollNearest(area, editor);
	expect(editor.getBoundingClientRect().top).toBeCloseTo(area.getBoundingClientRect().top + 8, 0);
});

test('reveal_focused_scrolls_only_the_focused_control_inside_the_card_and_never_past_the_docks_viewport', () => {
	const { viewport, root, area, editor } = dock(772);
	const outside = el('div', 'height:100px;overflow-y:auto');
	outside.append(el('div', 'height:5000px'));
	document.body.append(outside);
	outside.prepend(viewport);
	revealFocused(root);
	expect(area.scrollTop).toBe(0);
	editor.focus({ preventScroll: true });
	revealFocused(root);
	expect(area.scrollTop).toBeGreaterThan(0);
	expect(outside.scrollTop).toBe(0);
});

test('reveal_focused_inside_a_dock_form_keeps_the_submit_button_in_view', () => {
	const viewport = el('div', 'position:relative;height:220px;overflow-y:auto', {
		'data-dock-viewport': ''
	});
	const spacer = el('div', 'height:240px');
	const form = el('form', 'padding:8px;box-sizing:border-box');
	const editor = el('div', 'height:60px;width:200px', { role: 'textbox', tabindex: '0' });
	const submit = el('button', 'height:36px;width:36px;margin-top:8px', { type: 'submit' }, 'Send');
	form.append(editor, submit);
	viewport.append(spacer, form);
	document.body.append(viewport);

	editor.focus({ preventScroll: true });
	revealFocused(viewport);

	const box = viewport.getBoundingClientRect();
	const editorRect = editor.getBoundingClientRect();
	const submitRect = submit.getBoundingClientRect();
	expect(editorRect.top).toBeGreaterThanOrEqual(box.top);
	expect(submitRect.bottom).toBeLessThanOrEqual(box.bottom);
});

test('only_visible_focus_gets_priority_because_scroll_clips_can_hide_a_focused_editor_without_blurring_it', () => {
	const { viewport, root, area, editor } = dock(772);
	editor.focus({ preventScroll: true });
	expect(visibleFocused(root)).toBeNull();
	area.scrollTop = 490;
	expect(visibleFocused(root)).toBe(editor);
	area.scrollTop = 500;
	expect(visibleFocused(root)).toBe(editor);
	viewport.style.height = '250px';
	expect(visibleFocused(root)).toBeNull();
	expect(document.activeElement).toBe(editor);
});

test('a_focused_editor_inside_a_hidden_box_is_not_visible_focus', () => {
	const { root, editor } = dock(10);
	editor.focus({ preventScroll: true });
	expect(visibleFocused(root)).toBe(editor);
	root.style.visibility = 'hidden';
	expect(visibleFocused(root)).toBeNull();
});

test('moving_from_options_in_stacked_to_columns_keeps_the_end_of_the_question_beside_the_visible_option', () => {
	const { root, area } = dock(0);
	area.replaceChildren();
	const question = el('div', 'height:450px', {}, 'question');
	const options = el('div', 'height:450px;position:relative');
	const row = el('button', 'position:absolute;top:75px;height:25px;width:100px', {
		'data-question-row': '2'
	});
	options.append(row);
	area.append(question, options);
	area.scrollTop = 520;
	const anchors = captureReadingPosition(question, options, true);
	expect(anchors.map((a) => a.target)).toEqual([question, row]);

	const right = el('div', 'position:relative;height:300px;overflow-y:auto', {
		'data-dock-scroll-area': ''
	});
	root.append(right);
	right.append(options);
	options.style.height = '600px';
	restoreReadingPosition(anchors);
	expect(area.scrollTop).toBe(450 - 300);
	expect(right.scrollTop).toBe(75);
});

test('staying_stacked_when_scrolled_to_options_keeps_the_visible_option_row', () => {
	const { viewport, area } = dock(0);
	area.replaceChildren();
	const question = el('div', 'height:450px', {}, 'question');
	const options = el('div', 'height:450px;position:relative');
	const row = el('button', 'position:absolute;top:120px;height:25px;width:100px', {
		'data-question-row': '2'
	});
	options.append(row);
	area.append(question, options);
	area.scrollTop = 540;
	const anchors = captureReadingPosition(question, options, false);
	expect(anchors.map((a) => a.target)).toEqual([row]);
	const before = row.getBoundingClientRect().top - area.getBoundingClientRect().top;

	// Uncap the inner area and scroll the whole viewport instead.
	area.style.height = 'auto';
	area.style.overflowY = 'visible';
	viewport.style.height = '200px';
	viewport.style.overflowY = 'auto';
	restoreReadingPosition(anchors);
	expect(viewport.scrollTop).toBeGreaterThan(0);
	expect(row.getBoundingClientRect().top - viewport.getBoundingClientRect().top).toBeCloseTo(
		before,
		0
	);
});

test('scrolling_the_options_pane_tracks_its_visible_row_even_after_reading_the_question', () => {
	const { viewport, root, area } = dock(0);
	area.replaceChildren();
	const question = el('div', 'height:450px');
	question.append(el('p', 'height:450px', {}, 'question'));
	area.append(question);
	const right = el('div', 'position:relative;height:300px;overflow-y:auto', {
		'data-dock-scroll-area': ''
	});
	const options = el('div', 'height:600px;position:relative');
	const row = el('button', 'position:absolute;top:180px;height:25px;width:100px', {
		'data-question-row': '3'
	});
	options.append(row);
	right.append(options);
	root.append(right);
	let anchors: ReturnType<typeof captureReadingPosition> = [];
	const stop = trackReadingPosition(
		question,
		() => options,
		(saved) => (anchors = saved)
	);
	right.scrollTop = 160;
	right.dispatchEvent(new Event('scroll'));
	expect(anchors.map((a) => a.target)).toEqual([row]);
	area.scrollTop = 100;
	area.dispatchEvent(new Event('scroll'));
	expect(anchors[0]?.section).toBe(question);
	right.scrollTop = 170;
	right.dispatchEvent(new Event('scroll'));
	stop();
	expect(anchors.map((a) => a.target)).toEqual([row]);

	// Uncap inner areas and switch to whole-card scroll on the viewport.
	area.style.height = 'auto';
	area.style.overflowY = 'visible';
	right.style.height = 'auto';
	right.style.overflowY = 'visible';
	viewport.style.height = '200px';
	viewport.style.overflowY = 'auto';
	restoreReadingPosition(anchors);
	expect(viewport.scrollTop).toBeGreaterThan(0);
	const box = viewport.getBoundingClientRect();
	const rect = row.getBoundingClientRect();
	expect(rect.bottom > box.top && rect.top < box.bottom).toBe(true);
});

test('moving_from_the_question_text_keeps_its_first_visible_paragraph_at_the_same_place', () => {
	const { area } = dock(0);
	area.replaceChildren();
	const question = el('div', 'width:200px;font:16px/20px monospace');
	for (let i = 0; i < 20; i++) question.append(el('p', 'margin:0 0 10px', {}, 'word '.repeat(20)));
	area.append(question);
	const third = question.children[3]!;
	area.scrollTop += third.getBoundingClientRect().top - area.getBoundingClientRect().top - 4;
	const anchors = captureReadingPosition(question, null, false);
	expect(anchors.map((a) => a.target)).toEqual([third]);
	const before = third.getBoundingClientRect().top;
	question.style.width = '300px';
	restoreReadingPosition(anchors);
	expect(third.getBoundingClientRect().top).toBeCloseTo(before, 0);
});

test('a_paragraph_the_view_starts_inside_is_put_back_at_the_top_of_the_view', () => {
	const { area } = dock(0);
	area.replaceChildren();
	const question = el('div', 'width:200px;font:16px/20px monospace');
	for (let i = 0; i < 4; i++) question.append(el('p', 'margin:0', {}, 'word '.repeat(200)));
	area.append(question);
	const second = question.children[1]!;
	area.scrollTop += second.getBoundingClientRect().top - area.getBoundingClientRect().top + 100;
	const anchors = captureReadingPosition(question, null, false);
	expect(anchors.map((a) => a.target)).toEqual([second]);
	question.style.width = '300px';
	restoreReadingPosition(anchors);
	expect(second.getBoundingClientRect().top).toBeCloseTo(area.getBoundingClientRect().top, 0);
});

test('read_position_tracking_ignores_scroll_events_caused_by_resizing_the_old_scroller', async () => {
	const { area, editor } = dock(0);
	area.replaceChildren(editor);
	editor.style.position = 'static';
	editor.style.width = '600px';
	await frame();
	let saved = 0;
	const stop = trackReadingPosition(
		editor,
		() => null,
		() => saved++
	);
	const scroll = () => area.dispatchEvent(new Event('scroll'));
	scroll();
	expect(saved).toBe(1);
	editor.style.width = '500px';
	scroll();
	expect(saved).toBe(1);
	await frame();
	scroll();
	expect(saved).toBe(2);
	stop();
	scroll();
	expect(saved).toBe(2);
});

test('hold_across_switch_applies_at_once_and_every_frame_until_the_scrollers_settle', async () => {
	const { root, area } = dock(0);
	let applied = 0;
	let stopped = false;
	holdAcrossSwitch(root, () => applied++, { stableFrames: 2, onStop: () => (stopped = true) });
	expect(applied).toBe(1);
	area.style.height = '280px';
	await frame();
	area.style.height = '260px';
	await frame();
	expect(applied).toBeGreaterThanOrEqual(3);
	for (let i = 0; i < 6 && !stopped; i++) await frame();
	expect(stopped).toBe(true);
	const settled = applied;
	await frame();
	expect(applied).toBe(settled);
});

test('hold_across_switch_ends_on_the_learners_own_input_so_it_never_fights_typing_or_scrolling', async () => {
	const { root } = dock(0);
	let applied = 0;
	let stopped = false;
	holdAcrossSwitch(root, () => applied++, { onStop: () => (stopped = true) });
	document.dispatchEvent(new Event('keydown'));
	expect(stopped).toBe(true);
	await frame();
	await frame();
	expect(applied).toBe(1);
});
