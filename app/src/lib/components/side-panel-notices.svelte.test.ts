import { tick } from 'svelte';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import {
	SIDE_PANEL_NOTICE_MS,
	sidePanelNotices,
	type SidePanelNotice
} from '#lib/layout/side-panel-notices.svelte.js';
import SidePanelNotices from './side-panel-notices.svelte';

const mockGoto = vi.hoisted(() => vi.fn(async () => {}));
vi.mock('$app/navigation', () => ({ goto: mockGoto }));

const arrival = (sessionId: string, itemId = 'd1'): SidePanelNotice => ({
	sessionId,
	tab: 'demos',
	itemId,
	label: `New demo: ${itemId}`
});
const messages = () => page.getByTestId('side-panel-notice');

beforeEach(() => {
	sidePanelNotices.messages = [];
	sidePanelNotices.request = null;
	mockGoto.mockClear();
});
afterEach(() => {
	vi.useRealTimers();
});

test('messages_are_announced_politely_in_a_status_region_that_exists_before_they_do', async () => {
	render(SidePanelNotices);
	const region = page.getByRole('status');
	await expect.element(region).toHaveAttribute('aria-live', 'polite');
	await expect.element(messages()).not.toBeInTheDocument();
	sidePanelNotices.show(arrival('s1', 'Slope'));
	await expect.element(region.getByText('New demo: Slope')).toBeVisible();
});

test('a_message_never_takes_keyboard_focus', async () => {
	render(SidePanelNotices);
	const field = document.createElement('textarea');
	document.body.append(field);
	field.focus();
	sidePanelNotices.show(arrival('s1'));
	await expect.element(messages()).toBeVisible();
	expect(document.activeElement).toBe(field);
	field.remove();
});

test('dismissing_with_the_mouse_leaves_the_focus_where_the_learner_types', async () => {
	render(SidePanelNotices);
	const field = document.createElement('textarea');
	document.body.append(field);
	field.focus();
	sidePanelNotices.show(arrival('s1'));
	await page.getByTestId('side-panel-notice-dismiss').click();
	await expect.element(messages()).not.toBeInTheDocument();
	expect(document.activeElement).toBe(field);
	field.remove();
});

test('a_message_leaves_after_eight_seconds', async () => {
	vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
	render(SidePanelNotices);
	sidePanelNotices.show(arrival('s1'));
	await expect.element(messages()).toBeVisible();
	vi.advanceTimersByTime(SIDE_PANEL_NOTICE_MS - 1);
	await expect.element(messages()).toBeVisible();
	vi.advanceTimersByTime(1);
	await expect.element(messages()).not.toBeInTheDocument();
});

test('a_message_stays_while_hovered_or_focused_and_counts_again_afterwards', async () => {
	vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
	render(SidePanelNotices);
	sidePanelNotices.show(arrival('s1'));
	const card = messages();
	await expect.element(card).toBeVisible();

	const send = async (event: Event) => {
		card.element().dispatchEvent(event);
		await tick();
	};

	await send(new PointerEvent('pointerenter'));
	vi.advanceTimersByTime(SIDE_PANEL_NOTICE_MS * 2);
	await expect.element(card).toBeVisible();
	await send(new FocusEvent('focusin', { bubbles: true }));
	await send(new PointerEvent('pointerleave'));
	vi.advanceTimersByTime(SIDE_PANEL_NOTICE_MS * 2);
	await expect.element(card).toBeVisible();
	await send(new FocusEvent('focusout', { bubbles: true }));
	vi.advanceTimersByTime(SIDE_PANEL_NOTICE_MS);
	await expect.element(card).not.toBeInTheDocument();
});

test('a_replaced_message_counts_its_eight_seconds_again', async () => {
	vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
	render(SidePanelNotices);
	sidePanelNotices.show(arrival('s1', 'v1'));
	await expect.element(page.getByText('New demo: v1')).toBeVisible();
	vi.advanceTimersByTime(SIDE_PANEL_NOTICE_MS - 1000);
	sidePanelNotices.show(arrival('s1', 'v2'));
	await expect.element(page.getByText('New demo: v2')).toBeVisible();
	vi.advanceTimersByTime(SIDE_PANEL_NOTICE_MS - 1000);
	await expect.element(messages()).toBeVisible();
	vi.advanceTimersByTime(1000);
	await expect.element(messages()).not.toBeInTheDocument();
});

test('at_most_three_messages_show_one_per_session', async () => {
	render(SidePanelNotices);
	for (const id of ['s1', 's2', 's3', 's4']) sidePanelNotices.show(arrival(id, `d-${id}`));
	sidePanelNotices.show(arrival('s4', 'd-again'));
	await expect.poll(() => messages().elements().length).toBe(3);
	await expect.element(page.getByText('New demo: d-again')).toBeVisible();
	await expect.element(page.getByText('New demo: d-s1')).not.toBeInTheDocument();
});

test('open_goes_to_the_session_and_asks_for_its_tab_and_item', async () => {
	render(SidePanelNotices);
	const message = arrival('s7', 'd9');
	sidePanelNotices.show(message);
	await page.getByRole('button', { name: 'Open', exact: true }).click();
	expect(mockGoto).toHaveBeenCalledWith('/session/s7');
	expect(sidePanelNotices.request).toEqual(message);
	await expect.element(messages()).not.toBeInTheDocument();
});

test('dismiss_removes_the_message_and_asks_for_nothing', async () => {
	render(SidePanelNotices);
	sidePanelNotices.show(arrival('s1'));
	await page.getByRole('button', { name: 'Dismiss' }).click();
	await expect.element(messages()).not.toBeInTheDocument();
	expect(mockGoto).not.toHaveBeenCalled();
	expect(sidePanelNotices.request).toBeNull();
});
