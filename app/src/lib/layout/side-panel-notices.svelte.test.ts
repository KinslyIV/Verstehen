import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import {
	MAX_SIDE_PANEL_NOTICES,
	PENDING_ARRIVAL_MS,
	sidePanelNotices,
	type SidePanelNotice
} from './side-panel-notices.svelte.js';

const notice = (sessionId: string, itemId = 'd1', tab = 'demos'): SidePanelNotice => ({
	sessionId,
	tab,
	itemId,
	label: `New thing ${itemId}`
});

beforeEach(() => {
	sidePanelNotices.messages = [];
	sidePanelNotices.arrivals = [];
	sidePanelNotices.request = null;
});
afterEach(() => vi.useRealTimers());

test('a_newer_arrival_replaces_the_message_of_the_same_session_and_tab', () => {
	sidePanelNotices.show(notice('s1', 'd1'));
	sidePanelNotices.show(notice('s1', 'd2'));
	expect(sidePanelNotices.messages.map((item) => item.itemId)).toEqual(['d2']);
});

test('the_latest_message_of_a_session_replaces_its_earlier_ones_whatever_their_tab', () => {
	sidePanelNotices.show(notice('s1', 'd1', 'demos'));
	sidePanelNotices.show(notice('s2', 'd9', 'demos'));
	sidePanelNotices.show(notice('s1', 'n1', 'notebook'));
	expect(sidePanelNotices.messages.map((item) => [item.sessionId, item.tab])).toEqual([
		['s1', 'notebook'],
		['s2', 'demos']
	]);
});

test('the_dots_stay_per_tab_when_the_message_is_replaced', () => {
	sidePanelNotices.arrivedOffScreen(notice('s1', 'd1', 'demos'));
	sidePanelNotices.arrivedOffScreen(notice('s1', 'n1', 'notebook'));
	expect(sidePanelNotices.messages.map((item) => item.tab)).toEqual(['notebook']);
	expect(sidePanelNotices.hasUnseen('s1', 'demos')).toBe(true);
	expect(sidePanelNotices.hasUnseen('s1', 'notebook')).toBe(true);
	sidePanelNotices.forget('s1');
});

test('forgetting_a_session_also_drops_the_open_the_learner_asked_for', () => {
	sidePanelNotices.request = notice('s1');
	sidePanelNotices.forget('s2');
	expect(sidePanelNotices.request).not.toBeNull();
	sidePanelNotices.forget('s1');
	expect(sidePanelNotices.request).toBeNull();
});

test('an_arrival_waits_for_its_tab_and_is_dropped_when_none_ever_appears', () => {
	vi.useFakeTimers();
	const leave = sidePanelNotices.watch('s1');
	sidePanelNotices.arrived(notice('s1', 'n1', 'notebook'));
	vi.advanceTimersByTime(PENDING_ARRIVAL_MS - 1);
	expect(sidePanelNotices.arrivals).toHaveLength(1);
	vi.advanceTimersByTime(1);
	expect(sidePanelNotices.arrivals).toEqual([]);
	leave();
});

test('an_arrival_still_waiting_when_its_session_is_left_becomes_a_message_and_a_dot', () => {
	const leave = sidePanelNotices.watch('s1');
	sidePanelNotices.arrived(notice('s1', 'n1', 'notebook'));
	leave();
	expect(sidePanelNotices.arrivals).toEqual([]);
	expect(sidePanelNotices.messages.map((item) => item.itemId)).toEqual(['n1']);
	expect(sidePanelNotices.hasUnseen('s1', 'notebook')).toBe(true);
	sidePanelNotices.forget('s1');
});

test('at_most_three_messages_stack_newest_first_and_the_oldest_leaves', () => {
	for (const id of ['s1', 's2', 's3', 's4']) sidePanelNotices.show(notice(id));
	expect(MAX_SIDE_PANEL_NOTICES).toBe(3);
	expect(sidePanelNotices.messages.map((item) => item.sessionId)).toEqual(['s4', 's3', 's2']);
});

test('opening_a_message_removes_it_and_asks_the_layout_to_open_its_tab', () => {
	const arrival = notice('s1', 'd2');
	sidePanelNotices.show(arrival);
	sidePanelNotices.show(notice('s2'));
	sidePanelNotices.open(arrival);
	expect(sidePanelNotices.messages.map((item) => item.sessionId)).toEqual(['s2']);
	expect(sidePanelNotices.request).toEqual(arrival);
});

const tabOf = (sessionId: string, itemId: string, tab: string): SidePanelNotice => ({
	sessionId,
	tab,
	itemId,
	label: `New ${tab}`
});

test('a_session_off_screen_gets_a_message_and_a_dot_for_the_tab_that_got_the_item', () => {
	sidePanelNotices.arrived({ ...tabOf('s1', 'n1', 'plugin:nb:book'), dot: 'New in Notebook' });
	expect(sidePanelNotices.messages.map((item) => item.tab)).toEqual(['plugin:nb:book']);
	expect(sidePanelNotices.messages[0]).not.toHaveProperty('dot');
	expect(sidePanelNotices.hasUnseen('s1', 'plugin:nb:book')).toBe(true);
	expect(sidePanelNotices.hasUnseen('s1', 'demos')).toBe(false);
	expect(sidePanelNotices.hasUnseen('s1')).toBe(true);
	expect(sidePanelNotices.unseenLabel('s1')).toBe('New in Notebook');
	sidePanelNotices.forget('s1');
});

test('a_session_on_screen_queues_its_arrival_for_its_layout_and_shows_no_message', () => {
	const leave = sidePanelNotices.watch('s1');
	sidePanelNotices.arrived(tabOf('s1', 'n1', 'demos'));
	expect(sidePanelNotices.messages).toEqual([]);
	expect(sidePanelNotices.hasUnseen('s1')).toBe(false);
	expect(sidePanelNotices.arrivals).toHaveLength(1);
	sidePanelNotices.takeArrival(sidePanelNotices.arrivals[0]);
	expect(sidePanelNotices.arrivals).toEqual([]);
	leave();
});

test('a_session_stays_on_screen_until_every_watcher_has_left', () => {
	const first = sidePanelNotices.watch('s1');
	const second = sidePanelNotices.watch('s1');
	first();
	expect(sidePanelNotices.onScreen('s1')).toBe(true);
	second();
	expect(sidePanelNotices.onScreen('s1')).toBe(false);
});

test('seeing_one_tab_keeps_the_dots_of_the_others_until_the_last_is_seen', () => {
	sidePanelNotices.markUnseen('s1', 'demos', 'New demo');
	sidePanelNotices.markUnseen('s1', 'plugin:nb:book', 'New in Notebook');
	sidePanelNotices.markSeen('s1', 'demos');
	expect(sidePanelNotices.hasUnseen('s1')).toBe(true);
	expect(sidePanelNotices.unseenLabel('s1')).toBe('New in Notebook');
	sidePanelNotices.markSeen('s1', 'plugin:nb:book');
	expect(sidePanelNotices.hasUnseen('s1')).toBe(false);
});

test('forgetting_a_tab_keeps_the_other_tabs_and_forgetting_the_session_takes_everything', () => {
	sidePanelNotices.arrivedOffScreen({ ...tabOf('s1', 'd', 'demos'), dot: 'New demo' });
	sidePanelNotices.arrivedOffScreen(tabOf('s1', 'n', 'plugin:nb:book'));
	sidePanelNotices.forget('s1', 'demos');
	expect(sidePanelNotices.messages.map((item) => item.tab)).toEqual(['plugin:nb:book']);
	expect(sidePanelNotices.hasUnseen('s1', 'plugin:nb:book')).toBe(true);
	sidePanelNotices.forget('s1');
	expect(sidePanelNotices.messages).toEqual([]);
	expect(sidePanelNotices.hasUnseen('s1')).toBe(false);
});

test('the_notice_state_holds_no_assumption_about_which_sessions_have_which_tab', () => {
	sidePanelNotices.arrivedOffScreen({ ...tabOf('a-lesson', 'd1', 'demos'), dot: 'New demo' });
	expect(sidePanelNotices.hasUnseen('a-lesson', 'demos')).toBe(true);
	sidePanelNotices.forget('a-lesson');
});
