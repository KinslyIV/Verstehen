import { expect, test } from 'vitest';
import type { Entry } from '#lib/api/client.js';
import { actionIndexes, shownStart, windowStart } from './transcript-window.js';

const user = (id: string): Entry => ({ kind: 'user', entry_id: id, text: id });
const reply = (id: string): Entry => ({
	kind: 'assistant',
	entry_id: id,
	stop_reason: 'stop',
	parts: []
});
const result = (id: string, tool: string): Entry => ({
	kind: 'tool_result',
	entry_id: id,
	tool_call_id: `call-${id}`,
	tool_name: tool,
	text: '',
	is_error: false
});
/** Draws what was said, and the tool results that are answered question cards. */
const drawing =
	(...cards: string[]) =>
	(entry: Entry) =>
		entry.kind !== 'tool_result' || cards.includes(entry.entry_id!);
const none = drawing();

test('the_cut_goes_back_to_the_learner_message_that_started_the_exchange', () => {
	const entries = [user('u1'), reply('a1'), user('u2'), reply('a2'), reply('a3'), reply('a4')];
	expect(windowStart(entries, none, entries.length, 2)).toBe(2);
});

test('an_answered_question_starts_an_exchange_and_other_tool_results_are_not_rows', () => {
	const entries = [
		user('u1'),
		reply('a1'),
		result('answer', 'probe'),
		reply('a2'),
		result('search', 'search_graph')
	];
	expect(windowStart(entries, drawing('answer'), entries.length, 1)).toBe(2);
});

test('nothing_is_cut_when_only_hidden_entries_would_be_left_out', () => {
	const entries = [result('old', 'search_graph'), user('u1'), reply('a1')];
	expect(windowStart(entries, none, entries.length, 2)).toBe(0);
});

test('the_shown_start_moves_only_earlier_as_the_lesson_grows', () => {
	const entries = Array.from({ length: 30 }, (_, i) => [user(`u${i}`), reply(`a${i}`)]).flat();
	expect(shownStart(entries, none, [], [])).toBe(20);
	const grown = [...entries, user('u30'), reply('a30')];
	expect(shownStart(grown, none, [], ['u10'])).toBe(20);
	expect(shownStart(grown, none, [], [undefined, 'u12'])).toBe(22);
	expect(shownStart(grown, none, [], [])).toBe(22);
});

test('a_revert_past_the_shown_start_opens_on_the_newest_exchanges_that_remain', () => {
	const entries = Array.from({ length: 25 }, (_, i) => [user(`u${i}`), reply(`a${i}`)]).flat();
	expect(shownStart(entries, none, [], ['reverted'])).toBe(10);
});

test('undecided_proposals_and_named_entries_stay_shown', () => {
	const entries = [
		user('u1'),
		reply('a1'),
		result('p', 'propose_syllabus'),
		user('u2'),
		reply('a2')
	];
	expect(actionIndexes(entries, new Set(['a2']), new Set())).toEqual([2, 4]);
	expect(actionIndexes(entries, new Set(), new Set(['call-p']))).toEqual([]);
});
