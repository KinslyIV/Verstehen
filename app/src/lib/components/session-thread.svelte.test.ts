import { beforeEach, expect, test, vi } from 'vitest';
import '../../routes/layout.css';
import { userEvent } from 'vitest/browser';
import { questionBatch } from '#lib/questions/question-fixtures.js';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import type { Entry } from '#lib/api/client.js';
import { stashOpening } from '#lib/session/opening.js';
import { COMPOSER_DRAFTS_STORAGE_KEY } from '#lib/session/composer-drafts.js';
import SessionThread from './session-thread.svelte';
import SessionThreadHost from './fixtures/session-thread-host.svelte';
const backListeners = vi.hoisted(() => new Set<(event: { canGoBack: boolean }) => void>());
vi.mock('@capacitor/core', async (original) => ({
	...(await original<typeof import('@capacitor/core')>()),
	Capacitor: { getPlatform: () => 'android' }
}));
vi.mock('@capacitor/app', () => ({
	App: {
		addListener: (_: string, listener: (event: { canGoBack: boolean }) => void) => {
			backListeners.add(listener);
			return Promise.resolve({ remove: () => backListeners.delete(listener) });
		},
		exitApp: vi.fn()
	}
}));
const connection = vi.hoisted(() => ({ mode: 'sidecar' as 'sidecar' | 'remote' }));
vi.mock('#lib/api/connection.js', async (original) => ({
	...(await original<typeof import('#lib/api/connection.js')>()),
	clientMode: () => connection.mode
}));
const pressBack = () => backListeners.forEach((listener) => listener({ canGoBack: true }));
vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getModels: async () => ({ accounts: [], slots: {} }),
	refreshModels: async () => {},
	getJobs: vi.fn(),
	getExtractionStatus: async () => [],
	getSettings: async () => ({}),
	getSideChats: async () => ({ threads: [], answering: {} }),
	getSession: vi.fn(),
	postInput: vi.fn(),
	streamTurn: vi.fn(),
	uploadImage: vi.fn(),
	getImage: vi.fn()
}));
beforeEach(() => {
	connection.mode = 'sidecar';
	vi.spyOn(history, 'back').mockImplementation(() => {});
	sessionStorage.clear();
	localStorage.removeItem(COMPOSER_DRAFTS_STORAGE_KEY);
	vi.mocked(api.getJobs).mockReset().mockResolvedValue({ jobs: [], turn_in_flight: false });
	vi.mocked(api.getSession).mockReset();
	vi.mocked(api.postInput).mockReset();
	vi.mocked(api.streamTurn).mockReset();
	vi.mocked(api.uploadImage).mockReset();
	vi.mocked(api.getImage)
		.mockReset()
		.mockResolvedValue(new Blob([new Uint8Array(4)], { type: 'image/png' }));
});
test('saved_thread_renders_learner_and_tutor_markdown_and_collapsed_thinking', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [
			{ kind: 'user', entry_id: 'u', text: '**plain**' },
			{
				kind: 'assistant',
				entry_id: 'a',
				stop_reason: 'stop',
				parts: [
					{ type: 'thinking', thinking: 'Consider slope.', redacted: false },
					{ type: 'text', text: '**Answer**' }
				]
			}
		]
	});
	const screen = await render(SessionThread, { id: 'one' });
	await expect
		.element(screen.getByText('plain', { exact: true }))
		.toHaveProperty('tagName', 'STRONG');
	await expect.element(screen.getByText('Answer', { exact: true })).toBeVisible();
	await expect
		.element(screen.getByRole('button', { name: "AGENT'S THINKING" }))
		.toHaveAttribute('aria-expanded', 'false');
	await screen.getByRole('button', { name: "AGENT'S THINKING" }).click();
	await expect.element(screen.getByText('Consider slope.')).toBeVisible();
});
test('empty_and_whitespace_only_settled_thinking_parts_do_not_render_reasoning_rows', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [
			{
				kind: 'assistant',
				entry_id: 'a1',
				stop_reason: 'stop',
				parts: [
					{ type: 'thinking', thinking: '', redacted: false },
					{ type: 'text', text: 'One empty thinking.' }
				]
			},
			{
				kind: 'assistant',
				entry_id: 'a2',
				stop_reason: 'stop',
				parts: [
					{ type: 'thinking', thinking: '', redacted: false },
					{ type: 'thinking', thinking: '', redacted: false },
					{ type: 'text', text: 'Two empty thinkings.' }
				]
			},
			{
				kind: 'assistant',
				entry_id: 'a3',
				stop_reason: 'stop',
				parts: [
					{ type: 'thinking', thinking: '  \n\t ', redacted: false },
					{ type: 'text', text: 'Whitespace thinking.' }
				]
			}
		]
	});
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByText('One empty thinking.', { exact: true })).toBeVisible();
	await expect.element(screen.getByText('Two empty thinkings.', { exact: true })).toBeVisible();
	await expect.element(screen.getByText('Whitespace thinking.', { exact: true })).toBeVisible();
	await expect
		.element(screen.getByRole('button', { name: "AGENT'S THINKING" }))
		.not.toBeInTheDocument();
});
test('a_remote_client_opening_a_code_session_is_told_to_open_it_on_the_laptop', async () => {
	connection.mode = 'remote';
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'app',
		kind: 'code',
		turn_in_flight: false,
		turn_error: null,
		entries: []
	});
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByText(/Open on the laptop/)).toBeVisible();
});
test('failed_saved_reply_offers_retry_after_reload', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [
			{
				kind: 'assistant',
				entry_id: 'a',
				stop_reason: 'error',
				error_text: 'Provider failed',
				parts: []
			}
		]
	});
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByText('Provider failed', { exact: true })).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Retry', exact: true })).toBeEnabled();
});

test('an_answer_typed_in_the_question_dock_is_there_after_leaving_and_returning', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [questionBatch('one')]
	});
	const first = await render(SessionThread, { id: 'one' });
	await first.getByRole('radio', { name: /Two/ }).click();
	await first.getByRole('textbox', { name: 'Your thinking' }).fill('Divisible by two.');
	await first.unmount();

	const second = await render(SessionThread, { id: 'one' });
	await expect.element(second.getByRole('radio', { name: /Two/ })).toBeChecked();
	await expect
		.element(second.getByRole('textbox', { name: 'Your thinking' }))
		.toHaveTextContent('Divisible by two.');
});

test('the_question_draft_is_restored_after_a_failed_submit', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [questionBatch('one')]
	});
	vi.mocked(api.postInput).mockRejectedValue(new Error('Network unavailable'));
	const screen = await render(SessionThread, { id: 'one' });
	const two = screen.getByRole('radio', { name: /^[A-Z]\. Two$/ });
	await two.click();
	await userEvent.keyboard('{ArrowLeft}');
	const thinking = screen.getByRole('textbox', { name: 'Your thinking' });
	await thinking.fill('An even number is divisible by two.');
	await screen.getByRole('button', { name: 'Submit answer' }).click();
	await expect.element(screen.getByText('Network unavailable')).toBeVisible();
	await expect.element(two).toHaveAttribute('aria-checked', 'true');
	await expect.element(screen.getByRole('slider')).toHaveAttribute('aria-valuetext', '70 percent');
	await expect.element(thinking).toHaveTextContent('An even number is divisible by two.');
	expect(api.postInput).toHaveBeenCalledWith(
		'one',
		expect.objectContaining({
			type: 'answer',
			tool_call_id: 'one',
			answer: expect.objectContaining({
				confidence: 70,
				correct: true,
				thinking: 'An even number is divisible by two.'
			})
		})
	);
});

test('compacting_session_shows_the_indicator_and_disables_send_and_submit', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		compacting: true,
		entries: [questionBatch('one')]
	});
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByTestId('compacting-indicator')).toBeVisible();
	await expect.element(screen.getByText('compacting session…')).toBeVisible();
	await screen.getByRole('radio', { name: /^[A-Z]\. Two$/ }).click();
	await expect.element(screen.getByRole('button', { name: 'Submit answer' })).toBeDisabled();
});

test('failed_compaction_clears_indicator_without_markers_and_re_enables_answering', async () => {
	const session = {
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach' as const,
		turn_in_flight: false,
		turn_error: null,
		entries: [questionBatch('one')]
	};
	vi.mocked(api.getSession).mockResolvedValue({ ...session, compacting: true });
	vi.mocked(api.postInput).mockResolvedValue();
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByTestId('compacting-indicator')).toBeVisible();
	await screen.getByRole('radio', { name: /^[A-Z]\. Two$/ }).click();
	const submit = screen.getByRole('button', { name: 'Submit answer' });
	await expect.element(submit).toBeDisabled();

	vi.mocked(api.getSession).mockResolvedValue({ ...session, compacting: false });
	window.dispatchEvent(new CustomEvent('verstehen:sessions-changed', { detail: 'one' }));
	await expect.element(screen.getByTestId('compacting-indicator')).not.toBeInTheDocument();
	await expect.element(screen.getByTestId('compaction-moment')).not.toBeInTheDocument();
	await expect.element(screen.getByTestId('compaction-cut-divider')).not.toBeInTheDocument();
	await expect.element(submit).toBeEnabled();
	await submit.click();
	expect(api.postInput).toHaveBeenCalledWith(
		'one',
		expect.objectContaining({ type: 'answer', tool_call_id: 'one' })
	);
});

test('saved_compaction_draws_the_moment_line_and_the_cut_divider', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [
			{ kind: 'user', entry_id: 'u1', text: 'first' },
			{ kind: 'user', entry_id: 'u2', text: 'second' },
			{
				kind: 'marker',
				entry_id: 'm',
				marker_type: 'compaction',
				content: 'SECRET SUMMARY',
				display: true,
				details: { first_kept_entry_id: 'u2', last_summarized_entry_id: 'u1', tokens_before: 33000 }
			}
		]
	});
	const screen = await render(SessionThread, { id: 'one' });
	await expect
		.element(screen.getByTestId('compaction-moment'))
		.toHaveTextContent('Context compacted');
	await expect
		.element(screen.getByTestId('compaction-cut-divider'))
		.toHaveTextContent('History compacted · 33k tok');
	await expect.element(screen.getByText('SECRET SUMMARY')).not.toBeInTheDocument();
});

test('dispatch_card_follows_the_session_feed_by_tool_call_id', async () => {
	const matching: api.JobRecord = {
		attempt: 1,
		revision: 0,
		generation: 0,
		id: 'job',
		session_id: 'one',
		kind: 'research',
		tool_call_id: 'research-call',
		input: {},
		status: 'running',
		activity: 'Matching research activity',
		created_at: new Date().toISOString()
	};
	const unrelated = {
		...matching,
		id: 'other',
		tool_call_id: 'other-call',
		activity: 'Unrelated activity'
	};
	vi.mocked(api.getJobs).mockResolvedValue({ jobs: [unrelated, matching], turn_in_flight: false });
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Research',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [
			{
				kind: 'assistant',
				entry_id: 'dispatch',
				stop_reason: 'stop',
				parts: [
					{
						type: 'tool_call',
						tool_call_id: 'research-call',
						tool_name: 'research',
						arguments: { question: 'Why?' }
					}
				]
			},
			{
				kind: 'tool_result',
				entry_id: 'ack',
				tool_call_id: 'research-call',
				tool_name: 'research',
				text: 'Dispatched.',
				is_error: false
			},
			{
				kind: 'assistant',
				entry_id: 'prose',
				stop_reason: 'stop',
				parts: [{ type: 'text', text: 'While it runs.' }]
			}
		]
	});
	const screen = await render(SessionThread, { id: 'one' });
	await expect
		.element(screen.getByTestId('dispatch-card'))
		.toMatchTextContent('Matching research activity');
	await expect.element(screen.getByText('Unrelated activity')).not.toBeInTheDocument();
	vi.mocked(api.getJobs).mockResolvedValue({
		jobs: [unrelated, { ...matching, status: 'done' }],
		turn_in_flight: false
	});
	window.dispatchEvent(new CustomEvent('verstehen:jobs-changed', { detail: 'one' }));
	await expect.element(screen.getByTestId('dispatch-settled')).toMatchTextContent('finished');
});

test('a_practice_problem_tick_is_anchored_to_its_problem_card', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Practice',
		kind: 'practice',
		turn_in_flight: false,
		turn_error: null,
		entries: [
			{ kind: 'user', entry_id: 'u', text: 'Practice the power rule' },
			{
				kind: 'assistant',
				entry_id: 'p',
				stop_reason: 'stop',
				parts: [
					{
						type: 'tool_call',
						tool_call_id: 'c1',
						tool_name: 'problem',
						arguments: '{"statement":"Differentiate x^3."}'
					}
				]
			},
			{
				kind: 'tool_result',
				entry_id: 'pr',
				tool_call_id: 'c1',
				tool_name: 'problem',
				is_error: false,
				text: ''
			}
		]
	});
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByTestId('problem-card')).toBeVisible();
	const item = screen
		.getByTestId('problem-card')
		.element()
		.closest('[data-slot="message-scroller-item"]');
	expect(item?.getAttribute('data-message-id')).toBe('p');
});

test('android_back_folds_an_open_question_before_asking_to_dismiss', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [questionBatch('one')]
	});
	const screen = await render(SessionThread, { id: 'one' });
	const option = screen.getByRole('radio', { name: /^[A-Z]\. Two$/ });
	await expect.element(option).toBeVisible();
	await option.click();
	await screen.getByRole('textbox', { name: 'Your thinking' }).fill('Checking the lesson.');
	pressBack();
	await expect.element(screen.getByTestId('question-dock')).not.toBeVisible();
	await expect.element(screen.getByTestId('question-dock-bar')).toBeVisible();
	await expect.element(screen.getByText('Dismiss this question?')).not.toBeInTheDocument();
	expect(history.back).not.toHaveBeenCalled();

	pressBack();
	await expect.element(screen.getByText('Dismiss this question?')).toBeVisible();
	expect(history.back).not.toHaveBeenCalled();
});

test('collapsing_a_question_folds_it_with_draft_intact_and_reopens_from_the_bar', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [questionBatch('one')]
	});
	const screen = await render(SessionThread, { id: 'one' });
	const option = screen.getByRole('radio', { name: /^[A-Z]\. Two$/ });
	await option.click();
	const thinking = screen.getByRole('textbox', { name: 'Your thinking' });
	await thinking.fill('Keep this draft.');
	await screen.getByRole('button', { name: 'Collapse question' }).click();
	await expect.element(screen.getByTestId('question-dock')).not.toBeVisible();
	await expect.element(screen.getByTestId('question-dock-bar')).toBeVisible();

	await screen.getByTestId('question-dock-bar').click();
	await expect.element(screen.getByTestId('question-dock')).toBeVisible();
	await expect.element(option).toHaveAttribute('aria-checked', 'true');
	await expect.element(thinking).toHaveTextContent('Keep this draft.');

	await userEvent.keyboard('{Escape}');
	await expect.element(screen.getByText('Dismiss this question?')).toBeVisible();
});

test('android_back_asks_to_dismiss_an_unrevealed_check_and_folds_a_revealed_check_first', async () => {
	const checkBatch: api.Entry = {
		kind: 'assistant',
		entry_id: 'a-check',
		stop_reason: 'stop',
		parts: [
			{
				type: 'tool_call',
				tool_call_id: 'one',
				tool_name: 'quiz',
				arguments: {
					nodeId: 'n1',
					question: 'Does the theorem still hold?',
					type: 'check',
					options: [
						{ label: 'Yes', value: 'yes' },
						{ label: 'No', value: 'no' }
					],
					correctAnswer: 'yes',
					explanation: 'All hypotheses are satisfied.'
				}
			}
		]
	};
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [
			{
				kind: 'assistant',
				entry_id: 'pd-call',
				stop_reason: 'stop',
				parts: [
					{
						type: 'tool_call',
						tool_call_id: 'pd',
						tool_name: 'probe_done',
						arguments: {}
					}
				]
			},
			{
				kind: 'tool_result',
				entry_id: 'pd-res',
				tool_call_id: 'pd',
				tool_name: 'probe_done',
				text: '{}',
				is_error: false,
				details: { ok: true }
			},
			checkBatch
		]
	});
	const screen = await render(SessionThread, { id: 'one' });
	const reveal = screen.getByTestId('teach-check-reveal');
	await expect.element(reveal).toBeVisible();

	pressBack();
	await expect.element(screen.getByText('Dismiss this question?')).toBeVisible();
	await screen.getByRole('button', { name: 'Cancel' }).click();
	await expect.element(screen.getByText('Dismiss this question?')).not.toBeInTheDocument();

	await reveal.click();
	await expect.element(screen.getByTestId('question-dock')).toBeVisible();

	pressBack();
	await expect.element(screen.getByTestId('question-dock')).not.toBeVisible();
	await expect.element(screen.getByTestId('question-dock-bar')).toBeVisible();
	await expect.element(screen.getByText('Dismiss this question?')).not.toBeInTheDocument();

	pressBack();
	await expect.element(screen.getByText('Dismiss this question?')).toBeVisible();
});

test('android_back_and_collapse_button_fold_a_practice_problem_before_discarding', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Practice',
		kind: 'practice',
		turn_in_flight: false,
		turn_error: null,
		entries: [
			{ kind: 'user', entry_id: 'u', text: 'Practice the power rule' },
			{
				kind: 'assistant',
				entry_id: 'p',
				stop_reason: 'stop',
				parts: [
					{
						type: 'tool_call',
						tool_call_id: 'c1',
						tool_name: 'problem',
						arguments: '{"statement":"Differentiate x^3."}'
					}
				]
			},
			{
				kind: 'tool_result',
				entry_id: 'pr',
				tool_call_id: 'c1',
				tool_name: 'problem',
				is_error: false,
				text: ''
			}
		]
	});
	const screen = await render(SessionThread, { id: 'one' });
	const dock = screen.getByTestId('practice-dock');
	await expect.element(dock).toBeVisible();
	const thinking = dock.getByRole('textbox', { name: 'Your thinking' });
	await thinking.fill('Power rule gives 3x^2.');

	await screen.getByRole('button', { name: 'Collapse problem' }).click();
	await expect.element(dock).not.toBeVisible();
	await expect.element(screen.getByTestId('practice-dock-bar')).toBeVisible();

	await screen.getByTestId('practice-dock-bar').click();
	await expect.element(dock).toBeVisible();
	await expect.element(thinking).toHaveTextContent('Power rule gives 3x^2.');

	pressBack();
	await expect.element(dock).not.toBeVisible();
	await expect.element(screen.getByText('Discard this problem?')).not.toBeInTheDocument();

	pressBack();
	await expect.element(screen.getByText('Discard this problem?')).toBeVisible();
});

test('android_back_closes_the_open_drawer_instead_of_asking_to_dismiss', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [questionBatch('one')]
	});
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByRole('radio', { name: /^[A-Z]\. Two$/ })).toBeVisible();
	const drawer = document.createElement('div');
	drawer.dataset.slot = 'sidebar';
	drawer.dataset.mobile = 'true';
	drawer.dataset.state = 'open';
	document.body.append(drawer);
	const escapes = vi.fn((event: KeyboardEvent) => event.key === 'Escape');
	document.addEventListener('keydown', escapes);
	pressBack();
	document.removeEventListener('keydown', escapes);
	drawer.remove();
	expect(escapes).toHaveReturnedWith(true);
	expect(history.back).not.toHaveBeenCalled();
	await expect.element(screen.getByTestId('question-dock')).toBeVisible();
	await expect.element(screen.getByText('Dismiss this question?')).not.toBeInTheDocument();
});

test('android_back_goes_back_when_nothing_is_pending', async () => {
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [{ kind: 'user', entry_id: 'u', text: 'Hello' }]
	});
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByText('Hello', { exact: true })).toBeVisible();
	pressBack();
	expect(history.back).toHaveBeenCalledOnce();
	await expect.element(screen.getByText('Dismiss this question?')).not.toBeInTheDocument();
});

test('working_indicator_stays_visible_for_empty_assistant_stream_and_tool_calls', async () => {
	let emit: ((event: api.TurnEvent) => void) | undefined;
	let finishStream: ((done: boolean) => void) | undefined;
	vi.mocked(api.getSession)
		.mockResolvedValueOnce({
			side_segments: { by_entry: {}, entry_points: {}, current: null },
			id: 's-live',
			title: 'Live session',
			kind: 'teach',
			turn_in_flight: true,
			turn_error: null,
			entries: [{ kind: 'user', entry_id: 'u1', text: 'Hi' }]
		})
		.mockResolvedValue({
			side_segments: { by_entry: {}, entry_points: {}, current: null },
			id: 's-live',
			title: 'Live session',
			kind: 'teach',
			turn_in_flight: false,
			turn_error: null,
			entries: [
				{ kind: 'user', entry_id: 'u1', text: 'Hi' },
				{
					kind: 'assistant',
					entry_id: 'a1',
					stop_reason: 'stop',
					created_at: '2026-04-01T14:30:00Z',
					parts: [{ type: 'text', text: 'Done!' }]
				}
			]
		});
	vi.mocked(api.streamTurn).mockImplementation((_id, receive, _signal, opened) => {
		emit = receive;
		opened?.();
		return new Promise<boolean>((resolve) => {
			finishStream = resolve;
		});
	});

	const screen = await render(SessionThread, { id: 's-live' });
	await expect.poll(() => emit).toBeDefined();

	emit!({
		type: 'message_start',
		message: { kind: 'assistant', entry_id: 'a1', stop_reason: 'stop', parts: [] }
	});
	await expect.element(screen.getByTestId('working-indicator')).toHaveTextContent('Thinking…');
	await expect.element(screen.getByRole('status')).toHaveTextContent('Thinking…');
	expect(
		document.querySelector('[data-testid="working-indicator"]')?.getAttribute('role')
	).toBeNull();

	emit!({
		type: 'message_update',
		message: {
			kind: 'assistant',
			entry_id: 'a1',
			stop_reason: 'stop',
			parts: [
				{
					type: 'tool_call',
					tool_call_id: 'tc-1',
					tool_name: 'list_graph_nodes',
					arguments: {}
				}
			]
		}
	});
	await expect
		.element(screen.getByTestId('working-indicator'))
		.toHaveTextContent('Reading knowledge graph…');

	emit!({
		type: 'message_update',
		message: {
			kind: 'assistant',
			entry_id: 'a1',
			stop_reason: 'stop',
			parts: [
				{
					type: 'tool_call',
					tool_call_id: 'tc-1',
					tool_name: 'list_graph_nodes',
					arguments: {}
				},
				{
					type: 'tool_call',
					tool_call_id: 'tc-2',
					tool_name: 'hello_greet',
					arguments: {}
				}
			]
		},
		completed_tool_call_ids: ['tc-1']
	});
	await expect.element(screen.getByTestId('working-indicator')).not.toBeInTheDocument();

	emit!({
		type: 'message_end',
		message: {
			kind: 'assistant',
			entry_id: 'a1',
			stop_reason: 'stop',
			created_at: '2026-04-01T14:30:00Z',
			parts: [{ type: 'text', text: 'Done!' }]
		}
	});
	finishStream!(true);
	await expect.element(screen.getByTestId('working-indicator')).not.toBeInTheDocument();
});

test('message_footer_renders_time_copy_and_side_button', async () => {
	const writeText = vi.fn(async () => {});
	Object.defineProperty(navigator, 'clipboard', {
		configurable: true,
		value: { writeText }
	});
	vi.mocked(api.getSession).mockResolvedValue({
		side_segments: { by_entry: { a1: 'a1' }, entry_points: { a1: 'a1' }, current: null },
		id: 's-done',
		title: 'Settled session',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [
			{ kind: 'user', entry_id: 'u1', text: 'Explain slope', created_at: '2026-04-01T14:29:00Z' },
			{
				kind: 'assistant',
				entry_id: 'a1',
				stop_reason: 'stop',
				created_at: '2026-04-01T14:30:00Z',
				parts: [{ type: 'text', text: '**Slope** is rise over run.' }]
			}
		]
	});

	const screen = await render(SessionThread, { id: 's-done' });
	const footer = screen.getByTestId('message-footer');
	await expect.element(footer).toBeVisible();
	await expect.element(footer.getByTestId('message-time')).toBeVisible();
	await expect.element(footer.getByTestId('side-conversation-button')).toBeVisible();
	await expect.element(screen.getByTestId('user-message-time')).toBeVisible();

	const copyButton = footer.getByTestId('copy-message-button');
	await copyButton.click();
	expect(writeText).toHaveBeenCalledWith('**Slope** is rise over run.');
	await expect.element(copyButton).toHaveAttribute('aria-label', 'Copied');
});

const stored: api.UserImage = { sha256: 'a'.repeat(64), extension: 'png', width: 30, height: 20 };
const teachSession = (entries: api.Entry[]) =>
	({
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Algebra',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries
	}) as api.SessionDetail;
function pickImage() {
	const input = document.querySelector<HTMLInputElement>('[data-testid="composer-image-input"]')!;
	const transfer = new DataTransfer();
	transfer.items.add(new File([new Uint8Array(4)], 'a.png', { type: 'image/png' }));
	input.files = transfer.files;
	input.dispatchEvent(new Event('change', { bubbles: true }));
}

test('sent_images_show_above_the_text_and_open_through_the_authenticated_client', async () => {
	vi.mocked(api.getSession).mockResolvedValue(
		teachSession([{ kind: 'user', entry_id: 'u', text: 'What is this?', images: [stored] }])
	);
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByTestId('message-image')).toBeVisible();
	expect(api.getImage).toHaveBeenCalledWith('a'.repeat(64), 'png', expect.any(AbortSignal));
	await screen.getByTestId('message-image').click();
	await expect.element(screen.getByAltText('Zoomed view')).toBeVisible();
});

test('an_image_only_learner_message_has_no_empty_bubble_or_copy_button', async () => {
	vi.mocked(api.getSession).mockResolvedValue(
		teachSession([{ kind: 'user', entry_id: 'u', text: '', images: [stored] }])
	);
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByTestId('message-image')).toBeVisible();
	await expect
		.element(screen.getByRole('button', { name: 'Copy your message' }))
		.not.toBeInTheDocument();
});

test('sent_citations_are_read_only_even_on_the_desktop', async () => {
	vi.mocked(api.getSession).mockResolvedValue(
		teachSession([
			{
				kind: 'user',
				entry_id: 'u',
				text: 'Why?',
				references: [{ path: '/n/a.pdf', name: 'a.pdf', page: 2, quote: 'Entropy' }]
			}
		])
	);
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByTestId('message-reference')).toBeVisible();
	await expect.element(screen.getByRole('button', { name: /a\.pdf/ })).not.toBeInTheDocument();
});

test('an_attached_image_is_sent_without_text_and_leaves_the_composer', async () => {
	vi.mocked(api.getSession).mockResolvedValue(teachSession([]));
	vi.mocked(api.uploadImage).mockResolvedValue(stored);
	vi.mocked(api.postInput).mockResolvedValue();
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByRole('textbox')).toBeVisible();
	pickImage();
	await expect
		.element(screen.getByTestId('composer-image'))
		.toHaveAttribute('data-status', 'ready');
	await screen.getByRole('button', { name: 'Send', exact: true }).click();
	await vi.waitFor(() =>
		expect(api.postInput).toHaveBeenCalledWith('one', { type: 'text', text: '', images: [stored] })
	);
	await expect.element(screen.getByTestId('composer-image')).not.toBeInTheDocument();
});

test('a_stashed_image_only_opening_message_is_sent_with_its_images', async () => {
	vi.mocked(api.getSession).mockResolvedValue(teachSession([]));
	vi.mocked(api.postInput).mockResolvedValue();
	stashOpening('one', '', false, null, [stored]);
	await render(SessionThread, { id: 'one' });
	await vi.waitFor(() =>
		expect(api.postInput).toHaveBeenCalledWith('one', { type: 'text', text: '', images: [stored] })
	);
});

test('the_desktop_session_composer_attaches_images_files_and_folders_through_the_plan_panel', async () => {
	vi.mocked(api.getSession).mockResolvedValue(teachSession([]));
	const attachFiles = vi.fn();
	const attachFolder = vi.fn();
	const screen = await render(SessionThreadHost, {
		id: 'one',
		attach: { attachFiles, attachFolder }
	});
	await expect.element(screen.getByRole('textbox')).toBeVisible();
	await screen.getByTestId('composer-attach').click();
	await expect.element(screen.getByTestId('composer-attach-image')).toBeVisible();
	await expect.element(screen.getByTestId('composer-attach-file')).toBeVisible();
	await expect.element(screen.getByTestId('composer-attach-folder')).toBeVisible();
	await screen.getByTestId('composer-attach-file').click();
	expect(attachFiles).toHaveBeenCalledOnce();
	await screen.getByTestId('composer-attach').click();
	await screen.getByTestId('composer-attach-folder').click();
	expect(attachFolder).toHaveBeenCalledOnce();
});

test('a_remote_session_composer_opens_the_image_picker_without_a_menu', async () => {
	connection.mode = 'remote';
	vi.mocked(api.getSession).mockResolvedValue(teachSession([]));
	const screen = await render(SessionThreadHost, {
		id: 'one',
		attach: { attachFiles: vi.fn(), attachFolder: vi.fn() }
	});
	await expect.element(screen.getByRole('textbox')).toBeVisible();
	const input = document.querySelector<HTMLInputElement>('[data-testid="composer-image-input"]')!;
	const open = vi.spyOn(input, 'click').mockImplementation(() => {});
	await screen.getByTestId('composer-attach').click();
	expect(open).toHaveBeenCalledOnce();
	await expect.element(screen.getByTestId('composer-attach-file')).not.toBeInTheDocument();
});

const tutorReply = (text = 'Priors update with evidence.'): api.Entry => ({
	kind: 'assistant',
	entry_id: 'tutor',
	stop_reason: 'stop',
	parts: [{ type: 'text', text }]
});

function selectTutorText(text: string) {
	const walker = document.createTreeWalker(
		document.querySelector('[data-source-entry-id]')!,
		NodeFilter.SHOW_TEXT
	);
	let node = walker.nextNode()!;
	while (!node.textContent?.includes(text)) node = walker.nextNode()!;
	const range = document.createRange();
	range.setStart(node, node.textContent!.indexOf(text));
	range.setEnd(node, node.textContent!.indexOf(text) + text.length);
	window.getSelection()!.removeAllRanges();
	window.getSelection()!.addRange(range);
	document.dispatchEvent(new Event('selectionchange'));
}

test('quoting_tutor_text_puts_a_chip_in_the_composer_and_sends_it_with_the_message', async () => {
	vi.mocked(api.getSession).mockResolvedValue(teachSession([tutorReply()]));
	vi.mocked(api.postInput).mockResolvedValue();
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByText('Priors update with evidence.')).toBeVisible();
	selectTutorText('update with evidence');
	await screen.getByRole('button', { name: 'Ask', exact: true }).click();
	const chips = screen.getByTestId('composer-references');
	await expect.element(chips).toBeVisible();
	expect(chips.element().textContent).toContain('Tutor quote');
	await expect.element(screen.getByRole('textbox')).toHaveFocus();
	await screen.getByRole('textbox').fill('Why does it update?');
	await screen.getByRole('button', { name: 'Send', exact: true }).click();
	await vi.waitFor(() =>
		expect(api.postInput).toHaveBeenCalledWith('one', {
			type: 'text',
			text: 'Why does it update?',
			references: [{ entry_id: 'tutor', quote: 'update with evidence' }]
		})
	);
	window.getSelection()?.removeAllRanges();
});

test('quoting_tutor_text_while_a_question_is_open_puts_the_chip_in_its_dock', async () => {
	vi.mocked(api.getSession).mockResolvedValue(
		teachSession([tutorReply(), { ...questionBatch('q1'), entry_id: 'asked' }])
	);
	vi.mocked(api.postInput).mockResolvedValue();
	const screen = await render(SessionThread, { id: 'one' });
	await expect.element(screen.getByTestId('question-dock')).toBeVisible();
	selectTutorText('update with evidence');
	await screen.getByRole('button', { name: 'Ask', exact: true }).click();
	const chips = screen.getByTestId('dock-references');
	await expect.element(chips).toBeVisible();
	await expect.element(screen.getByTestId('composer-references')).not.toBeInTheDocument();
	await screen.getByRole('radio', { name: /^[A-Z]\. Two$/ }).click();
	await screen.getByRole('button', { name: 'Submit answer' }).click();
	await vi.waitFor(() => expect(api.postInput).toHaveBeenCalled());
	const input = vi.mocked(api.postInput).mock.calls[0]![1];
	expect(input.type === 'answer' && input.answer?.references).toEqual([
		{ entry_id: 'tutor', quote: 'update with evidence' }
	]);
	window.getSelection()?.removeAllRanges();
});

test('a_saved_tutor_quote_shows_as_a_card_on_the_message_and_the_answer', async () => {
	const quote = { entry_id: 'tutor', quote: 'Priors update' };
	vi.mocked(api.getSession).mockResolvedValue(
		teachSession([
			tutorReply(),
			{ kind: 'user', entry_id: 'u', text: 'Why?', references: [quote] },
			questionBatch('q1'),
			{
				kind: 'tool_result',
				entry_id: 'r',
				tool_call_id: 'q1',
				tool_name: 'probe',
				text: '{}',
				is_error: false,
				details: {
					kind: 'quiz',
					question_text: 'Which number is even?',
					dont_know: false,
					answers: [],
					references: [{ ...quote, quote: 'A quoted answer note' }],
					answered_at: 'now'
				}
			}
		])
	);
	const screen = await render(SessionThread, { id: 'one' });
	const cards = screen.getByTestId('message-reference');
	await expect.element(cards.first()).toBeVisible();
	const text = cards.elements().map((card) => card.textContent);
	expect(text.some((value) => value?.includes('Priors update'))).toBe(true);
	expect(text.some((value) => value?.includes('A quoted answer note'))).toBe(true);
	expect(text.every((value) => value?.includes('Tutor quote'))).toBe(true);
});

/** A lesson far taller than the view: each exchange is one learner and one tutor row. */
async function longLesson(first: Entry[] = [], saved: Partial<api.SessionDetail> = {}) {
	const exchanges: Entry[] = Array.from({ length: 40 }, (_, turn): Entry[] => [
		{ kind: 'user' as const, entry_id: `u${turn}`, text: `Question ${turn}` },
		{
			kind: 'assistant' as const,
			entry_id: `a${turn}`,
			stop_reason: 'stop' as const,
			parts: [
				{ type: 'thinking' as const, thinking: `Weighing ${turn}.`, redacted: false },
				{
					type: 'text' as const,
					text: `Answer ${turn}\n\n${'A slope compares rise with run. '.repeat(1 + (turn % 5) * 3)}`
				}
			]
		}
	]).flat();
	const entries = [...first, ...exchanges, ...((saved.entries as Entry[] | undefined) ?? [])];
	let jump: (step: { entryId: string }) => void = () => {};
	const record = {
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'long',
		title: 'Long lesson',
		kind: 'teach' as const,
		turn_in_flight: false,
		turn_error: null,
		...saved,
		entries
	} as api.SessionDetail;
	vi.mocked(api.getSession).mockResolvedValue(record);
	const target = document.body.appendChild(document.createElement('div'));
	target.style.height = '600px';
	const screen = await render(SessionThreadHost, {
		target,
		props: { id: 'long', onwatch: (found) => (jump = found) }
	});
	await expect.element(screen.getByText('Answer 39')).toBeInTheDocument();
	const viewport = screen.container.querySelector<HTMLElement>(
		'[data-slot=message-scroller-viewport]'
	)!;
	const rows = () => [...viewport.querySelectorAll('[data-slot=message-scroller-item]')];
	const empty = () => viewport.querySelectorAll('[data-unmounted]').length;
	const has = (text: string) => viewport.textContent!.includes(text);
	const toEnd = () => viewport.scrollTo(0, viewport.scrollHeight);
	/** Every row drawn once, and only those near the view still hold content. */
	const unseen = () => rows().some((row) => row.getAttribute('style')?.includes('height: 160px'));
	const settled = () =>
		expect.poll(() => has('Question 0') || unseen() || empty() < 30, { timeout: 8000 }).toBe(false);
	await settled();
	const jumpTo = (entryId: string) => jump({ entryId });
	/** Saves more entries to the lesson and tells the thread to reload it. */
	const append = (more: Entry[]) => {
		vi.mocked(api.getSession).mockResolvedValue({ ...record, entries: [...entries, ...more] });
		window.dispatchEvent(new CustomEvent('verstehen:sessions-changed', { detail: 'long' }));
	};
	return { target, screen, viewport, rows, empty, has, toEnd, settled, jumpTo, append };
}

test('a_long_lesson_keeps_only_rows_near_the_view_mounted_and_opens_at_its_end', async () => {
	const { screen, rows, empty } = await longLesson();
	expect(rows().length).toBeGreaterThanOrEqual(80);
	expect(rows().length - empty()).toBeLessThan(50);
	await expect.element(screen.getByText('Answer 39')).toBeInViewport();
});

test('rows_mount_when_scrolled_near_and_leave_their_height_behind', async () => {
	const { viewport, has, toEnd, settled } = await longLesson();
	const height = viewport.scrollHeight;
	viewport.scrollTo(0, 0);
	await expect.poll(() => has('Question 0')).toBe(true);
	toEnd();
	await settled();
	expect(Math.abs(viewport.scrollHeight - height)).toBeLessThan(2);
});

test('a_jump_past_the_mounted_rows_fills_the_view_before_it_paints', async () => {
	const { viewport } = await longLesson();
	viewport.scrollTop = 0;
	await new Promise((done) => requestAnimationFrame(done));
	const { bottom } = viewport.getBoundingClientRect();
	const visible = [...viewport.querySelectorAll('[data-slot=message-scroller-item]')].filter(
		(row) => row.getBoundingClientRect().top < bottom
	);
	expect(visible.length).toBeGreaterThan(0);
	expect(visible.filter((row) => row.hasAttribute('data-unmounted'))).toEqual([]);
});

test('rows_just_outside_the_view_mount_once_the_scrolling_stops', async () => {
	const { viewport, rows } = await longLesson();
	viewport.scrollTop = 0;
	const near = () => {
		const { bottom } = viewport.getBoundingClientRect();
		return rows().filter((row) => row.getBoundingClientRect().top < bottom + viewport.clientHeight);
	};
	await expect.poll(() => near().filter((row) => row.hasAttribute('data-unmounted'))).toEqual([]);
});

test('a_jump_to_a_step_far_up_mounts_it_and_shows_it', async () => {
	const { screen, has, jumpTo } = await longLesson();
	expect(has('Question 0')).toBe(false);
	jumpTo('a0');
	await expect.element(screen.getByText('Answer 0', { exact: false }).first()).toBeInViewport();
});

test('a_demo_far_from_view_keeps_its_row', async () => {
	const { viewport, has, empty } = await longLesson([
		{
			kind: 'marker',
			entry_id: 'demo',
			marker_type: 'subagent-steer',
			content: 'The demo is built.',
			display: true,
			details: { kind: 'demo', result: { title: 'Secant', html: '<p>demo</p>' } }
		}
	]);
	expect(viewport.querySelector('[data-testid=demo-card]')).not.toBeNull();
	expect(has('Question 0')).toBe(false);
	expect(empty()).toBeGreaterThan(30);
});

test('rows_mounting_above_at_another_width_do_not_move_what_is_read', async () => {
	const { target, viewport, rows } = await longLesson();
	// Every remembered height is now wrong, so each row mounting above changes the content's height.
	target.style.width = '320px';
	const frames = () =>
		new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
	await frames();
	for (let step = 0; step < 30; step++) {
		const middle = viewport.getBoundingClientRect().top + viewport.clientHeight / 2;
		const read = rows().find((row) => row.getBoundingClientRect().bottom > middle)!;
		const before = read.getBoundingClientRect().top;
		viewport.scrollTop -= 150;
		await frames();
		expect(Math.abs(read.getBoundingClientRect().top - before - 150)).toBeLessThan(2);
	}
});

test('a_row_the_learner_used_stays_mounted', async () => {
	const { viewport, has, toEnd, empty } = await longLesson();
	viewport.scrollTo(0, 0);
	await expect.poll(() => has('Question 0')).toBe(true);
	viewport.querySelector<HTMLButtonElement>('[data-slot=message-scroller-item] button')!.focus();
	const thinking = [...viewport.querySelectorAll('button')].find((button) =>
		button.textContent!.includes("AGENT'S THINKING")
	)!;
	await userEvent.click(thinking);
	await expect.poll(() => has('Weighing 0.')).toBe(true);
	(document.activeElement as HTMLElement).blur();
	toEnd();
	await expect.poll(() => has('Question 0')).toBe(false);
	expect(has('Weighing 0.')).toBe(true);
	expect(empty()).toBeGreaterThan(30);
});

test('a_selection_across_the_lesson_mounts_and_keeps_the_rows_it_covers', async () => {
	const { viewport, has, empty, settled } = await longLesson();
	getSelection()!.selectAllChildren(viewport);
	await expect.poll(empty).toBe(0);
	expect(getSelection()!.toString()).toContain('Question 0');
	getSelection()!.removeAllRanges();
	await settled();
	expect(has('Question 0')).toBe(false);
});

test('a_row_leaving_the_newest_entries_while_in_view_stays_mounted', async () => {
	const { target, viewport, rows, has, append } = await longLesson();
	target.style.height = '3000px';
	const oldestKept = rows().at(-12)!;
	expect(oldestKept.getBoundingClientRect().bottom).toBeGreaterThan(
		viewport.getBoundingClientRect().top
	);
	append([
		{ kind: 'user', entry_id: 'more-u', text: 'One more' },
		{
			kind: 'assistant',
			entry_id: 'more-a',
			stop_reason: 'stop',
			parts: [{ type: 'text', text: 'One more answer' }]
		}
	]);
	await expect.poll(() => has('One more answer')).toBe(true);
	expect(oldestKept.hasAttribute('data-unmounted')).toBe(false);
	expect(oldestKept.textContent).not.toBe('');
});

test('following_a_streamed_reply_stays_at_the_end_while_older_rows_stay_empty', async () => {
	let emit: ((event: api.TurnEvent) => void) | undefined;
	vi.mocked(api.streamTurn).mockImplementation((_id, receive, _signal, opened) => {
		emit = receive;
		opened?.();
		return new Promise<boolean>(() => {});
	});
	const { viewport, empty, has } = await longLesson([], {
		kind: 'chat',
		turn_in_flight: true,
		entries: [{ kind: 'user', entry_id: 'ask', text: 'Go on' }]
	});
	await expect.poll(() => emit).toBeDefined();
	const fromEnd = () => viewport.scrollHeight - viewport.clientHeight - viewport.scrollTop;
	const reply = (lines: number) => ({
		kind: 'assistant' as const,
		entry_id: 'live',
		stop_reason: 'stop' as const,
		parts: [
			{
				type: 'text' as const,
				text: Array.from({ length: lines }, (_, i) => `Line ${i} of the reply.`).join('\n\n')
			}
		]
	});
	emit!({ type: 'message_start', message: reply(1) });
	for (let lines = 10; lines <= 60; lines += 10) {
		emit!({ type: 'message_update', message: reply(lines) });
		await expect.poll(() => has(`Line ${lines - 1} of`)).toBe(true);
		await expect.poll(fromEnd).toBeLessThan(2);
	}
	expect(empty()).toBeGreaterThan(30);
});

test('a_row_that_grew_while_mounted_leaves_its_new_height_behind', async () => {
	const { viewport, rows, has, toEnd } = await longLesson();
	viewport.scrollTo(0, 0);
	await expect.poll(() => has('Question 0')).toBe(true);
	const first = rows()[0] as HTMLElement;
	const late = document.createElement('div');
	late.style.height = '300px';
	first.append(late);
	const grown = first.getBoundingClientRect().height;
	expect(grown).toBeGreaterThan(300);
	toEnd();
	await expect.poll(() => first.hasAttribute('data-unmounted')).toBe(true);
	expect(first.getBoundingClientRect().height).toBeCloseTo(grown, 0);
});
