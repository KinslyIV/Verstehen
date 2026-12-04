import { expect, test } from 'vitest';
import type { Entry } from '#lib/api/client.js';
import { phaseTimeline, teachStepIndex } from './phases.js';
import { derivePlanStatuses, type Plan } from './plan.js';
import { layoutPlan } from './plan-layout.js';
import { sendToUserText } from './delivery.js';
import { responseProse } from './response-prose.js';
import {
	composeAddFolder,
	composeFileRestriction,
	composeRemoveFolder,
	isFileAccessFolder,
	openFileAccess
} from './file-access.js';

function call(tool: string, args: unknown, id = tool): Extract<Entry, { kind: 'assistant' }> {
	return {
		kind: 'assistant',
		stop_reason: 'stop',
		parts: [
			{
				type: 'tool_call',
				tool_call_id: id,
				tool_name: tool,
				arguments: args
			}
		]
	};
}

const result = {
	kind: 'tool_result',
	tool_call_id: 'probe_done',
	tool_name: 'probe_done',
	is_error: false,
	text: 'Assessment recorded.',
	details: { ok: true }
} as const;

test('phase_timeline_advances_on_the_successful_probe_and_at_the_tagged_provider_step', () => {
	const entries: Entry[] = [
		call('probe_done', {}),
		{ ...result, details: { ok: false } },
		call('quiz', { nodeId: 'before-assessment' }),
		call('probe_done', {}),
		result,
		{ kind: 'marker', marker_type: 'probe-handoff', content: 'Plan', display: true },
		{ kind: 'assistant', stop_reason: 'stop', parts: [{ type: 'text', text: 'The plan.' }] },
		call('quiz', { nodeId: '' }),
		call('explain', JSON.stringify({ nodeId: 'slope' })),
		call('quiz', { nodeId: 'secant' })
	];
	expect(phaseTimeline(entries)).toEqual({
		timeline: [
			'probe',
			'probe',
			'probe',
			'probe',
			'plan',
			'plan',
			'plan',
			'plan',
			'teach',
			'teach'
		],
		teachAt: 8,
		owed: false
	});
	expect(teachStepIndex(entries.slice(6))).toBe(2);
	expect(teachStepIndex(entries.slice(8))).toBe(0);
	expect(teachStepIndex(entries.slice(6, 8))).toBe(-1);
	expect(phaseTimeline([{ ...call('probe_done', {}), stop_reason: 'aborted' }, result]).owed).toBe(
		false
	);
	expect(
		phaseTimeline([call('probe_done', {}), result, { kind: 'user', text: 'My goal' }]).owed
	).toBe(false);
});

const plan: Plan = {
	nodes: [
		{ id: 'slope', title: 'Compare slopes' },
		{ id: 'secant', title: 'Secant' },
		{ id: 'limit', title: 'Bring the two points together until their distance approaches zero' },
		{ id: 'derivative', title: 'Derivative' }
	],
	edges: [
		{ from: 'slope', to: 'secant' },
		{ from: 'slope', to: 'limit' },
		{ from: 'secant', to: 'derivative' },
		{ from: 'limit', to: 'derivative' }
	]
};

test('plan_position_uses_tagged_calls_ignores_removed_nodes_and_moves_back_to_visited_nodes', () => {
	const entries = [
		call('quiz', { nodeId: 'slope' }),
		call('quiz', { nodeId: 'slope' }),
		call('explain', { nodeId: 'secant' }),
		call('quiz', { nodeId: 'removed' }),
		call('quiz', { nodeId: 'slope' })
	];
	expect(Object.fromEntries(derivePlanStatuses(plan, []))).toEqual({
		slope: 'upcoming',
		secant: 'upcoming',
		limit: 'upcoming',
		derivative: 'upcoming'
	});
	expect(Object.fromEntries(derivePlanStatuses(plan, entries))).toEqual({
		slope: 'current',
		secant: 'visited',
		limit: 'upcoming',
		derivative: 'upcoming'
	});
	expect(derivePlanStatuses(plan, entries.slice(0, 4)).get('secant')).toBe('current');
});

test('plan_layout_places_every_node_and_routes_every_dependency', () => {
	const layout = layoutPlan(plan);
	expect(layout.nodes.map(({ id }) => id)).toEqual(plan.nodes.map(({ id }) => id));
	expect(layout.nodes.every(({ x, y }) => Number.isFinite(x) && Number.isFinite(y))).toBe(true);
	const [slope, secant, limit, derivative] = layout.nodes;
	expect(slope!.y).toBeLessThan(secant!.y);
	expect(limit!.y).toBeLessThan(derivative!.y);
	expect(limit!.lines.join(' ')).toBe(plan.nodes[2]!.title);
	expect(layout.paths.map(({ from, to }) => ({ from, to }))).toEqual(plan.edges);
	expect(layout.paths.every(({ path }) => path.startsWith('M') && path.includes('C'))).toBe(true);
});

test('send_to_user_reads_complete_and_partial_arguments_with_json_escapes', () => {
	expect(sendToUserText({ message: 'Hi' }, false)).toBe('Hi');
	expect(sendToUserText('{"message":"Hello \\"world\\"\\nSo far', true)).toBe(
		'Hello "world"\nSo far'
	);
	expect(sendToUserText('{"message":"Hello \\u20', true)).toBe('Hello ');
	expect(sendToUserText('{"message":"Hello', false)).toBeUndefined();
	expect(sendToUserText('{"message":42}', true)).toBeUndefined();
	expect(sendToUserText({ message: '   ' }, false)).toBeUndefined();
});

test.each(['send_to_user', 'probe', 'probe_done', 'plan_init', 'read'])(
	'%s errors show a retry item and aborts stay silent',
	(tool) => {
		const entry = call(tool, { message: 'Preview' });
		const error = {
			...result,
			tool_name: tool,
			tool_call_id: tool,
			text: 'Invalid',
			is_error: true
		};
		const results = new Map([[tool, error]]);
		expect(responseProse(entry, results, false)).toEqual([{ kind: 'tool-retry' }]);
		expect(responseProse({ ...entry, stop_reason: 'aborted' }, results, false)).toEqual([]);
		results.set(tool, { ...error, text: 'Operation aborted' });
		expect(responseProse(entry, results, false)).toEqual([]);
	}
);

test('a_tool_that_is_not_built_in_renders_as_a_card_even_after_an_error_or_an_abort', () => {
	const entry = call('hello_lookup', { word: 'slope' });
	const ok = { ...result, tool_name: 'hello_lookup', tool_call_id: 'hello_lookup', text: 'ok' };
	const failed = { ...ok, text: 'Tool hello_lookup failed: boom', is_error: true };
	const card = { kind: 'tool', name: 'hello_lookup', args: { word: 'slope' }, stopped: false };
	expect(responseProse(entry, new Map([['hello_lookup', ok]]), false)).toEqual([
		{ ...card, result: ok }
	]);
	expect(responseProse(entry, new Map([['hello_lookup', failed]]), false)).toEqual([
		{ ...card, result: failed }
	]);
	expect(responseProse(entry, undefined, true)).toEqual([{ ...card, result: undefined }]);
	expect(responseProse({ ...entry, stop_reason: 'aborted' }, undefined, false)).toEqual([
		{ ...card, result: undefined, stopped: true }
	]);
});

test('probe_done_refusal_keeps_its_assessment_card', () => {
	const refusal = { ...result, details: { ok: false, error: 'A question is still open.' } };
	expect(responseProse(call('probe_done', {}), new Map([['probe_done', refusal]]), false)).toEqual([
		{ kind: 'probe', args: {}, result: refusal }
	]);
});

test('problem_and_conclude_calls_pair_with_their_clean_results', () => {
	const posed = call('problem', { statement: 'Differentiate $x^2$.' });
	const ack = { ...result, tool_call_id: 'problem', tool_name: 'problem', details: undefined };
	expect(responseProse(posed, new Map([['problem', ack]]), false)).toEqual([
		{ kind: 'problem', statement: 'Differentiate $x^2$.' }
	]);
	expect(responseProse(posed, undefined, true)).toEqual([]);
	const concluded = call('conclude', { outcome: 'solved' });
	const conclusion = { ...ack, tool_call_id: 'conclude', tool_name: 'conclude' };
	expect(responseProse(concluded, new Map([['conclude', conclusion]]), false)).toEqual([
		{ kind: 'conclude', args: { outcome: 'solved' }, toolCallId: 'conclude' }
	]);
});

test('prepare_session_emits_a_prepared_session_card_on_clean_result_and_retries_on_error', () => {
	const entry = call('prepare_session', {
		kind: 'teach',
		opening_prompt: 'Teach me limits.'
	});
	const prepared = {
		...result,
		tool_call_id: 'prepare_session',
		tool_name: 'prepare_session',
		text: 'Launch card prepared.',
		details: {
			kind: 'teach',
			title: 'Limits',
			opening_prompt: 'Teach me limits.',
			folder_id: null,
			folder_name: null,
			propositions: []
		}
	};
	expect(responseProse(entry, new Map([['prepare_session', prepared]]), false)).toEqual([
		{ kind: 'prepared-session', result: prepared }
	]);
	expect(responseProse(entry, undefined, true)).toEqual([]);
	const failed = { ...prepared, is_error: true, text: 'Unknown folder_id' };
	expect(responseProse(entry, new Map([['prepare_session', failed]]), false)).toEqual([
		{ kind: 'tool-retry' }
	]);
});

test('a_settings_proposal_emits_its_card_on_clean_result_and_retries_on_error', () => {
	const entry = call('propose_settings_change', { summary: 'Free recall.', items: [] });
	const proposed = {
		...result,
		tool_call_id: 'propose_settings_change',
		tool_name: 'propose_settings_change'
	};
	expect(responseProse(entry, new Map([['propose_settings_change', proposed]]), false)).toEqual([
		{ kind: 'settings-proposal', result: proposed }
	]);
	expect(responseProse(entry, undefined, true)).toEqual([]);
	const failed = { ...proposed, is_error: true, text: 'Nothing was proposed.' };
	expect(responseProse(entry, new Map([['propose_settings_change', failed]]), false)).toEqual([
		{ kind: 'tool-retry' }
	]);
});

test('file_access_composes_the_switch_and_folder_list_independently', () => {
	expect(isFileAccessFolder('relative')).toBe(false);
	expect(isFileAccessFolder('/tmp/\0')).toBe(false);
	for (const path of ['~', '~/Notes', '/tmp/notes', 'D:\\notes', '\\\\server\\notes']) {
		expect(isFileAccessFolder(path)).toBe(true);
	}
	const withFolder = composeAddFolder(openFileAccess, ' ~/Notes  ');
	expect(withFolder).toEqual({ restricted: false, folders: ['~/Notes'] });
	expect(composeAddFolder(withFolder, '~/Notes')).toBe(withFolder);
	expect(composeAddFolder(withFolder, 'relative')).toBe(withFolder);
	const restricted = composeFileRestriction(withFolder, true);
	expect(restricted).toEqual({ restricted: true, folders: ['~/Notes'] });
	expect(composeRemoveFolder(restricted, '~/Notes')).toEqual({ restricted: true, folders: [] });
});
