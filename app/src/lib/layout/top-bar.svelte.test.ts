import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { HIDE_DELAY_MS, REVEAL_DELAY_MS, TopBar } from './top-bar.svelte.js';

const key = 'verstehen-top-bar-auto-hide';
const bars: HTMLElement[] = [];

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

/** Lets a MutationObserver callback run. */
const mutations = () => vi.advanceTimersByTimeAsync(0);

test('the_bar_reveals_after_a_short_delay_and_a_quick_pass_reveals_nothing', async () => {
	const topBar = new TopBar();
	topBar.pointerEnter();
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS - 1);
	expect(topBar.revealed).toBe(false);
	await vi.advanceTimersByTimeAsync(1);
	expect(topBar.revealed).toBe(true);

	topBar.pointerLeave();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);

	topBar.pointerEnter();
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS - 1);
	topBar.pointerLeave();
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS + HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);
});

test('moving_from_one_half_of_the_bar_to_the_other_does_not_hide_it', async () => {
	const topBar = new TopBar();
	topBar.pointerEnter();
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	topBar.pointerLeave();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS - 1);
	topBar.pointerEnter();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(topBar.revealed).toBe(true);
});

test('keyboard_focus_in_the_bar_reveals_it_and_holds_it_until_focus_leaves', async () => {
	const topBar = new TopBar();
	const { button } = attachedBar(topBar);
	await userEvent.tab();
	expect(document.activeElement).toBe(button);
	topBar.focusIn();
	expect(topBar.revealed).toBe(true);

	topBar.pointerEnter();
	topBar.pointerLeave();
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
	topBar.pointerEnter();
	topBar.pointerLeave();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);
});

test('an_open_menu_or_a_field_being_edited_holds_the_bar_open_until_it_closes', async () => {
	const topBar = new TopBar();
	const { bar, button } = attachedBar(topBar);
	button.setAttribute('aria-haspopup', 'menu');
	button.setAttribute('aria-expanded', 'true');
	topBar.pointerEnter();
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	topBar.pointerLeave();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS * 2);
	expect(topBar.revealed).toBe(true);

	button.setAttribute('aria-expanded', 'false');
	await mutations();
	await vi.advanceTimersByTimeAsync(HIDE_DELAY_MS);
	expect(topBar.revealed).toBe(false);

	topBar.pointerEnter();
	await vi.advanceTimersByTimeAsync(REVEAL_DELAY_MS);
	const rename = document.createElement('input');
	bar.append(rename);
	topBar.pointerLeave();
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
	topBar.focusIn();
	expect(topBar.revealed).toBe(true);
	topBar.set(true);
	expect(topBar.revealed).toBe(false);
});
