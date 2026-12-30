import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { HIDE_DELAY_MS, REVEAL_DELAY_MS, TopBar } from './top-bar.svelte.js';

const key = 'verstehen-top-bar-auto-hide';
const bars: HTMLElement[] = [];
const edge = {};
const header = {};

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
	vi.useRealTimers();
	for (const bar of bars.splice(0)) bar.remove();
	localStorage.removeItem(key);
});

/** A bar attached to `topBar`, holding one button, like a lesson's top bar. */
function attachedBar(topBar: TopBar) {
	const bar = document.createElement('header');
	const button = document.createElement('button');
	bar.append(button);
	document.body.append(bar);
	bars.push(bar);
	topBar.attach(bar);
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
	const topBar = new TopBar();
	topBar.pointerOver(edge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS - 1);
	expect(topBar.revealed).toBe(false);
	await vi.advanceTimersByTimeAsync(1);
	expect(topBar.revealed).toBe(true);

	topBar.pointerOver(edge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);

	topBar.pointerOver(edge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS - 1);
	topBar.pointerOver(edge, false);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS + HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);
});

test('moving_from_the_edge_to_a_bar_or_between_the_halves_does_not_hide_it', async () => {
	const topBar = new TopBar();
	topBar.pointerOver(edge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	topBar.pointerOver(header, true);
	topBar.pointerOver(edge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(topBar.revealed).toBe(true);

	topBar.pointerOver(header, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS - 1);
	topBar.pointerOver(edge, true);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(topBar.revealed).toBe(true);
});

test('a_pointer_that_keeps_moving_along_the_edge_does_not_restart_the_delay', async () => {
	const topBar = new TopBar();
	for (let step = 0; step < REVEAL_DELAY_MS; step += 10) {
		topBar.pointerOver(edge, true);
		await vi.advanceTimersByTimeAsync(10);
	}
	expect(topBar.revealed).toBe(true);
});

test('pinning_from_the_keyboard_keeps_the_bar_while_focus_is_in_it_and_a_mouse_pin_hides_it', async () => {
	const topBar = new TopBar();
	const { button } = attachedBar(topBar);
	await userEvent.click(button);
	topBar.focusIn();
	topBar.set(true);
	expect(topBar.revealed).toBe(false);

	button.blur();
	await focusByKeyboard(button);
	topBar.focusIn();
	topBar.set(true);
	expect(topBar.revealed).toBe(true);
	button.blur();
	topBar.settle();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);
});

test('keyboard_focus_in_the_bar_reveals_it_and_holds_it_until_focus_leaves', async () => {
	const topBar = new TopBar();
	const { button } = attachedBar(topBar);
	await focusByKeyboard(button);
	topBar.focusIn();
	expect(topBar.revealed).toBe(true);

	topBar.pointerOver(edge, true);
	topBar.pointerOver(edge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(topBar.revealed).toBe(true);

	button.blur();
	topBar.settle();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);
});

test('the_focus_a_mouse_click_leaves_on_a_button_does_not_hold_the_bar', async () => {
	const topBar = new TopBar();
	const { button } = attachedBar(topBar);
	await userEvent.click(button);
	expect(document.activeElement).toBe(button);
	topBar.focusIn();
	topBar.pointerOver(edge, true);
	topBar.pointerOver(edge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);
});

test('an_open_menu_or_a_field_being_edited_holds_the_bar_open_until_it_closes', async () => {
	const topBar = new TopBar();
	const { bar, button } = attachedBar(topBar);
	button.setAttribute('aria-haspopup', 'menu');
	button.setAttribute('aria-expanded', 'true');
	topBar.pointerOver(edge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	topBar.pointerOver(edge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(topBar.revealed).toBe(true);

	button.setAttribute('aria-expanded', 'false');
	await mutations();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);

	topBar.pointerOver(edge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	const rename = document.createElement('input');
	bar.append(rename);
	topBar.pointerOver(edge, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(topBar.revealed).toBe(true);

	rename.remove();
	await mutations();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);
});

test('auto_hide_is_off_by_default_and_the_choice_is_kept_per_device', () => {
	const topBar = new TopBar();
	expect(topBar.autoHide).toBe(false);
	topBar.set(true);
	expect(topBar.autoHide).toBe(true);
	expect(localStorage.getItem(key)).toBe('on');
	expect(new TopBar().autoHide).toBe(true);
	topBar.set(false);
	expect(localStorage.getItem(key)).toBeNull();
	expect(new TopBar().autoHide).toBe(false);
});

test('turning_auto_hide_on_hides_a_revealed_bar_at_once', async () => {
	const topBar = new TopBar();
	topBar.pointerOver(edge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	expect(topBar.revealed).toBe(true);
	topBar.set(true);
	expect(topBar.revealed).toBe(false);
});

test('focus_a_mouse_or_script_leaves_in_a_bar_does_not_reveal_it_or_keep_it_open', async () => {
	const topBar = new TopBar();
	const { button } = attachedBar(topBar);
	topBar.pointerOver(edge, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	await userEvent.click(button);
	topBar.pointerOver(edge, false);
	topBar.focusIn();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);
});

test('a_pointer_key_released_on_teardown_no_longer_holds_the_bars_open', async () => {
	const topBar = new TopBar();
	topBar.pointerOver(edge, true);
	topBar.pointerOver(header, true);
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	topBar.pointerOver(edge, false);
	topBar.pointerOver(header, false);
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);
});
