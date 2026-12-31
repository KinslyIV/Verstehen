import { beforeEach, expect, test } from 'vitest';
import {
	MAX_SIDE_PANEL_NOTICES,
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
	sidePanelNotices.request = null;
});

test('a_newer_arrival_replaces_the_message_of_the_same_session_and_tab', () => {
	sidePanelNotices.show(notice('s1', 'd1'));
	sidePanelNotices.show(notice('s1', 'd2'));
	expect(sidePanelNotices.messages.map((item) => item.itemId)).toEqual(['d2']);
});

test('different_tabs_of_one_session_each_keep_their_own_message', () => {
	sidePanelNotices.show(notice('s1', 'd1', 'demos'));
	sidePanelNotices.show(notice('s1', 'n1', 'notebook'));
	expect(sidePanelNotices.messages.map((item) => item.tab)).toEqual(['notebook', 'demos']);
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
