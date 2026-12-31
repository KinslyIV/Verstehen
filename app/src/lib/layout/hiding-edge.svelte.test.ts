import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { HIDE_DELAY_MS, HidingEdge, REVEAL_DELAY_MS } from './hiding-edge.svelte.js';

const bars: HTMLElement[] = [];
const atEdge = {};
const overRegion = {};

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
	vi.useRealTimers();
	for (const bar of bars.splice(0)) bar.remove();
});

const barHolds = { holdSelector: '[aria-haspopup][aria-expanded="true"], input' };

/** A region attached to a hiding edge, holding one button, like a lesson's top bar. */
function attachedBar(hiding: HidingEdge) {
	const bar = document.createElement('header');
	const button = document.createElement('button');
	bar.append(button);
	document.body.append(bar);
	bars.push(bar);
	hiding.attach(bar);
	return { bar, button };
}

/** Focuses as a keyboard user does: a key press first, so the browser shows the focus ring. */
async function focusByKeyboard(button: HTMLElement) {
	await userEvent.keyboard('{Shift}');
	button.focus();
	expect(button.matches(':focus-visible')).toBe(true);
}

/** Lets a MutationObserver callback run. */
const mutations = () => vi.advanceTimersByTimeAsync(0);

test('the_bar_reveals_after_a_short_delay_and_a_quick_pass_reveals_nothing', async () => {
	const hiding = new HidingEdge(barHolds);
	hiding.pointerOver(atEdge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS - 1);
	expect(hiding.revealed).toBe(false);
	await vi.advanceTimersByTimeAsync(1);
	expect(hiding.revealed).toBe(true);

	hiding.pointerOver(atEdge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(hiding.revealed).toBe(false);

	hiding.pointerOver(atEdge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS - 1);
	hiding.pointerOver(atEdge, false);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS + HIDE_DELAY_MS);
	expect(hiding.revealed).toBe(false);
});

test('moving_from_the_edge_to_a_bar_or_between_the_halves_does_not_hide_it', async () => {
	const hiding = new HidingEdge(barHolds);
	hiding.pointerOver(atEdge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	hiding.pointerOver(overRegion, true);
	hiding.pointerOver(atEdge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(hiding.revealed).toBe(true);

	hiding.pointerOver(overRegion, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS - 1);
	hiding.pointerOver(atEdge, true);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(hiding.revealed).toBe(true);
});

test('a_pointer_that_keeps_moving_along_the_edge_does_not_restart_the_delay', async () => {
	const hiding = new HidingEdge(barHolds);
	for (let step = 0; step < REVEAL_DELAY_MS; step += 10) {
		hiding.pointerOver(atEdge, true);
		await vi.advanceTimersByTimeAsync(10);
	}
	expect(hiding.revealed).toBe(true);
});

test('keyboard_focus_in_the_bar_reveals_it_and_holds_it_until_focus_leaves', async () => {
	const hiding = new HidingEdge(barHolds);
	const { button } = attachedBar(hiding);
	await focusByKeyboard(button);
	hiding.focusIn();
	expect(hiding.revealed).toBe(true);

	hiding.pointerOver(atEdge, true);
	hiding.pointerOver(atEdge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(hiding.revealed).toBe(true);

	button.blur();
	hiding.settle();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(hiding.revealed).toBe(false);
});

test('the_focus_a_mouse_click_leaves_on_a_button_does_not_hold_the_bar', async () => {
	const hiding = new HidingEdge(barHolds);
	const { button } = attachedBar(hiding);
	await userEvent.click(button);
	expect(document.activeElement).toBe(button);
	hiding.focusIn();
	hiding.pointerOver(atEdge, true);
	hiding.pointerOver(atEdge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(hiding.revealed).toBe(false);
});

test('an_open_menu_or_a_field_being_edited_holds_the_bar_open_until_it_closes', async () => {
	const hiding = new HidingEdge(barHolds);
	const { bar, button } = attachedBar(hiding);
	button.setAttribute('aria-haspopup', 'menu');
	button.setAttribute('aria-expanded', 'true');
	hiding.pointerOver(atEdge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	hiding.pointerOver(atEdge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(hiding.revealed).toBe(true);

	button.setAttribute('aria-expanded', 'false');
	await mutations();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(hiding.revealed).toBe(false);

	hiding.pointerOver(atEdge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	const rename = document.createElement('input');
	bar.append(rename);
	hiding.pointerOver(atEdge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(hiding.revealed).toBe(true);

	rename.remove();
	await mutations();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(hiding.revealed).toBe(false);
});

test('focus_a_mouse_or_script_leaves_in_a_bar_does_not_reveal_it_or_keep_it_open', async () => {
	const hiding = new HidingEdge(barHolds);
	const { button } = attachedBar(hiding);
	hiding.pointerOver(atEdge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	await userEvent.click(button);
	hiding.pointerOver(atEdge, false);
	hiding.focusIn();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(hiding.revealed).toBe(false);
});

test('a_pointer_key_released_on_teardown_no_longer_holds_the_bars_open', async () => {
	const hiding = new HidingEdge(barHolds);
	hiding.pointerOver(atEdge, true);
	hiding.pointerOver(overRegion, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	hiding.pointerOver(atEdge, false);
	hiding.pointerOver(overRegion, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(hiding.revealed).toBe(false);
});

test('two_edges_reveal_and_hide_independently', async () => {
	const top = new HidingEdge(barHolds);
	const left = new HidingEdge(barHolds);
	left.pointerOver(atEdge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	expect([top.revealed, left.revealed]).toEqual([false, true]);
	left.pointerOver(atEdge, false);
	top.pointerOver(atEdge, true);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect([top.revealed, left.revealed]).toEqual([true, false]);
});

test('a_condition_outside_the_regions_holds_them_open_until_it_ends', async () => {
	let dialogOpen = true;
	const sidebar = new HidingEdge({ ...barHolds, holdWhile: () => dialogOpen });
	attachedBar(sidebar);
	sidebar.pointerOver(atEdge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	sidebar.pointerOver(atEdge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(sidebar.revealed).toBe(true);

	dialogOpen = false;
	sidebar.settle();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(sidebar.revealed).toBe(false);
});

test('an_opened_edge_stays_until_released_or_the_pointer_enters_and_leaves', async () => {
	const sidebar = new HidingEdge(barHolds);
	sidebar.open();
	sidebar.settle();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(sidebar.revealed).toBe(true);

	sidebar.release();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(sidebar.revealed).toBe(false);

	sidebar.open();
	sidebar.pointerOver(overRegion, true);
	sidebar.pointerOver(overRegion, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(sidebar.revealed).toBe(false);
});

test('page_updates_do_not_postpone_hiding', async () => {
	const sidebar = new HidingEdge(barHolds);
	sidebar.open();
	sidebar.release();
	for (let elapsed = 0; elapsed < HIDE_DELAY_MS; elapsed += 50) {
		sidebar.settle();
		await vi.advanceTimersByTimeAsync(50);
	}
	expect(sidebar.revealed).toBe(false);
});

test('closing_hides_at_once_and_takes_focus_out_of_the_region', async () => {
	const sidebar = new HidingEdge(barHolds);
	const { button } = attachedBar(sidebar);
	await focusByKeyboard(button);
	sidebar.focusIn();
	sidebar.open();
	sidebar.pointerOver(overRegion, true);
	sidebar.close();
	expect(sidebar.revealed).toBe(false);
	expect(document.activeElement).not.toBe(button);
	sidebar.settle();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(sidebar.revealed).toBe(false);
});

test('dismissing_leaves_keyboard_focus_where_it_is', async () => {
	const bar = new HidingEdge(barHolds);
	const { button } = attachedBar(bar);
	await focusByKeyboard(button);
	bar.dismiss();
	expect(document.activeElement).toBe(button);
});
