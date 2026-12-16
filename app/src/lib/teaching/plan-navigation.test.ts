import { expect, test } from 'vitest';
import type { Entry } from '#lib/api/client.js';
import { firstTeachingStepByNode } from './plan-navigation.js';
import { responseProse } from './response-prose.js';

type Assistant = Extract<Entry, { kind: 'assistant' }>;
type Part = Assistant['parts'][number];

const prose = (text: string): Part => ({ type: 'text', text });
const quiz = (type: 'predict' | 'check' | undefined, nodeId = 'orbit'): Part => ({
	type: 'tool_call',
	tool_call_id: `quiz_${nodeId}_${type}`,
	tool_name: 'quiz',
	arguments: { type, nodeId, question: 'What stays fixed?' }
});
const teacher = (entryId: string, parts: Part[]): Assistant => ({
	kind: 'assistant',
	entry_id: entryId,
	stop_reason: 'stop',
	parts
});
const answer = (part: Part, isError = false): Entry => ({
	kind: 'tool_result',
	tool_call_id: part.type === 'tool_call' ? part.tool_call_id : '',
	tool_name: 'quiz',
	is_error: isError,
	text: 'Answered.'
});
const learner = (text: string): Entry => ({ kind: 'user', entry_id: `user_${text}`, text });
const prediction = quiz('predict');
const opening = teacher('prediction', [prose('Take a guess before we begin.'), prediction]);

test('a_prediction_links_to_the_passage_after_its_answer_not_to_the_preamble', () => {
	const steps = firstTeachingStepByNode([
		opening,
		answer(prediction),
		teacher('teaching', [prose('The distances trade off.')]),
		teacher('check', [prose('An example follows.'), quiz('check')])
	]);
	expect(steps.get('orbit')).toEqual({ entryId: 'teaching', part: 0 });
});

test('a_link_never_crosses_a_new_learner_turn_or_another_assessment', () => {
	const later = teacher('later', [prose('A different topic.')]);
	const otherCheck = quiz('check', 'other');
	for (const entries of [
		[opening],
		[opening, answer(prediction), learner('Can we switch topics?'), later],
		[opening, answer(prediction), teacher('other', [otherCheck]), answer(otherCheck), later]
	])
		expect(firstTeachingStepByNode(entries).has('orbit')).toBe(false);
	const resumed = teacher('resumed', [prose('Back to the distances.'), quiz('check')]);
	const steps = firstTeachingStepByNode([
		opening,
		answer(prediction),
		learner('Can we switch topics?'),
		resumed
	]);
	expect(steps.get('orbit')).toEqual({ entryId: 'resumed', part: 0 });
});

test('a_check_links_to_the_prose_just_before_it_in_the_same_reply', () => {
	const steps = firstTeachingStepByNode([
		teacher('mixed', [prose('A preamble.'), prose('Only the sum stays fixed.'), quiz('check')])
	]);
	expect(steps.get('orbit')).toEqual({ entryId: 'mixed', part: 1 });
});

test('a_check_only_reply_links_to_the_tutor_prose_before_it', () => {
	const steps = firstTeachingStepByNode([
		teacher('teaching', [prose('Only the sum stays fixed.')]),
		teacher('check', [prose(' '), quiz('check')])
	]);
	expect(steps.get('orbit')).toEqual({ entryId: 'teaching', part: 0 });
});

test('a_role_less_question_links_only_when_no_role_aware_passage_resolves', () => {
	const legacy = teacher('old', [prose('Old teaching.'), quiz(undefined)]);
	const newer = teacher('new', [prose('New teaching.'), quiz('check')]);
	expect(firstTeachingStepByNode([legacy]).get('orbit')).toEqual({ entryId: 'old' });
	expect(firstTeachingStepByNode([legacy, newer]).get('orbit')).toEqual({
		entryId: 'new',
		part: 0
	});
});

test('a_rejected_question_and_hidden_markers_do_not_break_the_link', () => {
	const rejected = quiz('check', 'typo');
	const steps = firstTeachingStepByNode([
		teacher('teaching', [prose('Only the sum stays fixed.'), rejected]),
		answer(rejected, true),
		{ kind: 'marker', marker_type: 'compaction', content: 'Summary', display: true },
		teacher('check', [quiz('check')])
	]);
	expect(steps.get('orbit')).toEqual({ entryId: 'teaching', part: 0 });
});

test('a_delivered_send_to_user_message_is_a_teaching_passage', () => {
	const delivered: Part = {
		type: 'tool_call',
		tool_call_id: 'send',
		tool_name: 'send_to_user',
		arguments: { message: 'Only the sum stays fixed.' }
	};
	const steps = firstTeachingStepByNode([
		opening,
		answer(prediction),
		teacher('sent', [delivered])
	]);
	expect(steps.get('orbit')).toEqual({ entryId: 'sent', part: 0 });
});

test('response_prose_text_items_start_at_their_first_text_part', () => {
	const entry = teacher('mixed', [
		prose('A preamble. '),
		prose('More.'),
		{ type: 'tool_call', tool_call_id: 'look', tool_name: 'hello_lookup', arguments: {} },
		prose('After the tool.')
	]);
	const text = responseProse(entry, undefined, false).filter((item) => item.kind === 'text');
	expect(text).toEqual([
		{ kind: 'text', text: 'A preamble. More.', part: 0 },
		{ kind: 'text', text: 'After the tool.', part: 3 }
	]);
});

test('a_role_less_question_still_pending_without_prose_has_no_link', () => {
	const pending = quiz(undefined);
	const asked = teacher('old', [pending]);
	expect(firstTeachingStepByNode([asked]).has('orbit')).toBe(false);
	expect(firstTeachingStepByNode([asked, answer(pending)]).get('orbit')).toEqual({
		entryId: 'old'
	});
});
