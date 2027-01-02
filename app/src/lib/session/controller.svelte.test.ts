import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { flushSync } from 'svelte';
import { SessionController } from './controller.svelte';
import { PRELOAD_FRESH_MS } from './preload.js';
import { announcedDemos } from '#lib/jobs/lesson-demos.svelte.js';
import {
	COMPOSER_DRAFTS_STORAGE_KEY,
	readComposerDraft,
	saveComposerDraft,
	sessionDraftKey
} from './composer-drafts.js';
import { markLeaving, unmarkLeaving } from './leaving-sessions.js';
import * as api from '#lib/api/client.js';
import { live } from '#lib/api/live.svelte.js';
import { models } from '#lib/models/catalog.svelte.js';
import { rewindPreview } from './revert-fixtures.js';
import { emptyDraft, toggleDontKnow, toggleOption } from '#lib/questions/question-core.js';
import { questionBatch, questionResult } from '#lib/questions/question-fixtures.js';
import {
	ack,
	call,
	conclude,
	dismissed,
	pose,
	problemArguments
} from '#lib/practice/practice-fixtures.js';
vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	dismissQuestion: vi.fn(),
	getJobs: vi.fn(),
	getExtractionStatus: async () => [],
	getSideChats: async () => ({ threads: [], answering: {} }),
	askSideChat: vi.fn(),
	getSessionCoverage: vi.fn(),
	getSettings: async () => ({}),
	steerSession: vi.fn(),
	setArtifactView: vi.fn(),
	abortSession: vi.fn(),
	getSession: vi.fn(),
	postInput: vi.fn(),
	streamTurn: vi.fn(),
	uploadImage: vi.fn(),
	getImage: vi.fn(),
	previewRewind: vi.fn(),
	rewindSession: vi.fn()
}));
const record = (
	entries: api.Entry[] = [],
	busy = false,
	kind: api.SessionKind = 'teach'
): api.SessionDetail => ({
	side_segments: { by_entry: {}, entry_points: {}, current: null },
	id: 'one',
	title: 'Lesson',
	kind,
	entries,
	turn_in_flight: busy,
	turn_error: null
});
let controller: SessionController;
beforeEach(() => {
	announcedDemos.clear();
	localStorage.removeItem(COMPOSER_DRAFTS_STORAGE_KEY);
	vi.mocked(api.getSession).mockReset().mockResolvedValue(record());
	vi.mocked(api.getJobs).mockReset().mockResolvedValue({ jobs: [], turn_in_flight: false });
	vi.mocked(api.steerSession).mockReset().mockResolvedValue();
	vi.mocked(api.setArtifactView).mockReset().mockResolvedValue();
	vi.mocked(api.dismissQuestion).mockReset().mockResolvedValue(false);
	vi.mocked(api.postInput).mockReset().mockResolvedValue();
	vi.mocked(api.streamTurn).mockReset().mockResolvedValue(true);
	vi.mocked(api.rewindSession).mockReset().mockResolvedValue(null);
	vi.mocked(api.getImage)
		.mockReset()
		.mockResolvedValue(new Blob([new Uint8Array(4)], { type: 'image/png' }));
	controller = new SessionController('one', undefined, 1, 20);
});
afterEach(() => controller.dispose());
test('refused_send_restores_draft_and_opens_setup', async () => {
	await controller.load();
	controller.draft = 'Algebra';
	vi.mocked(api.postInput).mockRejectedValue(
		new api.ApiError(503, 'models_not_configured', 'missing')
	);
	await controller.send();
	expect(controller.draft).toBe('Algebra');
	expect(controller.setupOpen).toBe(true);
	expect(controller.busy).toBe(false);
	expect(controller.entries).toEqual([]);
});
const demoEntry = (id: string, title: string): api.Entry => ({
	kind: 'marker',
	entry_id: id,
	marker_type: 'subagent-steer',
	content: 'Model-facing note',
	display: true,
	details: { kind: 'demo', job_id: id, result: { title, html: `<p>${title}</p>` } }
});

test.each(['teach', 'practice', 'chat'] as const)(
	'only_a_teaching_session_lists_its_demos_not_a_%s_session',
	async (kind) => {
		vi.mocked(api.getSession).mockResolvedValue(record([demoEntry('d1', 'Slope')], false, kind));
		await controller.load();
		expect(controller.lessonDemos?.list.map((demo) => demo.title) ?? null).toEqual(
			kind === 'teach' ? ['Slope'] : null
		);
	}
);

test('a_demo_delivered_live_joins_the_list_as_one_arrival_and_a_reload_makes_none', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([]));
	await controller.load();
	const demos = controller.lessonDemos!;
	expect(demos.list).toEqual([]);
	vi.mocked(api.getSession).mockResolvedValue(record([demoEntry('d1', 'Slope')]));
	await controller.synchronize();
	expect(demos.takeArrival(false)).toEqual({ tabAppeared: true });
	vi.mocked(api.getSession).mockResolvedValue(
		record([demoEntry('d1', 'Slope'), demoEntry('d2', 'Orbit')])
	);
	await controller.synchronize();
	expect(demos.list.map((demo) => demo.title)).toEqual(['Orbit', 'Slope']);
	const reopened = new SessionController('one', undefined, 1, 20);
	await reopened.load();
	expect(reopened.lessonDemos?.takeArrival(false)).toBeNull();
	reopened.dispose();
});

test('send_to_teacher_from_a_demo_sends_its_text_as_a_message_also_while_a_question_is_open', async () => {
	vi.mocked(api.getSession).mockResolvedValue(
		record([demoEntry('d1', 'Slope'), questionBatch('q1')])
	);
	await controller.load();
	expect(controller.pendingQuestion).toBeDefined();
	controller.sendDemoError('The demo "Slope" threw an error: boom');
	await vi.waitFor(() => expect(api.postInput).toHaveBeenCalledOnce());
	expect(api.postInput).toHaveBeenCalledWith('one', {
		type: 'text',
		text: 'The demo "Slope" threw an error: boom'
	});
});

test('saved_entries_merge_only_by_append_and_live_updates_replace_their_slot', async () => {
	const user: api.Entry = { kind: 'user', entry_id: 'u', text: 'Why?' };
	vi.mocked(api.getSession).mockResolvedValue(record([user], true));
	vi.mocked(api.streamTurn).mockImplementation(async (_, receive) => {
		for (const text of ['A', 'Answer'])
			receive({
				type: 'message_update',
				message: {
					kind: 'assistant',
					entry_id: 'a',
					parts: [{ type: 'text', text }],
					stop_reason: 'stop'
				}
			});
		expect(controller.entries).toHaveLength(2);
		controller.adoptRecord(record([]));
		expect(controller.entries[0]).toEqual(user);
		vi.mocked(api.getSession).mockResolvedValue(record([user, controller.entries[1]]));
		return true;
	});
	await controller.load();
	await expect.poll(() => controller.busy).toBe(false);
	expect(controller.entries).toHaveLength(2);
});
test('a_refetch_keeps_the_objects_of_unchanged_entries_and_takes_changed_ones', async () => {
	const user: api.Entry = { kind: 'user', entry_id: 'u', text: 'Why?' };
	const marker: api.Entry = {
		kind: 'marker',
		entry_id: 'm',
		marker_type: 'plan-block',
		content: 'Plan',
		display: true
	};
	vi.mocked(api.getSession).mockResolvedValue(record([user, marker]));
	await controller.load();
	const [first, second] = controller.entries;
	vi.mocked(api.getSession).mockResolvedValue(
		record([{ ...user }, { ...marker, content: 'Revised plan' }])
	);
	await controller.refresh();
	expect(controller.entries[0]).toBe(first);
	expect(controller.entries[1]).not.toBe(second);
	expect(controller.entries[1]).toMatchObject({ content: 'Revised plan' });
});
test('early_stream_end_recovers_once_without_resending_input', async () => {
	await controller.load();
	vi.mocked(api.getSession).mockResolvedValue(record([], true));
	vi.mocked(api.streamTurn).mockResolvedValue(false);
	await controller.attach();
	expect(api.streamTurn).toHaveBeenCalledTimes(2);
	expect(api.postInput).not.toHaveBeenCalled();
	expect(controller.error).toBe('The connection dropped before the turn completed.');
});
test('a_dropped_network_waits_and_reattaches_without_failing_the_turn', async () => {
	await controller.load();
	const wait = vi.spyOn(live, 'wait').mockResolvedValue();
	vi.mocked(api.getSession).mockResolvedValue(record([], true));
	vi.mocked(api.streamTurn)
		.mockRejectedValueOnce(new TypeError('Failed to fetch'))
		.mockRejectedValueOnce(new TypeError('Failed to fetch'))
		.mockImplementationOnce(async () => {
			vi.mocked(api.getSession).mockResolvedValue(record([], false));
			return true;
		});
	await controller.attach();
	expect(api.streamTurn).toHaveBeenCalledTimes(3);
	expect(wait.mock.calls.map(([attempt]) => attempt)).toEqual([0, 1]);
	expect(controller.error).toBeNull();
	expect(controller.busy).toBe(false);
	wait.mockRestore();
});
test('leaving_the_lesson_while_reconnecting_opens_no_new_stream', async () => {
	await controller.load();
	const wait = vi.spyOn(live, 'wait').mockImplementation(async () => controller.dispose());
	vi.mocked(api.getSession).mockResolvedValue(record([], true));
	vi.mocked(api.streamTurn).mockRejectedValue(new TypeError('Failed to fetch'));
	await controller.attach();
	expect(api.streamTurn).toHaveBeenCalledOnce();
	wait.mockRestore();
});
test('a_refetch_that_hits_a_dropped_network_shows_no_error', async () => {
	await controller.load();
	vi.mocked(api.getSession).mockRejectedValue(new TypeError('Failed to fetch'));
	await controller.synchronize();
	expect(controller.error).toBeNull();
});
test('a_server_error_still_fails_the_turn_instead_of_waiting', async () => {
	await controller.load();
	const wait = vi.spyOn(live, 'wait').mockResolvedValue();
	vi.mocked(api.getSession).mockResolvedValue(record([], true));
	vi.mocked(api.streamTurn).mockRejectedValue(new api.ApiError(500, undefined, 'boom'));
	await controller.attach();
	expect(wait).not.toHaveBeenCalled();
	expect(controller.error).toBe('boom');
	wait.mockRestore();
});
test('conflict_polls_and_retries_the_same_input', async () => {
	controller.dispose();
	controller = new SessionController('one', undefined, 1, 5_000);
	await controller.load();
	controller.draft = 'Why?';
	vi.mocked(api.postInput)
		.mockRejectedValueOnce(new api.ApiError(409, undefined, 'busy'))
		.mockResolvedValue();
	await controller.send();
	expect(api.postInput).toHaveBeenCalledTimes(2);
	expect(vi.mocked(api.postInput).mock.calls[0][1]).toEqual(
		vi.mocked(api.postInput).mock.calls[1][1]
	);
});
test('retry_preserves_todays_unsent_draft', async () => {
	await controller.load();
	controller.draft = 'Unsent';
	await controller.send('retry');
	expect(controller.draft).toBe('Unsent');
	expect(api.postInput).toHaveBeenCalledWith('one', { type: 'retry' });
});

test('conflict_wait_has_a_bound_and_restores_the_draft', async () => {
	await controller.load();
	controller.draft = 'Keep me';
	vi.mocked(api.postInput).mockRejectedValue(new api.ApiError(409, undefined, 'busy'));
	vi.mocked(api.getSession).mockResolvedValue(record([], true));
	await controller.send();
	expect(api.postInput).toHaveBeenCalledOnce();
	expect(controller.draft).toBe('Keep me');
	expect(controller.error).toBe('busy');
	expect(controller.busy).toBe(false);
});
test('saved_provider_failure_is_visible_after_server_restart', async () => {
	vi.mocked(api.getSession).mockResolvedValue(
		record([
			{
				kind: 'assistant',
				entry_id: 'a',
				parts: [],
				stop_reason: 'error',
				error_text: 'Provider failed'
			}
		])
	);
	await controller.load();
	expect(controller.error).toBe('Provider failed');
});

test('unusable_model_opens_menu_with_reason_and_keeps_the_draft', async () => {
	await controller.load();
	controller.draft = 'Keep me';
	vi.mocked(api.postInput).mockRejectedValue(
		new api.ApiError(503, 'model_unavailable', 'unavailable', 'Sign in again.')
	);
	await controller.send();
	expect(controller.draft).toBe('Keep me');
	expect(controller.modelMenuOpen).toBe(true);
	expect(controller.notice).toBe('Sign in again.');
	expect(controller.error).toBeNull();
	expect(controller.entries).toEqual([]);
});

test('refused_retry_keeps_the_saved_failure_visible_and_opens_the_model_menu', async () => {
	vi.mocked(api.getSession).mockResolvedValue(
		record([
			{
				kind: 'assistant',
				entry_id: 'a',
				parts: [],
				stop_reason: 'error',
				error_text: 'Provider failed'
			}
		])
	);
	await controller.load();
	vi.mocked(api.postInput).mockRejectedValue(
		new api.ApiError(503, 'model_unavailable', 'unavailable', 'Sign in again.')
	);
	await controller.send('retry');
	expect(controller.error).toBe('Provider failed');
	expect(controller.modelMenuOpen).toBe(true);
	expect(controller.notice).toBe('Sign in again.');
});

test('mount_continues_an_answer_saved_without_its_reaction_once', async () => {
	const entries = [questionBatch('one'), questionResult('one')];
	vi.mocked(api.getSession).mockResolvedValue(record(entries));
	await controller.load();
	expect(api.postInput).toHaveBeenCalledExactlyOnceWith('one', { type: 'continue' });
});

test('sync_does_not_automatically_retry_a_failed_continuation', async () => {
	const entries = [questionBatch('one'), questionResult('one')];
	vi.mocked(api.getSession).mockResolvedValue(record(entries));
	vi.mocked(api.postInput).mockRejectedValue(new Error('Network unavailable'));
	await controller.load();
	await controller.synchronize();
	expect(api.postInput).toHaveBeenCalledOnce();
});

test('a_turn_merges_all_responses_and_keeps_their_saved_results_in_order', async () => {
	const first = questionBatch('invalid');
	const last = { ...questionBatch('replacement'), entry_id: 'replacement-message' };
	const invalid = { ...questionResult('invalid'), is_error: true };
	vi.mocked(api.getSession).mockResolvedValue(record([], true));
	vi.mocked(api.streamTurn).mockImplementation(async (_, receive) => {
		receive({ type: 'message_start', message: { ...first, parts: [] } });
		receive({ type: 'message_end', message: first });
		receive({ type: 'message_start', message: { ...last, parts: [] } });
		expect(controller.entries).toHaveLength(2);
		expect(controller.streamingEntryId).toBe(last.entry_id);
		receive({ type: 'message_end', message: last });
		vi.mocked(api.getSession).mockResolvedValue(record([first, invalid, last]));
		return true;
	});
	await controller.load();
	await expect.poll(() => controller.busy).toBe(false);
	expect(controller.entries).toEqual([first, invalid, last]);
	expect(controller.pendingQuestion?.toolCallId).toBe('replacement');
});

const probeDone: api.Entry[] = [
	{
		kind: 'assistant',
		entry_id: 'assess',
		stop_reason: 'stop',
		parts: [{ type: 'tool_call', tool_call_id: 'probe', tool_name: 'probe_done', arguments: {} }]
	},
	{
		kind: 'tool_result',
		entry_id: 'ack',
		tool_call_id: 'probe',
		tool_name: 'probe_done',
		is_error: false,
		text: 'Recorded',
		details: { ok: true }
	}
];

test('a_saved_probe_assessment_leaves_the_handoff_to_the_server', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record(probeDone));
	await controller.load();
	await controller.synchronize();
	expect(api.postInput).not.toHaveBeenCalled();
});

test('mount_attaches_to_a_running_turn_then_follows_the_server_started_handoff', async () => {
	const marker = {
		kind: 'marker',
		entry_id: 'handoff',
		marker_type: 'probe-handoff',
		content: 'Plan',
		display: true
	} as const;
	vi.mocked(api.getSession)
		.mockResolvedValueOnce(record(probeDone, true))
		.mockResolvedValueOnce(record([...probeDone, marker], true))
		.mockResolvedValueOnce(record([...probeDone, marker]));
	await controller.load();
	await expect.poll(() => controller.busy).toBe(false);
	expect(api.streamTurn).toHaveBeenCalledTimes(2);
	expect(api.postInput).not.toHaveBeenCalled();
});

test('saved_plan_is_baseline_and_each_new_successful_plan_opens_only_once', async () => {
	const onPlan = vi.fn();
	controller.onNewPlan = onPlan;
	const planResult = (id: string, title: string): api.ToolResult => ({
		kind: 'tool_result',
		entry_id: id,
		tool_call_id: 'plan',
		tool_name: 'plan_init',
		is_error: false,
		text: 'Plan',
		details: { ok: true, tree: { nodes: [{ id: 'slope', title }], edges: [], version: 1 } }
	});
	const first = planResult('first', 'First');
	controller.adoptRecord(record([first]));
	expect(onPlan).not.toHaveBeenCalled();
	expect(controller.plan?.nodes[0]?.title).toBe('First');

	const next = planResult('second', 'Revised');
	vi.mocked(api.getSession).mockResolvedValue(record([first, next]));
	vi.mocked(api.streamTurn).mockImplementation(async (_, receive) => {
		receive({
			type: 'message_end',
			message: {
				kind: 'assistant',
				entry_id: 'rewrite',
				stop_reason: 'stop',
				parts: []
			},
			results: [next]
		});
		expect(controller.plan?.nodes[0]?.title).toBe('Revised');
		expect(onPlan).toHaveBeenCalledOnce();
		return true;
	});
	await controller.attach();
	expect(onPlan).toHaveBeenCalledOnce();
});

const compacting = (entries: api.Entry[]): api.SessionDetail => ({
	...record(entries),
	compacting: true
});

test('submissions_wait_while_the_session_compacts', async () => {
	const entries = [questionBatch('one')];
	vi.mocked(api.getSession).mockResolvedValue(compacting(entries));
	await controller.load();
	controller.draft = 'Hello';
	await controller.send();
	await controller.send('retry');
	await controller.answerQuestion(
		controller.pendingQuestion!,
		{ kind: 'quiz' } as never,
		emptyDraft()
	);
	await controller.retryQuestion({ toolCallId: 'one', messageId: 'a', contentIndex: 0, key: 'k' });
	expect(controller.compacting).toBe(true);
	expect(api.postInput).not.toHaveBeenCalled();
	expect(controller.draft).toBe('Hello');
});

test('a_saved_answer_continues_only_after_compaction_ends', async () => {
	const entries = [questionBatch('one'), questionResult('one')];
	vi.mocked(api.getSession).mockResolvedValue(compacting(entries));
	await controller.load();
	expect(api.postInput).not.toHaveBeenCalled();
	vi.mocked(api.getSession).mockResolvedValue(record(entries));
	await controller.synchronize();
	expect(api.postInput).toHaveBeenCalledExactlyOnceWith('one', { type: 'continue' });
});

test('dismissal_stays_available_while_the_session_compacts', async () => {
	vi.mocked(api.getSession).mockResolvedValue(compacting([questionBatch('one')]));
	await controller.load();
	await controller.dismissPending(controller.pendingQuestion!);
	expect(api.dismissQuestion).toHaveBeenCalledOnce();
});

test('a_pending_question_and_continuation_ignore_a_compaction_marker_at_the_end', async () => {
	const marker: api.Entry = {
		kind: 'marker',
		entry_id: 'c',
		marker_type: 'compaction',
		content: 'Summary',
		display: true
	};
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('one'), marker]));
	await controller.load();
	expect(controller.pendingQuestion?.toolCallId).toBe('one');
	vi.mocked(api.getSession).mockResolvedValue(
		record([questionBatch('one'), questionResult('one'), marker])
	);
	await controller.synchronize();
	expect(api.postInput).toHaveBeenCalledExactlyOnceWith('one', { type: 'continue' });
});

test('a_failure_behind_a_compaction_marker_shows_but_cannot_retry', async () => {
	const failed: api.Entry = {
		kind: 'assistant',
		entry_id: 'a',
		parts: [],
		stop_reason: 'error',
		error_text: 'Provider failed'
	};
	const marker: api.Entry = {
		kind: 'marker',
		entry_id: 'c',
		marker_type: 'compaction',
		content: 'Summary',
		display: true
	};
	vi.mocked(api.getSession).mockResolvedValue(record([failed, marker]));
	await controller.load();
	expect(controller.error).toBe('Provider failed');
	expect(controller.retryBlocked).toBe(true);
	vi.mocked(api.getSession).mockResolvedValue(record([marker, failed]));
	await controller.synchronize();
	expect(controller.retryBlocked).toBe(false);
});

test('text_steers_while_busy_and_sends_normally_when_idle', async () => {
	await controller.load();
	controller.busy = true;
	controller.draft = 'Use a bike';
	await controller.send();
	expect(api.steerSession).toHaveBeenCalledWith(
		'one',
		expect.stringMatching(/^steer_/),
		'Use a bike',
		[],
		[]
	);
	expect(api.postInput).not.toHaveBeenCalled();
	expect(controller.draft).toBe('');
	controller.busy = false;
	controller.draft = 'Next example';
	await controller.send();
	expect(api.postInput).toHaveBeenCalledWith('one', { type: 'text', text: 'Next example' });
});

test('a_raced_steer_409_falls_back_to_a_normal_send', async () => {
	await controller.load();
	controller.busy = true;
	controller.draft = 'Use a bike';
	vi.mocked(api.steerSession).mockRejectedValueOnce(new api.ApiError(409, 'not_running', 'Ended'));
	await controller.send();
	expect(api.postInput).toHaveBeenCalledExactlyOnceWith('one', {
		type: 'text',
		text: 'Use a bike'
	});
	expect(controller.queuedSteers).toEqual([]);
});

test('queued_steer_clears_when_context_update_lands_it', async () => {
	await controller.load();
	controller.busy = true;
	controller.draft = 'Use a bike';
	await controller.send();
	const [steer] = controller.queuedSteers;
	expect(steer?.text).toBe('Use a bike');
	const entry: api.Entry = { kind: 'user', entry_id: steer!.id, text: steer!.text };
	vi.mocked(api.streamTurn).mockImplementation(async (_, receive) => {
		receive({ type: 'context_update', entries: [entry] });
		expect(controller.queuedSteers).toEqual([]);
		expect(controller.entries).toEqual([entry]);
		receive({ type: 'context_update', entries: [entry] });
		expect(controller.entries).toEqual([entry]);
		vi.mocked(api.getSession).mockResolvedValue(record([entry]));
		return true;
	});
	await controller.attach();
});

test('a_context_update_lands_before_the_response_that_reads_it', async () => {
	const ask = { ...questionBatch('about-figure'), entry_id: 'ask' };
	const figure: api.Entry = {
		kind: 'marker',
		entry_id: 'steer_visual',
		marker_type: 'subagent-steer',
		content: 'Figure ready',
		display: true
	};
	let liveOrder: (string | undefined)[] = [];
	vi.mocked(api.getSession).mockResolvedValue(record([], true));
	vi.mocked(api.streamTurn).mockImplementation(async (_, receive) => {
		receive({ type: 'message_start', message: { ...ask, parts: [] } });
		receive({ type: 'context_update', entries: [figure] });
		receive({ type: 'message_update', message: ask });
		liveOrder = controller.entries.map((entry) => entry.entry_id);
		receive({ type: 'message_end', message: ask });
		vi.mocked(api.getSession).mockResolvedValue(record([figure, ask]));
		return true;
	});
	await controller.load();
	await expect.poll(() => controller.busy).toBe(false);
	expect(liveOrder).toEqual([figure.entry_id, ask.entry_id]);
});

test('invert_switch_writes_the_silent_view_and_survives_record_reload', async () => {
	await controller.load();
	controller.setInverted('steer_demo', true);
	expect(api.setArtifactView).toHaveBeenCalledWith('one', 'steer_demo', true);
	expect(controller.record?.artifact_views).toEqual({ steer_demo: true });
	vi.mocked(api.getSession).mockResolvedValue({
		...record(),
		artifact_views: { steer_demo: true }
	});
	await controller.synchronize();
	expect(controller.record?.artifact_views?.steer_demo).toBe(true);
});

test('reloading_an_open_problem_shows_it_without_a_continue_turn', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record(pose(), false, 'practice'));
	await controller.load();
	expect(api.postInput).not.toHaveBeenCalled();
	expect(controller.activeProblem?.toolCallId).toBe('p1');
	expect(controller.nextReady).toBe(false);
});

test('thinking_targets_the_active_problem_and_a_refusal_restores_the_draft', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record(pose(), false, 'practice'));
	await controller.load();
	controller.thinkingDraft = '  2x, by the power rule  ';
	vi.mocked(api.postInput).mockRejectedValueOnce(new api.ApiError(400, undefined, 'refused'));
	await controller.sendThinking();
	expect(api.postInput).toHaveBeenCalledWith('one', {
		type: 'thinking',
		text: '2x, by the power rule',
		problem_call_id: 'p1'
	});
	expect(controller.thinkingDraft).toBe('  2x, by the power rule  ');
});

test('refused_thinking_preserves_edits_made_while_sending', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record(pose(), false, 'practice'));
	await controller.load();
	controller.thinkingDraft = '2x';
	vi.mocked(api.postInput).mockImplementationOnce(async () => {
		controller.thinkingDraft += ' by the power rule';
		throw new api.ApiError(400, undefined, 'refused');
	});
	await controller.sendThinking();
	expect(controller.thinkingDraft).toBe('2x by the power rule');
});

test('accepted_thinking_clears_the_submitted_draft', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record(pose(), false, 'practice'));
	await controller.load();
	controller.thinkingDraft = '2x';
	await controller.sendThinking();
	expect(controller.thinkingDraft).toBe('');
});

test('next_is_offered_between_problems_and_sends_the_next_input', async () => {
	vi.mocked(api.getSession).mockResolvedValue(
		record([...pose(), ...conclude()], false, 'practice')
	);
	await controller.load();
	expect(controller.activeProblem).toBeUndefined();
	expect(controller.nextReady).toBe(true);
	await controller.sendNext();
	expect(api.postInput).toHaveBeenCalledWith('one', { type: 'next' });
});

test('a_fresh_practice_session_and_a_teaching_session_never_offer_next', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([], false, 'practice'));
	await controller.load();
	expect(controller.nextReady).toBe(false);
	controller.adoptRecord(record([...pose(), ...conclude()], false, 'teach'));
	expect(controller.nextReady).toBe(false);
	expect(controller.activeProblem).toBeUndefined();
});

test('a_failed_first_pose_still_offers_the_next_problem', async () => {
	vi.mocked(api.getSession).mockResolvedValue(
		record([pose()[0], ack('p1', 'problem', { is_error: true })], false, 'practice')
	);
	await controller.load();
	expect(controller.activeProblem).toBeUndefined();
	expect(controller.nextReady).toBe(true);
});

test('discarding_a_problem_sends_its_call_id_and_aborts_a_parked_turn', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record(pose(), false, 'practice'));
	vi.mocked(api.dismissQuestion).mockResolvedValue(true);
	vi.mocked(api.abortSession).mockResolvedValue();
	await controller.load();
	controller.thinkingDraft = 'half done';
	await controller.dismissProblem(controller.activeProblem!);
	expect(api.dismissQuestion).toHaveBeenCalledWith(
		'one',
		{ problem_call_id: 'p1' },
		expect.anything()
	);
	expect(api.abortSession).toHaveBeenCalledWith('one');
	expect(controller.thinkingDraft).toBe('');
	vi.mocked(api.getSession).mockResolvedValue(record([...pose(), dismissed()], false, 'practice'));
	await controller.refresh();
	expect(controller.activeProblem).toBeUndefined();
	expect(controller.nextReady).toBe(true);
});

test('a_refused_problem_discard_keeps_the_draft', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record(pose(), false, 'practice'));
	vi.mocked(api.dismissQuestion).mockRejectedValueOnce(new api.ApiError(400, undefined, 'refused'));
	await controller.load();
	controller.thinkingDraft = 'half done';
	await controller.dismissProblem(controller.activeProblem!);
	expect(controller.thinkingDraft).toBe('half done');
});

test('a_streamed_pose_is_the_active_problem_before_it_is_saved', async () => {
	let liveCallId: string | undefined;
	vi.mocked(api.getSession).mockResolvedValue(
		record([{ kind: 'user', entry_id: 'u', text: 'Practice' }], true, 'practice')
	);
	vi.mocked(api.streamTurn).mockImplementation(async (_, receive) => {
		receive({
			type: 'message_end',
			message: call('p1', 'problem', problemArguments),
			results: [ack('p1', 'problem')]
		});
		receive({
			type: 'message_update',
			message: { kind: 'assistant', entry_id: 'next', parts: [], stop_reason: 'stop' }
		});
		liveCallId = controller.activeProblem?.toolCallId;
		vi.mocked(api.getSession).mockResolvedValue(record(pose(), false, 'practice'));
		return true;
	});
	await controller.load();
	await expect.poll(() => controller.busy).toBe(false);
	expect(liveCallId).toBe('p1');
});
test('a_replacement_problem_is_not_discarded_by_a_dismissal_confirmed_for_the_old_one', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record(pose('p1'), false, 'practice'));
	await controller.load();
	const opened = controller.activeProblem!;
	controller.thinkingDraft = 'about p1';
	controller.adoptRecord(
		record([...pose('p1'), ...conclude('c1'), ...pose('p2')], false, 'practice')
	);
	expect(controller.activeProblem?.toolCallId).toBe('p2');
	expect(controller.thinkingDraft).toBe('');
	await controller.dismissProblem(opened);
	expect(api.dismissQuestion).not.toHaveBeenCalled();
	expect(controller.activeProblem?.toolCallId).toBe('p2');
});

test('a_fast_turn_that_lands_a_new_messages_question_does_not_mark_was_question', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('one')]));
	await controller.load();
	expect(controller.questionArrival.wasQuestion).toBe(false);
	vi.mocked(api.getSession).mockResolvedValue(
		record([
			questionBatch('one'),
			questionResult('one'),
			{ ...questionBatch('two'), entry_id: 'b' }
		])
	);
	await controller.answerQuestion(
		controller.pendingQuestion!,
		{ kind: 'quiz' } as never,
		emptyDraft()
	);
	expect(controller.pendingQuestion?.toolCallId).toBe('two');
	expect(controller.questionArrival.wasQuestion).toBe(false);
});

test('a_sibling_question_in_the_same_message_marks_was_question_until_the_batch_clears', async () => {
	const batch = questionBatch('one', 'two', 'three');
	vi.mocked(api.getSession).mockResolvedValue(record([batch]));
	await controller.load();
	expect(controller.questionArrival.wasQuestion).toBe(false);
	const afterOne = record([batch, questionResult('one')]);
	controller.adoptRecord(afterOne);
	expect(controller.pendingQuestion?.toolCallId).toBe('two');
	expect(controller.questionArrival.wasQuestion).toBe(true);
	controller.adoptRecord(afterOne);
	expect(controller.questionArrival.wasQuestion).toBe(true);
	controller.adoptRecord(record([batch, questionResult('one'), questionResult('two')]));
	expect(controller.pendingQuestion?.toolCallId).toBe('three');
	expect(controller.questionArrival.wasQuestion).toBe(true);
	controller.adoptRecord(
		record([batch, questionResult('one'), questionResult('two'), questionResult('three')])
	);
	expect(controller.pendingQuestion).toBeUndefined();
	expect(controller.questionArrival.wasQuestion).toBe(false);
});

const quote: api.FileReference = { path: '/n/a.pdf', name: 'a.pdf', page: 3, quote: 'Entropy' };

test('references_are_capped_at_five_and_identical_ones_are_not_repeated', async () => {
	await controller.load();
	controller.addReference(quote);
	controller.addReference({ ...quote });
	expect(controller.pendingReferences).toEqual([quote]);
	for (let page = 4; page < 9; page++) controller.addReference({ ...quote, page });
	expect(controller.pendingReferences).toHaveLength(5);
	expect(controller.canAddReference).toBe(false);
	controller.removeReference(0);
	expect(controller.pendingReferences).toHaveLength(4);
});

test('a_send_carries_references_and_a_refused_send_restores_them', async () => {
	await controller.load();
	controller.draft = 'Explain this';
	controller.addReference(quote);
	vi.mocked(api.postInput).mockRejectedValueOnce(new api.ApiError(400, undefined, 'refused'));
	await controller.send();
	expect(api.postInput).toHaveBeenCalledWith('one', {
		type: 'text',
		text: 'Explain this',
		references: [quote]
	});
	expect(controller.pendingReferences).toEqual([quote]);
	await controller.send();
	expect(controller.pendingReferences).toEqual([]);
});

test('a_mid_turn_steer_carries_references_and_a_failed_steer_restores_them', async () => {
	await controller.load();
	controller.busy = true;
	controller.draft = 'Use this';
	controller.addReference(quote);
	vi.mocked(api.steerSession).mockRejectedValueOnce(new api.ApiError(400, undefined, 'bad'));
	await controller.send();
	expect(api.steerSession).toHaveBeenCalledWith(
		'one',
		expect.stringMatching(/^steer_/),
		'Use this',
		[quote],
		[]
	);
	expect(controller.pendingReferences).toEqual([quote]);
	expect(controller.draft).toBe('Use this');
	await controller.send();
	expect(controller.pendingReferences).toEqual([]);
});

const other: api.FileReference = { path: '/n/b.pdf', name: 'b.pdf', page: 1, quote: 'Heat' };

test('a_failed_send_keeps_what_was_typed_while_it_was_in_flight', async () => {
	await controller.load();
	controller.draft = 'Explain this';
	controller.addReference(quote);
	vi.mocked(api.postInput).mockImplementationOnce(async () => {
		controller.draft = 'And this';
		controller.addReference(other);
		throw new api.ApiError(400, undefined, 'refused');
	});
	await controller.send();
	expect(controller.draft).toBe('Explain this\n\nAnd this');
	expect(controller.pendingReferences).toEqual([quote, other]);
});

test('a_failed_steer_keeps_what_was_typed_while_it_was_in_flight', async () => {
	await controller.load();
	controller.busy = true;
	controller.draft = 'Use this';
	controller.addReference(quote);
	vi.mocked(api.steerSession).mockImplementationOnce(async () => {
		controller.draft = 'Newer';
		controller.addReference(other);
		throw new api.ApiError(400, undefined, 'bad');
	});
	await controller.send();
	expect(controller.draft).toBe('Use this\n\nNewer');
	expect(controller.pendingReferences).toEqual([quote, other]);
});

test('a_steer_409_resend_leaves_a_newer_draft_untouched', async () => {
	await controller.load();
	controller.busy = true;
	controller.draft = 'Use this';
	controller.addReference(quote);
	vi.mocked(api.steerSession).mockImplementationOnce(async () => {
		controller.draft = 'Newer';
		controller.addReference(other);
		throw new api.ApiError(409, 'not_running', 'Ended');
	});
	await controller.send();
	expect(api.postInput).toHaveBeenCalledWith('one', {
		type: 'text',
		text: 'Use this',
		references: [quote]
	});
	expect(controller.draft).toBe('Newer');
	expect(controller.pendingReferences).toEqual([other]);
});

const quotes = (count: number, offset = 0): api.FileReference[] =>
	Array.from({ length: count }, (_, index) => ({ ...quote, page: offset + index + 1 }));

async function expectOverflowKeptThenTrimmedAndSent(first: api.FileReference[]) {
	expect(controller.pendingReferences).toHaveLength(10);
	expect(controller.pendingReferences.slice(0, 5)).toEqual(first);
	vi.mocked(api.postInput).mockClear();
	vi.mocked(api.steerSession).mockClear();
	await controller.send();
	expect(api.postInput).not.toHaveBeenCalled();
	expect(api.steerSession).not.toHaveBeenCalled();
	while (controller.pendingReferences.length > 5) controller.removeReference(5);
	await controller.send();
	expect(api.postInput).toHaveBeenCalledTimes(1);
	expect(controller.pendingReferences).toEqual([]);
}

test('a_failed_send_keeps_every_quote_and_blocks_sending_until_trimmed_to_five', async () => {
	await controller.load();
	controller.draft = 'Explain';
	const first = quotes(5);
	first.forEach((reference) => controller.addReference(reference));
	vi.mocked(api.postInput).mockImplementationOnce(async () => {
		quotes(5, 10).forEach((reference) => controller.addReference(reference));
		throw new api.ApiError(400, undefined, 'refused');
	});
	await controller.send();
	await expectOverflowKeptThenTrimmedAndSent(first);
});

test('a_failed_steer_keeps_every_quote_and_blocks_sending_until_trimmed_to_five', async () => {
	await controller.load();
	controller.busy = true;
	controller.draft = 'Use';
	const first = quotes(5);
	first.forEach((reference) => controller.addReference(reference));
	vi.mocked(api.steerSession).mockImplementationOnce(async () => {
		quotes(5, 10).forEach((reference) => controller.addReference(reference));
		throw new api.ApiError(400, undefined, 'bad');
	});
	await controller.send();
	controller.busy = false;
	await expectOverflowKeptThenTrimmedAndSent(first);
});

test('a_failed_409_steer_fallback_keeps_every_quote_and_blocks_sending_until_trimmed', async () => {
	await controller.load();
	controller.busy = true;
	controller.draft = 'Use';
	const first = quotes(5);
	first.forEach((reference) => controller.addReference(reference));
	vi.mocked(api.steerSession).mockImplementationOnce(async () => {
		quotes(5, 10).forEach((reference) => controller.addReference(reference));
		throw new api.ApiError(409, 'not_running', 'Ended');
	});
	vi.mocked(api.postInput).mockRejectedValueOnce(new api.ApiError(400, undefined, 'refused'));
	await controller.send();
	controller.busy = false;
	await expectOverflowKeptThenTrimmedAndSent(first);
});

const lessonQuote: api.LessonReference = { entry_id: 'tutor', quote: 'Priors update' };
const lessonQuotes = (count: number): api.LessonReference[] =>
	Array.from({ length: count }, (_, index) => ({ ...lessonQuote, quote: `Quote ${index}` }));
const questionAnswer = (): api.QuestionAnswer => ({
	kind: 'quiz',
	question_text: 'Which number is even?',
	dont_know: false,
	answers: [],
	answered_at: 'now'
});

test('a_lesson_quote_goes_to_the_composer_and_is_sent_with_the_message', async () => {
	await controller.load();
	controller.draft = 'Why?';
	controller.addReference(lessonQuote);
	controller.addReference({ ...lessonQuote });
	expect(controller.pendingReferences).toEqual([lessonQuote]);
	await controller.send();
	expect(api.postInput).toHaveBeenCalledWith('one', {
		type: 'text',
		text: 'Why?',
		references: [lessonQuote]
	});
	expect(controller.pendingReferences).toEqual([]);
});

test('an_open_question_takes_the_quotes_and_the_composer_keeps_its_own', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('q1')]));
	await controller.load();
	controller.pendingReferences = [quote];
	controller.addReference(lessonQuote);
	expect(controller.activeReferences).toEqual([lessonQuote]);
	expect(controller.pendingReferences).toEqual([quote]);
	expect(controller.dockFocusToken).toBe(1);
	expect(controller.composerFocusToken).toBe(0);
	controller.removeReference(0);
	expect(controller.activeReferences).toEqual([]);
	expect(controller.pendingReferences).toEqual([quote]);
});

test('the_quote_limit_is_per_field', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('q1')]));
	await controller.load();
	controller.pendingReferences = quotes(5);
	lessonQuotes(6).forEach((reference) => controller.addReference(reference));
	expect(controller.activeReferences).toHaveLength(5);
	expect(controller.canAddReference).toBe(false);
	expect(controller.pendingReferences).toHaveLength(5);
});

test('a_question_answer_carries_its_quotes_and_a_refused_answer_keeps_them', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('q1')]));
	await controller.load();
	const pending = controller.pendingQuestion!;
	controller.addReference(lessonQuote);
	vi.mocked(api.postInput).mockRejectedValueOnce(new api.ApiError(400, undefined, 'refused'));
	await controller.answerQuestion(pending, questionAnswer(), emptyDraft());
	expect(api.postInput).toHaveBeenCalledWith('one', {
		type: 'answer',
		tool_call_id: 'q1',
		answer: { ...questionAnswer(), answered_at: expect.any(String), references: [lessonQuote] }
	});
	expect(controller.activeReferences).toEqual([lessonQuote]);
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('q1'), questionResult('q1')]));
	await controller.answerQuestion(pending, questionAnswer(), emptyDraft());
	expect(controller.activeReferences).toEqual([]);
});

test('an_accepted_answer_forgets_the_quotes_even_before_the_next_question', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('q1', 'q2')]));
	await controller.load();
	controller.addReference(lessonQuote);
	vi.mocked(api.getSession).mockResolvedValue(
		record([questionBatch('q1', 'q2'), questionResult('q1')])
	);
	await controller.answerQuestion(controller.pendingQuestion!, questionAnswer(), emptyDraft());
	expect(controller.pendingQuestion?.toolCallId).toBe('q2');
	expect(controller.activeReferences).toEqual([]);
});

test('dismissing_a_question_forgets_its_quotes', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('q1')]));
	await controller.load();
	controller.addReference(lessonQuote);
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('q1'), questionResult('q1')]));
	await controller.dismissPending(controller.pendingQuestion!);
	expect(controller.activeReferences).toEqual([]);
	expect(controller.pendingReferences).toEqual([]);
});

test('a_problems_thinking_carries_its_quotes_and_keeps_them_when_refused', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record(pose(), false, 'practice'));
	await controller.load();
	controller.thinkingDraft = '2x';
	controller.addReference(lessonQuote);
	vi.mocked(api.postInput).mockRejectedValueOnce(new api.ApiError(400, undefined, 'refused'));
	await controller.sendThinking();
	expect(api.postInput).toHaveBeenCalledWith('one', {
		type: 'thinking',
		text: '2x',
		problem_call_id: 'p1',
		references: [lessonQuote]
	});
	expect(controller.activeReferences).toEqual([lessonQuote]);
	await controller.sendThinking();
	expect(controller.activeReferences).toEqual([]);
	expect(controller.pendingReferences).toEqual([]);
});

test('discarding_a_problem_forgets_its_quotes', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record(pose(), false, 'practice'));
	await controller.load();
	controller.addReference(lessonQuote);
	vi.mocked(api.getSession).mockResolvedValue(record([...pose(), dismissed()], false, 'practice'));
	await controller.dismissProblem(controller.activeProblem!);
	expect(controller.activeReferences).toEqual([]);
});

const stored: api.UserImage = { sha256: 'f'.repeat(64), extension: 'png', width: 9, height: 9 };

test('an_image_only_message_is_sent_with_its_images_and_leaves_the_composer', async () => {
	await controller.load();
	controller.images.addUploaded([stored]);
	await controller.send();
	expect(api.postInput).toHaveBeenCalledWith('one', { type: 'text', text: '', images: [stored] });
	expect(controller.images.items).toEqual([]);
});

test('a_refused_send_puts_the_images_back_in_the_composer', async () => {
	await controller.load();
	controller.draft = 'Look';
	controller.images.addUploaded([stored]);
	vi.mocked(api.postInput).mockRejectedValue(new api.ApiError(400, undefined, 'refused'));
	await controller.send();
	expect(controller.images.uploaded).toEqual([stored]);
	expect(controller.draft).toBe('Look');
});

test('nothing_is_sent_while_an_image_uploads_or_when_the_model_takes_no_images', async () => {
	await controller.load();
	controller.images.items.push({ id: 'x', name: 'x.png', status: 'uploading' });
	await controller.send();
	expect(api.postInput).not.toHaveBeenCalled();
	controller.images.clear();
	controller.images.addUploaded([stored]);
	controller.record = {
		...record(),
		model_account: 'acct',
		model_id: 'text-only',
		thinking_level: null
	};
	models.catalog = {
		accounts: [
			{
				account: { id: 'acct' },
				models: [{ id: 'text-only', name: 'Text', accepts_images: false }]
			}
		],
		slots: {}
	} as never;
	expect(controller.acceptsImages).toBe(false);
	await controller.send();
	expect(api.postInput).not.toHaveBeenCalled();
	models.reset();
});

test('a_mid_turn_steer_carries_images_and_a_failed_steer_restores_them', async () => {
	await controller.load();
	controller.busy = true;
	controller.images.addUploaded([stored]);
	vi.mocked(api.steerSession).mockRejectedValueOnce(new api.ApiError(400, undefined, 'bad'));
	await controller.send();
	expect(api.steerSession).toHaveBeenCalledWith(
		'one',
		expect.stringMatching(/^steer_/),
		'',
		[],
		[stored]
	);
	expect(controller.images.uploaded).toEqual([stored]);
	await controller.send();
	expect(controller.images.items).toEqual([]);
});

test('a_raced_steer_409_sends_the_images_as_a_normal_message', async () => {
	await controller.load();
	controller.busy = true;
	controller.images.addUploaded([stored]);
	vi.mocked(api.steerSession).mockRejectedValueOnce(new api.ApiError(409, 'not_running', 'Ended'));
	await controller.send();
	expect(api.postInput).toHaveBeenCalledExactlyOnceWith('one', {
		type: 'text',
		text: '',
		images: [stored]
	});
	expect(controller.images.items).toEqual([]);
});

function useModels(accepts: boolean) {
	models.catalog = {
		accounts: [
			{
				account: { id: 'acct' },
				models: [{ id: 'picked', name: 'Picked', accepts_images: accepts }]
			}
		],
		slots: {}
	} as never;
}
const runningOn = (running: boolean | null): api.SessionDetail => ({
	...record([], true),
	model_account: 'acct',
	model_id: 'picked',
	thinking_level: null,
	running_accepts_images: running
});

test('a_running_vision_turn_keeps_images_allowed_after_switching_to_a_text_only_model', async () => {
	await controller.load();
	useModels(false);
	controller.busy = true;
	controller.adoptRecord(runningOn(true));
	expect(controller.acceptsImages).toBe(false);
	expect(controller.composerAcceptsImages).toBe(true);
	controller.images.addUploaded([stored]);
	await controller.send();
	expect(api.steerSession).toHaveBeenCalledWith(
		'one',
		expect.stringMatching(/^steer_/),
		'',
		[],
		[stored]
	);
	controller.busy = false;
	controller.adoptRecord({ ...runningOn(null), turn_in_flight: false });
	expect(controller.composerAcceptsImages).toBe(false);
	models.reset();
});

test('a_running_text_only_turn_refuses_images_after_switching_to_a_vision_model', async () => {
	await controller.load();
	useModels(true);
	controller.busy = true;
	controller.adoptRecord(runningOn(false));
	expect(controller.acceptsImages).toBe(true);
	expect(controller.composerAcceptsImages).toBe(false);
	controller.images.addUploaded([stored]);
	await controller.send();
	expect(api.steerSession).not.toHaveBeenCalled();
	expect(controller.images.uploaded).toEqual([stored]);
	controller.busy = false;
	controller.adoptRecord({ ...runningOn(null), turn_in_flight: false });
	expect(controller.composerAcceptsImages).toBe(true);
	models.reset();
});

test('a_raced_steer_409_keeps_images_in_the_composer_when_the_model_takes_none', async () => {
	await controller.load();
	useModels(false);
	controller.busy = true;
	controller.adoptRecord(runningOn(true));
	controller.images.addUploaded([stored]);
	vi.mocked(api.steerSession).mockRejectedValueOnce(new api.ApiError(409, 'not_running', 'Ended'));
	await controller.send();
	expect(api.postInput).not.toHaveBeenCalled();
	expect(controller.images.uploaded).toEqual([stored]);
	expect(controller.queuedSteers).toEqual([]);
	models.reset();
});
const coverage = {
	total_messages: 2,
	covered_count: 2,
	uncovered_count: 0,
	covered_tokens: 10,
	uncovered_tokens: 0,
	running: false,
	last_folded_at: null,
	failure_reason: null,
	unreadable_reason: null
};
test('refreshing_coverage_resolves_after_the_read_is_applied_to_the_record', async () => {
	await controller.load();
	vi.mocked(api.getSessionCoverage).mockResolvedValue(coverage);
	await controller.refreshCoverage();
	expect(controller.record?.coverage).toEqual(coverage);
});

test('a_late_code_session_snapshot_keeps_the_latest_coverage_read', async () => {
	const snapshot = { ...record([], false, 'code'), coverage: null };
	vi.mocked(api.getSession).mockResolvedValueOnce(snapshot);
	await controller.load();
	const delayed = Promise.withResolvers<api.SessionDetail>();
	vi.mocked(api.getSession).mockReturnValueOnce(delayed.promise);
	const refresh = controller.synchronize();
	vi.mocked(api.getSessionCoverage).mockResolvedValueOnce(coverage);
	await controller.refreshCoverage();
	delayed.resolve({ ...snapshot, title: 'Updated' });
	await refresh;
	expect(controller.record).toMatchObject({ title: 'Updated', coverage });
});

test('a_failed_completion_read_is_polled_every_two_seconds_until_the_ring_settles', async () => {
	await controller.load();
	const coverage = (running: boolean) => ({
		total_messages: 2,
		covered_count: 1,
		uncovered_count: 1,
		covered_tokens: 10,
		uncovered_tokens: 5,
		running,
		last_folded_at: null,
		failure_reason: null,
		unreadable_reason: null
	});
	vi.mocked(api.getSessionCoverage)
		.mockResolvedValueOnce(coverage(true))
		.mockRejectedValueOnce(new Error('503 unavailable'))
		.mockResolvedValue(coverage(false));
	vi.useFakeTimers();
	try {
		await controller.refreshCoverage();
		await controller.refreshCoverage();
		expect(controller.record?.coverage?.running).toBe(true);
		await vi.advanceTimersByTimeAsync(2000);
		expect(controller.record?.coverage?.running).toBe(false);
		const reads = vi.mocked(api.getSessionCoverage).mock.calls.length;
		await vi.advanceTimersByTimeAsync(10000);
		expect(api.getSessionCoverage).toHaveBeenCalledTimes(reads);
	} finally {
		vi.useRealTimers();
	}
});

test('refused_answer_restores_dock_images_for_retry_and_keeps_siblings_separate', async () => {
	const photo = { sha256: 'a'.repeat(64), extension: 'png' as const, width: 10, height: 10 };
	const otherPhoto = { sha256: 'b'.repeat(64), extension: 'png' as const, width: 10, height: 10 };
	const askEntry: api.Entry = {
		kind: 'assistant',
		entry_id: 'a1',
		stop_reason: 'stop',
		parts: [
			{
				type: 'tool_call',
				tool_call_id: 'q1',
				tool_name: 'ask_user_question',
				arguments: { question: 'Explain why', mode: 'text' }
			},
			{
				type: 'tool_call',
				tool_call_id: 'q2',
				tool_name: 'ask_user_question',
				arguments: { question: 'Second question', mode: 'text' }
			}
		]
	};
	const answer: api.QuestionAnswer = {
		kind: 'ask',
		tool: 'ask_user_question',
		question_text: 'Explain why',
		dont_know: false,
		answers: [],
		answered_at: '2026-12-17T00:00:00.000Z'
	};
	const draft = emptyDraft();
	vi.mocked(api.getSession).mockResolvedValue(record([askEntry], false, 'teach'));
	await controller.load();
	const pending = controller.pendingQuestion!;
	const first = controller.dockImagesFor(pending.key);
	const sibling = controller.dockImagesFor(JSON.stringify(['a1', 1, 'q2']));
	first.restore([{ id: 'i1', name: 'a.png', status: 'ready', image: photo }]);
	sibling.restore([{ id: 'i2', name: 'b.png', status: 'ready', image: otherPhoto }]);
	vi.mocked(api.postInput).mockRejectedValueOnce(new api.ApiError(400, undefined, 'refused'));
	await controller.answerQuestion(pending, answer, draft);
	expect(first.items.map((item) => item.image)).toEqual([photo]);
	expect(sibling.items.map((item) => item.image)).toEqual([otherPhoto]);
	vi.mocked(api.postInput).mockResolvedValueOnce(undefined);
	await controller.answerQuestion(pending, answer, draft);
	expect(api.postInput).toHaveBeenLastCalledWith(
		'one',
		expect.objectContaining({
			type: 'answer',
			tool_call_id: 'q1',
			answer: expect.objectContaining({ images: [photo] })
		})
	);
	expect(first.items).toEqual([]);
	expect(sibling.items.map((item) => item.image)).toEqual([otherPhoto]);
});

test('attach_to_active_input_routes_to_composer_question_and_practice_and_enforces_limits', async () => {
	const uploaded = { sha256: 'c'.repeat(64), extension: 'png' as const, width: 10, height: 10 };
	vi.mocked(api.uploadImage).mockResolvedValue(uploaded);
	const png = (name: string) => new File([new Uint8Array([1, 2, 3])], name, { type: 'image/png' });

	vi.mocked(api.getSession).mockResolvedValue(record([], false, 'teach'));
	await controller.load();
	expect(controller.attachToActiveInput([png('one.png')])).toEqual({
		ok: true,
		target: 'composer'
	});
	expect(controller.images.items).toHaveLength(1);

	for (let i = 0; i < 4; i++) {
		expect(controller.attachToActiveInput([png(`extra-${i}.png`)])).toEqual({
			ok: true,
			target: 'composer'
		});
	}
	expect(controller.attachToActiveInput([png('sixth.png')])).toEqual({
		ok: false,
		reason: 'At most 5 images per message.'
	});

	const askEntry: api.Entry = {
		kind: 'assistant',
		entry_id: 'a-q',
		stop_reason: 'stop',
		parts: [
			{
				type: 'tool_call',
				tool_call_id: 'q-dock',
				tool_name: 'ask_user_question',
				arguments: { question: 'Show your steps', mode: 'text' }
			}
		]
	};
	vi.mocked(api.getSession).mockResolvedValue(record([askEntry], false, 'teach'));
	await controller.load();
	expect(controller.attachToActiveInput([png('q.png')])).toEqual({ ok: true, target: 'question' });
	expect(controller.dockImagesFor(controller.pendingQuestion!.key).items).toHaveLength(1);

	const practice = new SessionController('two', undefined, 1, 5_000);
	const noVision = new SessionController('three', undefined, 1, 5_000);
	try {
		vi.mocked(api.getSession).mockResolvedValue(record(pose('p-dock'), false, 'practice'));
		await practice.load();
		expect(practice.attachToActiveInput([png('p.png')])).toEqual({ ok: true, target: 'practice' });
		expect(practice.dockImagesFor('p-dock').items).toHaveLength(1);

		vi.mocked(api.getSession).mockResolvedValue({
			...record([], true, 'teach'),
			running_accepts_images: false
		});
		await noVision.load();
		expect(noVision.attachToActiveInput([png('no-vision.png')])).toEqual({
			ok: false,
			reason: 'Current model does not accept images'
		});
	} finally {
		practice.dispose();
		noVision.dispose();
	}
});

test('images_for_side_chat_join_the_open_thread_and_are_refused_without_one', async () => {
	vi.mocked(api.uploadImage).mockResolvedValue({
		sha256: 'd'.repeat(64),
		extension: 'png',
		width: 10,
		height: 10
	});
	const drawing = new File([new Uint8Array([1])], 'd.png', { type: 'image/png' });
	vi.mocked(api.getSession).mockResolvedValue(record([], false, 'teach'));
	await controller.load();
	expect(controller.attachToSideChat([drawing])).toEqual({
		ok: false,
		reason: 'Side chat opens once the lesson has started.'
	});

	controller.side.open('a-1');
	expect(controller.attachToSideChat([drawing])).toEqual({ ok: true, target: 'side-chat' });
	expect(controller.side.segmentId).toBe('a-1');
	expect(controller.side.images.items).toHaveLength(1);
	expect(controller.attachToSideChat(Array(5).fill(drawing))).toEqual({
		ok: false,
		reason: 'At most 5 images per message.'
	});

	vi.mocked(api.getSession).mockResolvedValue(record([], false, 'code'));
	await controller.load();
	expect(controller.attachToSideChat([drawing])).toEqual({
		ok: false,
		reason: 'Code sessions do not have Side Chat.'
	});
});

const image: api.UserImage = { sha256: 'a'.repeat(64), extension: 'png', width: 1, height: 1 };
const reply = { ...questionBatch(), parts: [{ type: 'text' as const, text: 'Partial' }] };
const learner = (id: string, text: string): Extract<api.Entry, { kind: 'user' }> => ({
	kind: 'user',
	entry_id: id,
	text
});
const answerOf = (id: string, details: Partial<api.QuestionAnswer> = {}) =>
	questionResult(id, {
		kind: 'quiz',
		question_text: 'Which number is even?',
		dont_know: false,
		answers: [{ index: 1, label: 'Two', value: 'two' }],
		confidence: 50,
		thinking: 'It halves',
		correct: true,
		answered_at: '2026-12-17T00:00:00Z',
		...details
	} as never);
/** Load `before`, then serve `after` as the history one rewind later. */
async function loadThenRewind(before: api.Entry[], after: api.Entry[]) {
	vi.mocked(api.getSession).mockResolvedValue(record(before));
	await controller.load();
	vi.mocked(api.rewindSession).mockImplementation(async () => {
		vi.mocked(api.getSession).mockResolvedValue({
			...record(after),
			rewinds: 1,
			awaiting_learner: true
		});
		return null;
	});
}

test('a_reverted_message_replaces_the_unsent_message_it_warned_about', async () => {
	const quote = { entry_id: 'u1', text: 'quoted' } as unknown as api.Reference;
	const sent = { ...learner('u2', 'Second'), images: [image], references: [quote] } as api.Entry;
	await loadThenRewind([learner('u1', 'First'), sent], [learner('u1', 'First')]);
	controller.draft = 'Typed';
	controller.addReference({ entry_id: 'u1', text: 'unsent quote' } as unknown as api.Reference);
	controller.images.addUploaded([{ ...image, sha256: 'b'.repeat(64) }, image]);
	expect(controller.unsentLosses('u2')).toEqual(['Your unsent message (text, 1 quote, 2 images)']);
	expect(controller.draft).toBe('Typed');
	expect(await controller.revert('u2', 'v', 'r')).toBeNull();
	expect(controller.entries.map((entry) => entry.entry_id)).toEqual(['u1']);
	expect(controller.draft).toBe('Second');
	expect(controller.images.uploaded).toEqual([image]);
	expect(controller.pendingReferences).toEqual([quote]);
	expect(api.postInput).not.toHaveBeenCalled();
});
test('a_reverted_answer_and_its_later_siblings_reopen_as_ungraded_drafts', async () => {
	const batch = questionBatch('q1', 'q2', 'q3');
	const first = answerOf('q1');
	const before = [batch, first, answerOf('q2'), answerOf('q3', { thinking: 'Third' })];
	await loadThenRewind(before, [batch, first]);
	await controller.revert('result-q2', 'v', 'r');
	const [second, third] = controller.questionCalls;
	expect([second!.toolCallId, third!.toolCallId]).toEqual(['q2', 'q3']);
	const draft = controller.getQuestionDraft(second!.key)!;
	const picked = [...draft.selection.selected].map((i) => second!.question!.options[i]!.value);
	expect(picked).toEqual(['two']);
	expect(draft).toMatchObject({ thinking: 'It halves', confidenceIndex: 2 });
	expect(controller.getQuestionDraft(third!.key)?.thinking).toBe('Third');
});
test('a_dismissed_question_reopens_empty', async () => {
	const batch = questionBatch('q1');
	await loadThenRewind([batch, answerOf('q1', { dismissed: true, answers: [] })], [batch]);
	await controller.revert('result-q1', 'v', 'r');
	expect(controller.pendingQuestion?.toolCallId).toBe('q1');
	expect(controller.getQuestionDraft(controller.pendingQuestion!.key)).toBeUndefined();
});
test('a_record_from_before_the_rewind_cannot_bring_the_history_back', async () => {
	const before = [learner('u1', 'First'), learner('u2', 'Second')];
	await loadThenRewind(before, [learner('u1', 'First')]);
	await controller.revert('u2', 'v', 'r');
	controller.adoptRecord(record(before));
	expect(controller.entries).toHaveLength(1);
});
test('a_changed_history_returns_the_new_preview_and_restores_nothing', async () => {
	await loadThenRewind([learner('u1', 'First')], []);
	const preview = rewindPreview({ version: 'v2', messages: 3 });
	vi.mocked(api.rewindSession).mockResolvedValue(preview);
	expect(await controller.revert('u1', 'v', 'r')).toEqual(preview);
	expect(controller.entries).toHaveLength(1);
	expect(controller.draft).toBe('');
});
test('a_failed_refresh_after_a_committed_revert_keeps_the_input_for_the_next_read', async () => {
	await loadThenRewind([learner('u1', 'First')], []);
	vi.mocked(api.getSession).mockRejectedValueOnce(new api.ApiError(503, undefined, 'offline'));
	await expect(controller.revert('u1', 'v', 'r')).rejects.toThrow('offline');
	await controller.refresh();
	expect(controller.draft).toBe('First');
	expect(api.rewindSession).toHaveBeenCalledTimes(1);
});

test('a_revert_whose_reply_was_lost_still_restores_the_input', async () => {
	await loadThenRewind([learner('u1', 'First')], []);
	vi.mocked(api.rewindSession).mockRejectedValueOnce(new TypeError('Failed to fetch'));
	await expect(controller.revert('u1', 'v', 'r')).rejects.toThrow('Failed to fetch');
	controller.adoptRecord({ ...record([]), rewinds: 1, awaiting_learner: true });
	expect(controller.draft).toBe('First');
	await controller.revert('u1', 'v', 'r');
	expect(controller.draft).toBe('First');
});
/** Confirm a revert that the server commits but whose reply is lost; the returned call delivers the history. */
async function loseTheReply(entryId: string, after: api.Entry[]) {
	vi.mocked(api.rewindSession).mockRejectedValueOnce(new TypeError('Failed to fetch'));
	await expect(controller.revert(entryId, 'v', 'r')).rejects.toThrow('Failed to fetch');
	return () => controller.adoptRecord({ ...record(after), rewinds: 1, awaiting_learner: true });
}
const added: api.UserImage = { ...image, sha256: 'b'.repeat(64) };
const quoteOf = (quote: string) => ({ entry_id: 'u1', quote }) as api.Reference;

test('work_added_after_a_lost_revert_reply_joins_the_restored_message', async () => {
	const sent = { ...learner('u2', 'Second'), images: [image], references: [quoteOf('old')] };
	await loadThenRewind([learner('u1', 'First'), sent], [learner('u1', 'First')]);
	controller.draft = 'Confirmed';
	const deliver = await loseTheReply('u2', [learner('u1', 'First')]);
	expect(controller.draft).toBe('Confirmed');
	controller.draft = 'Written since';
	controller.addReference(quoteOf('new'));
	controller.images.addUploaded([added]);
	deliver();
	expect(controller.draft).toBe('Second\n\nWritten since');
	expect(controller.pendingReferences).toEqual([quoteOf('old'), quoteOf('new')]);
	expect(controller.images.uploaded).toEqual([image, added]);
	deliver();
	expect(controller.draft).toBe('Second\n\nWritten since');
});
test('a_quote_or_image_alone_added_after_a_lost_revert_reply_is_kept', async () => {
	await loadThenRewind([learner('u1', 'First')], []);
	controller.images.addUploaded([image]);
	const deliver = await loseTheReply('u1', []);
	controller.images.addUploaded([added]);
	deliver();
	expect(controller.draft).toBe('First');
	expect(controller.images.uploaded).toEqual([image, added]);
});
test('a_confirmed_draft_left_alone_is_still_replaced_after_a_lost_revert_reply', async () => {
	await loadThenRewind([learner('u1', 'First')], []);
	controller.draft = 'Confirmed';
	controller.images.addUploaded([image]);
	const deliver = await loseTheReply('u1', []);
	deliver();
	expect(controller.draft).toBe('First');
	expect(controller.images.uploaded).toEqual([]);
});
test('confirming_again_after_a_lost_reply_replaces_the_newly_listed_work', async () => {
	await loadThenRewind([learner('u1', 'First')], []);
	await loseTheReply('u1', []);
	controller.draft = 'Written since';
	expect(controller.unsentLosses('u1')).toEqual(['Your unsent message (text)']);
	await controller.revert('u1', 'v', 'r2');
	expect(controller.draft).toBe('First');
});
test('an_answer_continued_after_a_lost_revert_reply_moves_to_the_composer', async () => {
	await loadThenRewind([learner('u1', 'First'), questionBatch('q1')], []);
	const { key } = controller.pendingQuestion!;
	controller.openDraft = { ...emptyDraft(), thinking: 'Half' };
	const deliver = await loseTheReply('u1', []);
	controller.openDraft = { ...emptyDraft(), thinking: 'Half an idea' };
	controller.addReference(quoteOf('new'));
	let finish!: (stored: api.UserImage) => void;
	vi.mocked(api.uploadImage).mockReturnValue(new Promise((resolve) => (finish = resolve)));
	controller.dockImagesFor(key).add([new File(['x'], 'a.png', { type: 'image/png' })]);
	deliver();
	expect(controller.pendingQuestion).toBeUndefined();
	expect(controller.draft).toBe('First\n\nHalf an idea');
	expect(controller.pendingReferences).toEqual([quoteOf('new')]);
	expect(controller.images.uploading).toBe(true);
	finish(added);
	await expect.poll(() => controller.images.uploaded).toEqual([added]);
});
test('an_answer_left_alone_after_a_lost_revert_reply_goes_with_its_question', async () => {
	await loadThenRewind([learner('u1', 'First'), questionBatch('q1')], []);
	controller.openDraft = { ...emptyDraft(), thinking: 'Half' };
	const deliver = await loseTheReply('u1', []);
	deliver();
	expect(controller.draft).toBe('First');
});
test('restored_images_past_the_limit_block_sending_until_removed', async () => {
	const five = Array.from({ length: 5 }, (_, i) => ({ ...image, sha256: `${i}`.repeat(64) }));
	await loadThenRewind([{ ...learner('u1', 'First'), images: five }], []);
	const deliver = await loseTheReply('u1', []);
	controller.images.addUploaded([added]);
	deliver();
	expect(controller.images.excess).toBe(1);
	await controller.send();
	expect(api.postInput).not.toHaveBeenCalled();
	controller.images.remove(controller.images.items[0]!.id);
	await controller.send();
	expect(api.postInput).toHaveBeenCalledOnce();
});
test('extracting_first_is_sent_only_when_the_learner_asked', async () => {
	await loadThenRewind([learner('u1', 'First')], []);
	vi.mocked(api.rewindSession).mockRejectedValueOnce(
		new api.ApiError(409, 'extraction_failed', 'Nothing was deleted.')
	);
	controller.draft = 'Typed';
	await expect(controller.revert('u1', 'v', 'r', true)).rejects.toThrow('Nothing was deleted.');
	expect(controller.draft).toBe('Typed');
	expect(controller.entries).toHaveLength(1);
	await controller.revert('u1', 'v', 'r');
	expect(vi.mocked(api.rewindSession).mock.calls.map((call) => call[4])).toEqual([true, false]);
	expect(controller.draft).toBe('First');
});
test('a_session_waiting_after_a_rewind_does_not_continue_by_itself', async () => {
	const answered = [questionBatch('q1'), answerOf('q1')];
	vi.mocked(api.getSession).mockResolvedValue({
		...record(answered),
		rewinds: 1,
		awaiting_learner: true
	});
	await controller.load();
	expect(api.postInput).not.toHaveBeenCalled();
});
test('reverting_a_queued_message_returns_it_and_leaves_the_reply_running', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([learner('u1', 'First')], true));
	let receive!: (event: api.TurnEvent) => void;
	vi.mocked(api.streamTurn).mockImplementation((_id, listen) => {
		receive = listen;
		return new Promise(() => {});
	});
	await controller.load();
	controller.draft = 'And this';
	await controller.send();
	const [steer] = controller.queuedSteers;
	receive({ type: 'message_update', message: { ...reply, entry_id: 'live' } });
	controller.draft = 'Typed since';
	expect(controller.unsentLosses(steer!.id)).toEqual(['Your unsent message (text)']);
	vi.mocked(api.rewindSession).mockImplementation(async () => {
		vi.mocked(api.getSession).mockResolvedValue({
			...record([learner('u1', 'First')], true),
			rewinds: 1
		});
		return null;
	});
	await controller.revert(steer!.id, 'v', 'r');
	expect(controller.queuedSteers).toEqual([]);
	expect(controller.draft).toBe('And this');
	expect(controller.busy).toBe(true);
	expect(controller.entries.map((entry) => entry.entry_id)).toEqual(['u1', 'live']);
	expect(vi.mocked(api.streamTurn).mock.calls.map(([, , signal]) => signal.aborted)).toEqual([
		false
	]);
});
test('reverting_a_landed_steer_drops_the_live_reply_and_its_stream', async () => {
	const saved = [learner('u1', 'First')];
	vi.mocked(api.getSession).mockResolvedValue(record(saved, true));
	let receive!: (event: api.TurnEvent) => void;
	vi.mocked(api.streamTurn).mockImplementationOnce((_id, listen, signal) => {
		receive = listen;
		return new Promise((_, reject) =>
			signal.addEventListener('abort', () => reject(new DOMException('', 'AbortError')))
		);
	});
	await controller.load();
	const steer = learner('steer_1', 'And this');
	receive({ type: 'context_update', entries: [steer] });
	receive({ type: 'message_update', message: { ...reply, entry_id: 'live' } });
	expect(controller.entries).toHaveLength(3);
	vi.mocked(api.rewindSession).mockImplementation(async () => {
		vi.mocked(api.getSession).mockResolvedValue({
			...record(saved),
			rewinds: 1,
			awaiting_learner: true
		});
		return null;
	});
	await controller.revert('steer_1', 'v', 'r');
	receive({ type: 'message_end', message: { ...reply, entry_id: 'live' } });
	expect(controller.entries).toEqual(saved);
	expect(controller.queuedSteers).toEqual([]);
	expect(controller.draft).toBe('And this');
	await expect.poll(() => controller.busy).toBe(false);
	expect(controller.entries).toEqual(saved);
	expect(api.postInput).not.toHaveBeenCalled();
});
test('an_open_question_is_warned_about_only_when_the_revert_deletes_it', async () => {
	const before = [learner('u1', 'First'), questionBatch('q1', 'q2'), answerOf('q1')];
	await loadThenRewind(before, before.slice(0, 2));
	const second = controller.pendingQuestion!;
	expect(controller.unsentLosses('u1')).toEqual([]);
	controller.openDraft = { ...emptyDraft(), thinking: 'Half an idea' };
	controller.dockImagesFor(second.key).addUploaded([image]);
	controller.addReference({ entry_id: 'a', text: 'quoted' } as unknown as api.Reference);
	controller.draft = 'Composer text';
	expect(controller.unsentLosses('u1')).toEqual([
		'Your unsent message (text)',
		'Your unsent answer to the open question (answer, 1 quote, 1 image)'
	]);
	expect(controller.unsentLosses('result-q1')).toEqual([]);
	await controller.revert('result-q1', 'v', 'r');
	expect(controller.pendingQuestion?.toolCallId).toBe('q1');
	expect(controller.getQuestionDraft(second.key)?.thinking).toBe('Half an idea');
	expect(controller.dockImagesFor(second.key).uploaded).toEqual([image]);
	expect(controller.draft).toBe('Composer text');
});
test('unsent_side_questions_are_warned_about_when_their_segment_goes', async () => {
	const tutor = { ...questionBatch(), entry_id: 'segment' };
	const kept = [learner('u0', 'Zero'), { ...tutor, entry_id: 'kept' }];
	await loadThenRewind([...kept, learner('u1', 'First'), tutor], kept);
	controller.side.open('kept');
	controller.side.setDraft('Stays');
	controller.side.open('segment', 'A passage');
	controller.side.setDraft('Goes');
	expect(controller.unsentLosses('u1')).toEqual([
		'Unsent side questions in deleted side threads (text, 1 quote)'
	]);
	await controller.revert('u1', 'v', 'r');
	expect(controller.side.openSegment).toBeUndefined();
	expect(controller.side.pendingQuote).toBeUndefined();
	controller.side.open('kept');
	expect(controller.side.draft).toBe('Stays');
});
test('reverted_practice_work_replaces_the_work_typed_since_on_its_problem', async () => {
	const thinking: api.Entry = {
		kind: 'marker',
		entry_id: 't1',
		marker_type: 'practice-thinking',
		content: 'My work',
		display: true,
		details: { problem_call_id: 'p1', text: 'My work' }
	};
	const open = pose('p1');
	vi.mocked(api.getSession).mockResolvedValue(record([...open, thinking], false, 'practice'));
	await controller.load();
	vi.mocked(api.rewindSession).mockImplementation(async () => {
		vi.mocked(api.getSession).mockResolvedValue({
			...record(open, false, 'practice'),
			rewinds: 1
		});
		return null;
	});
	controller.thinkingDraft = 'Typed since';
	controller.dockImagesFor('p1').addUploaded([image]);
	controller.draft = 'Composer text';
	expect(controller.unsentLosses('t1')).toEqual([
		'Your unsent work on the problem (text, 1 image)'
	]);
	await controller.revert('t1', 'v', 'r');
	expect(controller.thinkingDraft).toBe('My work');
	expect(controller.dockImagesFor('p1').uploaded).toEqual([]);
	expect(controller.draft).toBe('Composer text');
});
test('practice_work_added_after_a_lost_revert_reply_joins_the_restored_work', async () => {
	const open = pose('p1');
	const thinking: api.Entry = {
		kind: 'marker',
		entry_id: 't1',
		marker_type: 'practice-thinking',
		content: 'My work',
		display: true,
		details: { problem_call_id: 'p1', text: 'My work', images: [image] }
	};
	vi.mocked(api.getSession).mockResolvedValue(record([...open, thinking], false, 'practice'));
	await controller.load();
	controller.thinkingDraft = 'Confirmed';
	vi.mocked(api.rewindSession).mockRejectedValueOnce(new TypeError('Failed to fetch'));
	await expect(controller.revert('t1', 'v', 'r')).rejects.toThrow('Failed to fetch');
	controller.thinkingDraft = 'Written since';
	controller.addReference(quoteOf('new'));
	controller.dockImagesFor('p1').addUploaded([added]);
	controller.adoptRecord({ ...record(open, false, 'practice'), rewinds: 1 });
	expect(controller.thinkingDraft).toBe('My work\n\nWritten since');
	expect(controller.activeReferences).toEqual([quoteOf('new')]);
	expect(controller.dockImagesFor('p1').uploaded).toEqual([image, added]);
	expect(controller.draft).toBe('');
});
test('reverting_a_plan_revision_shows_the_earlier_plan_without_opening_the_panel', async () => {
	const planResult = (id: string, title: string): api.Entry => ({
		kind: 'tool_result',
		entry_id: id,
		tool_call_id: id,
		tool_name: 'plan_init',
		is_error: false,
		text: 'Plan',
		details: { ok: true, tree: { nodes: [{ id: 'slope', title }], edges: [], version: 1 } }
	});
	const kept = [planResult('first', 'First'), learner('u1', 'Change it')];
	await loadThenRewind([...kept, planResult('second', 'Revised')], [kept[0]!]);
	expect(controller.plan?.nodes[0]?.title).toBe('Revised');
	const onPlan = vi.fn();
	controller.onNewPlan = onPlan;
	await controller.revert('u1', 'v', 'r');
	expect(controller.plan?.nodes[0]?.title).toBe('First');
	expect(onPlan).not.toHaveBeenCalled();
});
test('side_work_added_after_a_lost_main_revert_reply_moves_to_the_composer', async () => {
	const keptSeg = { ...questionBatch(), entry_id: 'kept' };
	const goneSeg = { ...questionBatch(), entry_id: 'gone' };
	const kept = [learner('u0', 'Zero'), keptSeg];
	await loadThenRewind([...kept, learner('u1', 'First'), goneSeg], kept);
	controller.side.open('kept');
	controller.side.setDraft('Unaffected');
	controller.side.open('gone');
	controller.side.setShareWithTutor(false);
	controller.side.setDraft('Confirmed side');
	const deliver = await loseTheReply('u1', kept);
	controller.side.open('gone', 'Quoted from gone');
	controller.side.setDraft('Edited after error');
	let finish!: (stored: api.UserImage) => void;
	vi.mocked(api.uploadImage).mockReturnValue(new Promise((resolve) => (finish = resolve)));
	controller.side.images.add([new File(['x'], 'side.png', { type: 'image/png' })]);
	deliver();
	expect(controller.draft).toBe('First\n\nEdited after error');
	expect(controller.pendingReferences).toEqual([{ entry_id: 'gone', quote: 'Quoted from gone' }]);
	expect(controller.images.uploading).toBe(true);
	expect(api.postInput).not.toHaveBeenCalled();
	finish(added);
	await expect.poll(() => controller.images.uploaded).toEqual([added]);
	controller.side.open('kept');
	expect(controller.side.draft).toBe('Unaffected');
});
test('confirmed_side_work_left_alone_after_a_lost_main_revert_reply_is_not_moved', async () => {
	const goneSeg = { ...questionBatch(), entry_id: 'gone' };
	await loadThenRewind([learner('u1', 'First'), goneSeg], []);
	controller.side.open('gone', 'Confirmed quote');
	controller.side.setDraft('Confirmed side');
	const deliver = await loseTheReply('u1', []);
	deliver();
	expect(controller.draft).toBe('First');
	expect(controller.pendingReferences).toEqual([]);
	expect(controller.images.uploaded).toEqual([]);
});
test('question_selection_dont_know_and_confidence_changes_after_a_lost_reply_move_to_the_composer', async () => {
	const reset = () => {
		controller.dispose();
		controller = new SessionController('one', undefined, 1, 20);
	};
	await loadThenRewind([learner('u1', 'First'), questionBatch('q1')], []);
	const optionLabel = controller.pendingQuestion!.question.options[0]!.label;
	controller.openDraft = {
		...emptyDraft(),
		selection: toggleOption('single-select', emptyDraft().selection, 0)
	};
	const deliverSame = await loseTheReply('u1', []);
	deliverSame();
	expect(controller.draft).toBe('First');

	reset();
	await loadThenRewind([learner('u1', 'First'), questionBatch('q1')], []);
	const deliverPick = await loseTheReply('u1', []);
	controller.openDraft = {
		...emptyDraft(),
		selection: toggleOption('single-select', emptyDraft().selection, 0)
	};
	deliverPick();
	expect(controller.draft).toBe(`First\n\nA. ${optionLabel}`);

	reset();
	await loadThenRewind([learner('u1', 'First'), questionBatch('q1')], []);
	const deliverDontKnow = await loseTheReply('u1', []);
	controller.openDraft = { ...emptyDraft(), selection: toggleDontKnow(emptyDraft().selection) };
	deliverDontKnow();
	expect(controller.draft).toBe("First\n\nI don't know");

	reset();
	await loadThenRewind([learner('u1', 'First'), questionBatch('q1')], []);
	const deliverConfidence = await loseTheReply('u1', []);
	controller.openDraft = { ...emptyDraft(), confidenceIndex: 2 };
	deliverConfidence();
	expect(controller.draft).toBe('First\n\nConfidence: 50%');
});
test('unsent_side_losses_resolve_uuid_threads_by_anchor_and_preserve_lost_reply_edits', async () => {
	const entryUuid = '11111111-1111-4111-8111-111111111111';
	const threadUuid = '22222222-2222-4222-8222-222222222222';
	const unsavedEntry = '33333333-3333-4333-8333-333333333333';
	const segSaved = { ...questionBatch(), entry_id: entryUuid };
	const segUnsaved = { ...questionBatch(), entry_id: unsavedEntry };
	await loadThenRewind([learner('u1', 'First'), segSaved, segUnsaved], []);
	controller.side.threads = [
		{
			id: threadUuid,
			anchor: { entry_id: entryUuid, block_text: '' },
			messages: [],
			share_with_tutor: false
		}
	];
	controller.side.open(entryUuid, 'Saved quote');
	controller.side.setDraft('Saved draft');
	controller.side.images.addUploaded([image]);
	expect(controller.side.threadId).toBe(threadUuid);
	expect(controller.unsentLosses('u1')).toEqual([
		'Unsent side questions in deleted side threads (text, 1 quote, 1 image)'
	]);
	controller.side.open(unsavedEntry);
	controller.side.setDraft('Unsaved draft');
	expect(controller.unsentLosses('u1')).toEqual([
		'Unsent side questions in deleted side threads (text, 1 image)'
	]);

	const deliver = await loseTheReply('u1', []);
	controller.side.open(entryUuid, 'New quote');
	controller.side.setDraft('Edited uuid draft');
	controller.side.threads = [];
	deliver();
	expect(controller.draft).toBe('First\n\nEdited uuid draft');
	expect(controller.pendingReferences).toEqual([{ entry_id: entryUuid, quote: 'New quote' }]);
	expect(controller.images.uploaded).toEqual([image]);
});

test('persists_composer_draft_references_and_images_across_controller_recreation', async () => {
	const image: api.UserImage = { sha256: 'img1', extension: 'png', width: 100, height: 100 };
	const reference: api.Reference = { entry_id: 'e1', quote: 'important point' };
	await controller.load();
	controller.draft = 'Draft message';
	controller.addReference(reference);
	controller.images.addUploaded([image]);
	flushSync();
	controller.dispose();

	controller = new SessionController('one', undefined, 1, 20);
	expect(controller.draft).toBe('Draft message');
	expect(controller.pendingReferences).toEqual([reference]);
	expect(controller.images.uploaded).toEqual([image]);
});

test('an_unsent_answer_survives_leaving_the_lesson_and_goes_once_answered', async () => {
	const image: api.UserImage = { sha256: 'img1', extension: 'png', width: 100, height: 100 };
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('q1')]));
	await controller.load();
	const { key } = controller.pendingQuestion!;
	const selection = toggleOption('single-select', emptyDraft().selection, 1);
	controller.openDraft = { ...emptyDraft(), selection, thinking: 'Half an idea' };
	controller.addReference(quoteOf('kept'));
	controller.dockImagesFor(key).addUploaded([image]);
	flushSync();
	controller.dispose();

	controller = new SessionController('one', undefined, 1, 20);
	flushSync();
	await controller.load();
	expect(controller.openDraft).toMatchObject({ selection, thinking: 'Half an idea' });
	expect(controller.activeReferences).toEqual([quoteOf('kept')]);
	expect(controller.dockImagesFor(key).uploaded).toEqual([image]);

	controller.adoptRecord(record([questionBatch('q1'), questionResult('q1')]));
	flushSync();
	expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();
});

test('an_image_attached_to_an_open_answer_is_saved_without_leaving', async () => {
	const image: api.UserImage = { sha256: 'img1', extension: 'png', width: 100, height: 100 };
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('q1')]));
	await controller.load();
	flushSync();
	const { key } = controller.pendingQuestion!;
	controller.dockImagesFor(key).addUploaded([image]);
	flushSync();
	expect(readComposerDraft(sessionDraftKey('one'))?.docks?.[key]?.images).toEqual([image]);
});

test('unsent_thinking_survives_leaving_the_lesson_and_goes_once_accepted', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record(pose(), false, 'practice'));
	await controller.load();
	controller.thinkingDraft = 'Power rule';
	flushSync();
	controller.dispose();

	controller = new SessionController('one', undefined, 1, 20);
	await controller.load();
	expect(controller.thinkingDraft).toBe('Power rule');
	await controller.sendThinking();
	flushSync();
	expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();
});

test('unsent_side_questions_survive_leaving_the_lesson_with_their_quote_and_share_choice', async () => {
	const image: api.UserImage = { sha256: 'img1', extension: 'png', width: 100, height: 100 };
	const steps = ['s1', 's2'].map((entry_id) => ({ ...questionBatch(), entry_id }));
	vi.mocked(api.getSession).mockResolvedValue(record(steps));
	await controller.load();
	controller.side.open('s1');
	controller.side.setDraft('First thread');
	controller.side.setShareWithTutor(false);
	controller.side.open('s2', 'A passage');
	flushSync();
	controller.side.images.addUploaded([image]);
	flushSync();
	expect(readComposerDraft(sessionDraftKey('one'))?.side?.threads.side_s2?.images).toEqual([image]);
	controller.dispose();

	controller = new SessionController('one', undefined, 1, 20);
	await controller.load();
	expect(controller.side.segmentId).toBe('s2');
	expect(controller.side.pendingQuote).toBe('A passage');
	expect(controller.side.images.uploaded).toEqual([image]);
	controller.side.open('s1');
	expect(controller.side.draft).toBe('First thread');
	expect(controller.side.shareWithTutor).toBe(false);
});

test('a_waiting_passage_keeps_its_share_choice_and_never_moves_to_another_step', async () => {
	const steps = ['s1', 's2'].map((entry_id) => ({ ...questionBatch(), entry_id }));
	vi.mocked(api.getSession).mockResolvedValue({
		...record(steps),
		side_segments: { by_entry: {}, entry_points: {}, current: 's2' }
	});
	await controller.load();
	controller.side.open('s1', 'A passage');
	controller.side.setShareWithTutor(false);
	controller.dispose();

	controller = new SessionController('one', undefined, 1, 20);
	await controller.load();
	expect(controller.side.pendingQuote).toBe('A passage');
	expect(controller.side.shareWithTutor).toBe(false);
	controller.side.openCurrent();
	expect(controller.side.segmentId).toBe('s2');
	expect(controller.side.pendingQuote).toBeUndefined();
});

test('side_drafts_of_a_deleted_step_are_not_restored', async () => {
	saveComposerDraft(sessionDraftKey('one'), {
		text: '',
		references: [],
		images: [],
		side: {
			threads: { side_gone: { text: 'Old', images: [] } },
			quote: { segment: 'gone', text: 'Old passage' }
		}
	});
	controller.dispose();
	controller = new SessionController('one', undefined, 1, 20);
	await controller.load();
	await controller.side.refresh();
	expect(controller.side.pendingQuote).toBeUndefined();
	controller.dispose();
	expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();
});

test('sent_thinking_is_no_draft_after_leaving_unless_the_send_fails', async () => {
	const image: api.UserImage = { sha256: 'img1', extension: 'png', width: 100, height: 100 };
	vi.mocked(api.getSession).mockResolvedValue(record(pose(), false, 'practice'));
	const leaveWhileSending = async (settle: (post: PromiseWithResolvers<void>) => void) => {
		await controller.load();
		controller.thinkingDraft = 'Power rule';
		controller.dockImagesFor('p1').addUploaded([image]);
		flushSync();
		const post = Promise.withResolvers<void>();
		vi.mocked(api.postInput).mockReturnValueOnce(post.promise);
		const sending = controller.sendThinking('ask');
		controller.dispose();
		expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();
		settle(post);
		await sending;
	};
	await leaveWhileSending((post) => post.resolve());
	expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();

	controller = new SessionController('one', undefined, 1, 20);
	await leaveWhileSending((post) => post.reject(new Error('Refused')));
	expect(readComposerDraft(sessionDraftKey('one'))?.docks?.p1).toMatchObject({
		thinking: 'Power rule',
		images: [image]
	});
});

test('only_what_is_typed_during_a_side_send_is_saved_even_after_a_second_enter', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([{ ...questionBatch(), entry_id: 's1' }]));
	await controller.load();
	controller.side.open('s1');
	controller.side.setDraft('Why?');
	vi.mocked(api.askSideChat).mockReturnValueOnce(new Promise(() => {}));
	void controller.side.send();
	expect(await controller.side.send()).toBe(false);
	flushSync();
	expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();
	controller.side.setDraft('Another thought');
	flushSync();
	expect(readComposerDraft(sessionDraftKey('one'))?.side?.threads.side_s1?.text).toBe(
		'Another thought'
	);
});

test('an_accepted_answer_is_no_draft_when_the_next_read_fails', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('q1')]));
	await controller.load();
	const draft = { ...emptyDraft(), thinking: 'Sent' };
	controller.openDraft = draft;
	vi.mocked(api.getSession).mockRejectedValue(new Error('Unreachable'));
	await controller.answerQuestion(controller.pendingQuestion!, questionAnswer(), draft);
	flushSync();
	expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();
});

test('a_sent_side_question_is_no_draft_after_leaving_unless_the_ask_fails', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([{ ...questionBatch(), entry_id: 's1' }]));
	const leaveWhileAsking = async (settle: (ask: PromiseWithResolvers<api.SideThread>) => void) => {
		await controller.load();
		controller.side.open('s1', 'A passage');
		controller.side.setDraft('Why?');
		controller.side.setShareWithTutor(false);
		flushSync();
		const ask = Promise.withResolvers<api.SideThread>();
		vi.mocked(api.askSideChat).mockReturnValueOnce(ask.promise);
		const sending = controller.side.send();
		controller.dispose();
		expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();
		settle(ask);
		await sending;
	};
	await leaveWhileAsking((ask) => ask.resolve({} as api.SideThread));
	expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();

	controller = new SessionController('one', undefined, 1, 20);
	await leaveWhileAsking((ask) => ask.reject(new Error('Refused')));
	expect(readComposerDraft(sessionDraftKey('one'))?.side).toEqual({
		threads: { side_s1: { text: 'Why?', images: [], share: false } },
		quote: { segment: 's1', text: 'A passage' }
	});
});

test('sending_clears_saved_draft_and_failed_send_restores_it', async () => {
	await controller.load();
	controller.draft = 'Will fail first';
	flushSync();
	expect(readComposerDraft(sessionDraftKey('one'))?.text).toBe('Will fail first');

	vi.mocked(api.postInput).mockRejectedValueOnce(new Error('network error'));
	await controller.send();
	flushSync();
	expect(controller.draft).toBe('Will fail first');
	expect(readComposerDraft(sessionDraftKey('one'))?.text).toBe('Will fail first');

	vi.mocked(api.postInput).mockResolvedValueOnce();
	await controller.send();
	flushSync();
	expect(controller.draft).toBe('');
	expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();
});

test('deleting_a_leaving_session_does_not_rewrite_its_draft_on_dispose', async () => {
	await controller.load();
	controller.draft = 'About to be deleted';
	flushSync();
	expect(readComposerDraft(sessionDraftKey('one'))?.text).toBe('About to be deleted');

	markLeaving('one');
	try {
		controller.dispose();
		expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();
	} finally {
		unmarkLeaving('one');
	}
});

test('a_sent_message_is_no_draft_after_leaving_unless_the_send_fails', async () => {
	const leaveWhileSending = async (settle: (post: PromiseWithResolvers<void>) => void) => {
		await controller.load();
		controller.draft = 'On its way';
		flushSync();
		const post = Promise.withResolvers<void>();
		vi.mocked(api.postInput).mockReturnValueOnce(post.promise);
		const sending = controller.send();
		controller.draft = 'Typed since';
		controller.dispose();
		expect(readComposerDraft(sessionDraftKey('one'))?.text).toBe('Typed since');
		settle(post);
		await sending;
	};
	await leaveWhileSending((post) => post.resolve());
	expect(readComposerDraft(sessionDraftKey('one'))?.text).toBe('Typed since');

	controller = new SessionController('one', undefined, 1, 20);
	await leaveWhileSending((post) => post.reject(new Error('Refused')));
	expect(readComposerDraft(sessionDraftKey('one'))?.text).toBe('On its way\n\nTyped since');
});

test('disposing_an_untouched_controller_does_not_erase_another_tabs_draft', async () => {
	await controller.load();
	saveComposerDraft(sessionDraftKey('one'), {
		text: 'Saved by another tab',
		references: [],
		images: []
	});

	controller.dispose();
	expect(readComposerDraft(sessionDraftKey('one'))?.text).toBe('Saved by another tab');
});

test('a_queued_message_is_no_draft_after_leaving_unless_the_steer_fails', async () => {
	vi.mocked(api.getSession).mockResolvedValue(record([], true));
	vi.mocked(api.streamTurn).mockImplementation(() => new Promise(() => {}));
	await controller.load();
	const steers = [Promise.withResolvers<void>(), Promise.withResolvers<void>()];
	for (const { promise } of steers) vi.mocked(api.steerSession).mockReturnValueOnce(promise);
	controller.draft = 'First steer';
	const first = controller.send();
	controller.draft = 'Second steer';
	const second = controller.send();
	flushSync();
	controller.dispose();
	expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();

	steers[0]!.resolve();
	await first;
	expect(readComposerDraft(sessionDraftKey('one'))).toBeUndefined();
	steers[1]!.reject(new Error('Refused'));
	await second;
	expect(readComposerDraft(sessionDraftKey('one'))?.text).toBe('Second steer');
});

test('expired_restored_draft_image_blocks_until_checked_and_drops_from_storage', async () => {
	const image: api.UserImage = { sha256: 'gone1', extension: 'png', width: 100, height: 100 };
	saveComposerDraft(sessionDraftKey('one'), {
		text: 'With expired image',
		references: [],
		images: [image]
	});
	let rejectImage!: (error: unknown) => void;
	vi.mocked(api.getImage).mockImplementationOnce(
		() =>
			new Promise((_resolve, reject) => {
				rejectImage = reject;
			})
	);

	controller.dispose();
	controller = new SessionController('one', undefined, 1, 20);
	expect(controller.images.blocked).toBe(true);
	rejectImage(new api.ApiError(404, 'not_found', 'Not found'));
	await vi.waitFor(() => {
		expect(controller.images.items[0]?.status).toBe('failed');
	});
	flushSync();
	expect(controller.images.blocked).toBe(true);
	expect(readComposerDraft(sessionDraftKey('one'))).toEqual({
		text: 'With expired image',
		references: [],
		images: []
	});
});

const crop = new File([new Uint8Array([1])], 'page-3-area.png', { type: 'image/png' });
const cited: api.FileReference = { path: '/n/a.pdf', name: 'a.pdf', page: 3, quote: null };
const uploadsCrop = () =>
	vi.mocked(api.uploadImage).mockResolvedValue({
		sha256: 'e'.repeat(64),
		extension: 'png',
		width: 10,
		height: 10
	});

test('asking_about_a_picture_attaches_it_and_cites_its_page_in_the_composer', async () => {
	uploadsCrop();
	await controller.load();
	expect(controller.askWithImage(crop, cited)).toEqual({ ok: true, target: 'composer' });
	expect(controller.images.items.map((item) => item.name)).toEqual(['page-3-area.png']);
	expect(controller.pendingReferences).toEqual([cited]);
	expect(api.postInput).not.toHaveBeenCalled();
});

test('asking_about_a_picture_feeds_the_open_question_dock', async () => {
	uploadsCrop();
	vi.mocked(api.getSession).mockResolvedValue(record([questionBatch('one')]));
	await controller.load();
	expect(controller.askWithImage(crop, cited)).toEqual({ ok: true, target: 'question' });
	expect(controller.dockImagesFor(controller.pendingQuestion!.key).items).toHaveLength(1);
	expect(controller.activeReferences).toEqual([cited]);
	expect(controller.images.items).toEqual([]);
});

test('a_refused_picture_adds_no_citation', async () => {
	uploadsCrop();
	await controller.load();
	controller.attachToActiveInput(Array(5).fill(crop));
	expect(controller.askWithImage(crop, cited)).toEqual({
		ok: false,
		reason: 'At most 5 images per message.'
	});
	expect(controller.pendingReferences).toEqual([]);
});

test('a_picture_is_refused_whole_when_five_quotes_already_wait', async () => {
	await controller.load();
	for (let page = 4; page < 9; page++) controller.addReference({ ...cited, page });
	expect(controller.askWithImage(crop, cited)).toEqual({ ok: false, reason: 'Max 5 quotes' });
	expect(controller.images.items).toEqual([]);
});

test('a_side_chat_picture_opens_the_current_step_with_its_source_line', async () => {
	uploadsCrop();
	vi.mocked(api.getSession).mockResolvedValue({
		...record(),
		side_segments: { by_entry: {}, entry_points: {}, current: 'a-2' }
	});
	await controller.load();
	controller.side.open('a-1', 'an older passage');
	expect(controller.sideChatWithImage(crop, '[a.pdf · p. 3]')).toEqual({
		ok: true,
		target: 'side-chat'
	});
	expect(controller.side.segmentId).toBe('a-2');
	expect(controller.side.images.items).toHaveLength(1);
	expect(controller.side.pendingQuote).toBe('[a.pdf · p. 3]');

	controller.side.openCurrent();
	controller.side.pendingQuote = 'kept passage';
	controller.attachToSideChat(Array(4).fill(crop));
	expect(controller.sideChatWithImage(crop, '[a.pdf · p. 4]')).toEqual({
		ok: false,
		reason: 'At most 5 images per message.'
	});
	expect(controller.side.pendingQuote).toBe('kept passage');
	// A refusal leaves a view that follows the lesson still following it.
	expect(controller.side.openSegment).toBeUndefined();
});

test('a_refused_side_chat_picture_leaves_an_older_open_thread_and_its_quote_alone', async () => {
	uploadsCrop();
	vi.mocked(api.getSession).mockResolvedValue({
		...record(),
		side_segments: { by_entry: {}, entry_points: {}, current: 'a-2' }
	});
	await controller.load();
	controller.attachToSideChat(Array(5).fill(crop));
	controller.side.open('a-1', 'an older passage');
	expect(controller.sideChatWithImage(crop, '[a.pdf · p. 3]').ok).toBe(false);
	expect(controller.side.segmentId).toBe('a-1');
	expect(controller.side.pendingQuote).toBe('an older passage');
	expect(controller.side.images.items).toEqual([]);
});

test('a_side_chat_picture_waits_for_the_first_lesson_step', async () => {
	await controller.load();
	expect(controller.sideChatWithImage(crop, '[a.pdf · p. 3]')).toEqual({
		ok: false,
		reason: 'Side chat opens once the lesson has started.'
	});
	expect(controller.side.pendingQuote).toBeUndefined();
});

test('fresh_preloaded_session_skips_refetch_on_load', async () => {
	const fresh = new SessionController('one', { record: record(), loadedAt: Date.now() }, 1, 20);
	try {
		expect(fresh.loading).toBe(false);
		await fresh.load();
		expect(api.getSession).not.toHaveBeenCalled();
	} finally {
		fresh.dispose();
	}
});

test('stale_preloaded_session_renders_immediately_and_resyncs_without_continuing_stale_snapshot', async () => {
	const staleEntries = [questionBatch('one'), questionResult('one')];
	const staleRecord: api.SessionDetail = { ...record(staleEntries), title: 'Old title' };
	const freshReply: api.Entry = {
		kind: 'assistant',
		entry_id: 'a-fresh',
		stop_reason: 'stop',
		parts: [{ type: 'text', text: 'Updated reply' }]
	};
	const freshRecord: api.SessionDetail = {
		...record([...staleEntries, freshReply]),
		title: 'Fresh title'
	};
	let resolveRefresh!: (value: api.SessionDetail) => void;
	vi.mocked(api.getSession).mockImplementation(
		() => new Promise<api.SessionDetail>((resolve) => (resolveRefresh = resolve))
	);

	const stale = new SessionController(
		'one',
		{ record: staleRecord, loadedAt: Date.now() - PRELOAD_FRESH_MS - 500 },
		1,
		20
	);
	try {
		expect(stale.loading).toBe(false);
		expect(stale.record?.title).toBe('Old title');
		await stale.load();
		expect(api.getSession).toHaveBeenCalledTimes(1);
		expect(api.postInput).not.toHaveBeenCalled();
		expect(stale.record?.title).toBe('Old title');

		resolveRefresh(freshRecord);
		await vi.waitFor(() => {
			expect(stale.record?.title).toBe('Fresh title');
		});
		expect(stale.entries.map((entry) => entry.entry_id)).toContain('a-fresh');
		expect(api.postInput).not.toHaveBeenCalled();
	} finally {
		stale.dispose();
	}
});
