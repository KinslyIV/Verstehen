import { flushSync, mount, unmount } from 'svelte';
import { beforeEach, expect, test, vi } from 'vitest';
import '../../routes/layout.css';
import { userEvent } from 'vitest/browser';
import { questionBatch } from '#lib/questions/question-fixtures.js';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import { stashOpening } from '#lib/session/opening.js';
import { COMPOSER_DRAFTS_STORAGE_KEY } from '#lib/session/composer-drafts.js';
import SessionThread from './session-thread.svelte';
import { ScrollView } from './ui/message-scroller/scroll-view.js';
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
const cleanup = vi.hoisted(() => ({ schedule: vi.fn() }));
vi.mock('#lib/layout/idle-cleanup.js', async (original) => ({
	...(await original<typeof import('#lib/layout/idle-cleanup.js')>()),
	scheduleCleanup: cleanup.schedule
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

type Entries = api.SessionDetail['entries'];

/** Learner message and reply pairs, numbered from 1. */
function exchanges(count: number): Entries {
	return Array.from({ length: count }, (_, i): Entries => [
		{ kind: 'user', entry_id: `u${i + 1}`, text: `Question number ${i + 1}.` },
		{
			kind: 'assistant',
			entry_id: `a${i + 1}`,
			stop_reason: 'stop',
			parts: [{ type: 'text', text: `Reply number ${i + 1}.` }]
		}
	]).flat();
}

/** A lesson 600 px tall, so long transcripts scroll. */
async function renderScrolling(entries: Entries, problem?: string) {
	vi.mocked(api.getSession).mockResolvedValue(teachSession(entries));
	const screen = await render(SessionThread, { id: 'one', problem });
	screen.container.style.cssText = 'display:flex;flex-direction:column;height:600px';
	return screen;
}

async function paintedFrames(count: number) {
	for (let i = 0; i < count; i++) await new Promise(requestAnimationFrame);
}

const loadPrevious = (screen: Awaited<ReturnType<typeof renderScrolling>>) =>
	screen.getByRole('button', { name: 'Load previous messages' });

test('a_long_lesson_opens_with_the_newest_exchanges_behind_a_load_button', async () => {
	const screen = await renderScrolling(exchanges(60));
	await expect.element(screen.getByText('Reply number 60.')).toBeInTheDocument();
	await expect.element(screen.getByText('Question number 41.')).toBeInTheDocument();
	await expect.element(screen.getByText('Reply number 40.')).not.toBeInTheDocument();
	await expect.element(loadPrevious(screen)).toBeInTheDocument();
});

test('a_lesson_of_forty_rows_shows_everything_without_a_load_button', async () => {
	const screen = await renderScrolling(exchanges(20));
	await expect.element(screen.getByText('Question number 1.')).toBeInTheDocument();
	await expect.element(loadPrevious(screen)).not.toBeInTheDocument();
});

test('loading_previous_messages_keeps_what_is_on_screen_in_place', async () => {
	const screen = await renderScrolling(exchanges(60));
	await expect.element(screen.getByText('Question number 41.')).toBeInTheDocument();
	const viewport = screen.getByLabelText('Conversation').element();
	await paintedFrames(10);
	viewport.scrollTop = 0;
	await paintedFrames(4);
	const first = screen.getByText('Question number 41.').element();
	const top = first.getBoundingClientRect().top;

	await loadPrevious(screen).click();
	await expect.element(screen.getByText('Previous messages loaded')).toBeInTheDocument();
	await expect.element(screen.getByText('Question number 21.')).toBeInTheDocument();
	await expect.element(screen.getByText('Reply number 20.')).not.toBeInTheDocument();
	await paintedFrames(4);
	expect(Math.abs(first.getBoundingClientRect().top - top)).toBeLessThan(1);
});

test('loading_the_oldest_messages_removes_the_button_and_keeps_the_keyboard_in_the_lesson', async () => {
	const screen = await renderScrolling(exchanges(30));
	await expect.element(loadPrevious(screen)).toBeInTheDocument();
	loadPrevious(screen).element().focus();
	await userEvent.keyboard('{Enter}');
	await expect.element(screen.getByText('Question number 1.')).toBeInTheDocument();
	await expect.element(loadPrevious(screen)).not.toBeInTheDocument();
	await expect.element(screen.getByLabelText('Conversation')).toHaveFocus();
});

test('a_minimap_tick_for_an_unloaded_message_loads_it_and_scrolls_there', async () => {
	const screen = await renderScrolling(exchanges(60));
	await expect.element(screen.getByText('Question number 41.')).toBeInTheDocument();
	await expect.element(screen.getByText('Question number 5.')).not.toBeInTheDocument();
	await screen.getByRole('button', { name: 'You: Question number 5.' }).click({ force: true });
	await expect
		.element(screen.getByText('Question number 5.', { exact: true }).first())
		.toBeInTheDocument();
	const viewport = screen.getByLabelText('Conversation').element();
	await expect
		.poll(
			() => {
				const target = viewport.querySelector('[data-message-id="u5"]')!.getBoundingClientRect();
				return Math.abs(target.top - viewport.getBoundingClientRect().top);
			},
			{ timeout: 5000 }
		)
		.toBeLessThan(40);
});

test('a_plan_step_in_an_unloaded_message_loads_it_and_scrolls_there', async () => {
	vi.mocked(api.getSession).mockResolvedValue(teachSession(exchanges(60)));
	let jump: ((step: { entryId: string }) => void) | undefined;
	const screen = await render(SessionThreadHost, { id: 'one', onjump: (found) => (jump = found) });
	screen.container.style.cssText = 'display:flex;flex-direction:column;height:600px';
	await expect.element(screen.getByText('Question number 41.')).toBeInTheDocument();
	await paintedFrames(10);
	jump!({ entryId: 'a5' });
	await expect.element(screen.getByText('Reply number 5.')).toBeInTheDocument();
	await expect.element(screen.getByText('Reply number 5.')).toBeInViewport();
});

test('a_linked_problem_older_than_the_cut_is_loaded_and_scrolled_to', async () => {
	const posed: Entries = [
		{ kind: 'user', entry_id: 'ask', text: 'Give me a problem.' },
		{
			kind: 'assistant',
			entry_id: 'posed',
			stop_reason: 'stop',
			parts: [
				{
					type: 'tool_call',
					tool_call_id: 'p',
					tool_name: 'problem',
					arguments: { statement: 'Find the old slope.' }
				}
			]
		},
		{
			kind: 'tool_result',
			entry_id: 'posed-result',
			tool_call_id: 'p',
			tool_name: 'problem',
			text: 'Posed',
			is_error: false
		},
		{
			kind: 'marker',
			entry_id: 'dropped',
			marker_type: 'problem-dismissed',
			content: '',
			display: true
		}
	];
	const screen = await renderScrolling([...posed, ...exchanges(40)], 'posed');
	await expect.element(screen.getByTestId('problem-card')).toBeInViewport();
});

test('an_undecided_proposal_older_than_the_cut_stays_shown', async () => {
	const proposed: Entries = [
		{ kind: 'user', entry_id: 'ask', text: 'Change a setting.' },
		{
			kind: 'assistant',
			entry_id: 'proposal',
			stop_reason: 'stop',
			parts: [
				{
					type: 'tool_call',
					tool_call_id: 'p',
					tool_name: 'propose_settings_change',
					arguments: {}
				}
			]
		},
		{
			kind: 'tool_result',
			entry_id: 'proposal-result',
			tool_call_id: 'p',
			tool_name: 'propose_settings_change',
			text: 'Proposed',
			is_error: false,
			details: {}
		}
	];
	const screen = await renderScrolling([...proposed, ...exchanges(40)]);
	await expect.element(screen.getByTestId('settings-proposal-card')).toBeInTheDocument();
});

test('a_pending_question_older_than_the_cut_is_shown_with_its_message', async () => {
	const later: Entries = Array.from({ length: 50 }, (_, i) => ({
		kind: 'user',
		entry_id: `later${i}`,
		text: `Later note ${i}.`
	}));
	const screen = await renderScrolling([
		{ kind: 'user', entry_id: 'start', text: 'Quiz me.' },
		tutorReply(),
		questionBatch('q1'),
		...later
	]);
	await expect.element(screen.getByTestId('question-dock')).toBeInTheDocument();
	await expect.element(screen.getByText('Quiz me.')).toBeInTheDocument();
});

test('a_streamed_reply_after_the_cut_appends_without_removing_rows', async () => {
	let emit: ((event: api.TurnEvent) => void) | undefined;
	const entries = exchanges(60);
	vi.mocked(api.getSession).mockResolvedValue({
		...teachSession(entries),
		turn_in_flight: true
	});
	vi.mocked(api.streamTurn).mockImplementation((_id, receive, _signal, opened) => {
		emit = receive;
		opened?.();
		return new Promise<boolean>(() => {});
	});
	const screen = await render(SessionThread, { id: 'one' });
	await expect.poll(() => emit).toBeDefined();
	await expect.element(screen.getByText('Question number 41.')).toBeInTheDocument();
	for (let i = 0; i < 45; i++) {
		emit!({
			type: 'message_end',
			message: {
				kind: 'assistant',
				entry_id: `live${i}`,
				stop_reason: 'stop',
				parts: [{ type: 'text', text: `Streamed part ${i}.` }]
			}
		});
	}
	await expect.element(screen.getByText('Streamed part 44.')).toBeInTheDocument();
	await expect.element(screen.getByText('Question number 41.')).toBeInTheDocument();
	await expect.element(screen.getByText('Reply number 40.')).not.toBeInTheDocument();
});

const waiting = () => document.querySelectorAll('[data-waiting]').length;
const rowOf = (id: string) => document.querySelector<HTMLElement>(`[data-entry-id="${id}"]`)!;
const topOf = (element: Element) => element.getBoundingClientRect().top;
const conversation = () => document.querySelector<HTMLElement>('[aria-label="Conversation"]')!;
const fromTop = (id: string) => topOf(rowOf(id)) - topOf(conversation());

/** A long lesson, opened and filled, scrolled to its top. */
async function atTop(entries: Entries) {
	const screen = await renderScrolling(entries);
	await expect.element(loadPrevious(screen)).toBeInTheDocument();
	while (waiting()) await paintedFrames(1);
	await paintedFrames(4);
	conversation().scrollTop = 0;
	await paintedFrames(4);
	return screen;
}

/** Waits until idle measuring has stopped changing row heights. */
async function measured() {
	let height = 0;
	for (let still = 0; still < 30; await paintedFrames(1)) {
		still = conversation().scrollHeight === height ? still + 1 : 0;
		height = conversation().scrollHeight;
	}
}

/** The furthest the reading position strays while rows fill and settle. */
async function drift(position: () => number, sample?: () => void) {
	const top = position();
	let worst = 0;
	const watch = () => {
		worst = Math.max(worst, Math.abs(position() - top));
		sample?.();
	};
	for (let frame = 0; frame < 600 && waiting(); frame++) {
		await paintedFrames(1);
		watch();
	}
	for (let frame = 0; frame < 30; frame++) {
		await paintedFrames(1);
		watch();
	}
	return worst;
}

const press = (screen: Awaited<ReturnType<typeof renderScrolling>>) =>
	(loadPrevious(screen).element() as HTMLElement).click();

const clickTick = (number: number) =>
	document.querySelector<HTMLElement>(`[aria-label="You: Question number ${number}."]`)!.click();

async function openLongChat() {
	const entries = exchanges(20);
	for (const [index, entry] of entries.entries()) {
		if (entry.kind === 'assistant' && index % 4 === 1 && index < 28) {
			entry.parts = [
				{ type: 'text', text: Array(24).fill('A separate tall paragraph.').join('\n\n') }
			];
		}
	}
	vi.mocked(api.getSession).mockResolvedValue({ ...teachSession(entries), kind: 'chat' });
	const target = document.createElement('div');
	target.style.cssText = 'display:flex;flex-direction:column;height:600px';
	document.body.append(target);
	return render(SessionThread, { target, props: { id: 'one' } });
}

function bottomGap() {
	const viewport = conversation();
	const content = viewport.querySelector('[data-slot=message-scroller-content]')!;
	return Math.abs(content.getBoundingClientRect().bottom - viewport.getBoundingClientRect().bottom);
}

function dockReserve() {
	const lesson = document.querySelector<HTMLElement>('section[aria-label="Lesson"]')!;
	return Number.parseFloat(lesson.style.getPropertyValue('--dock-reserve'));
}

test('opening_at_the_bottom_holds_the_last_row_through_filling_and_measuring', async () => {
	await openLongChat();
	const viewport = conversation();
	const row = rowOf('a20');
	expect(waiting()).toBeGreaterThan(0);
	let flashes = 0;
	const observer = new MutationObserver((records) => {
		flashes += records.filter((record) => record.oldValue === null).length;
	});
	observer.observe(viewport, { attributeFilter: ['data-autoscrolling'], attributeOldValue: true });
	const expectPinned = () => expect(bottomGap()).toBeLessThanOrEqual(0.5);
	try {
		expectPinned();
		expect(await drift(() => topOf(row) + dockReserve(), expectPinned)).toBeLessThan(1);
		expect(dockReserve()).toBeGreaterThan(0);
		expect(waiting()).toBe(0);
		expect(flashes).toBe(0);
		expect(viewport.hasAttribute('data-autoscrolling')).toBe(false);
	} finally {
		observer.disconnect();
	}
});

test('growing_the_composer_during_measurement_pins_only_a_transcript_already_at_the_bottom', async () => {
	const idle = vi.spyOn(window, 'requestIdleCallback').mockReturnValue(-1);
	try {
		const screen = await openLongChat();
		await expect.poll(() => idle.mock.calls.length).toBeGreaterThan(0);
		expect(waiting()).toBe(0);
		expect(bottomGap()).toBeLessThanOrEqual(0.5);
		const composer = screen.getByRole('textbox', { name: 'What do you want to learn?' });
		const before = dockReserve();
		await composer.fill(Array(5).fill('A line in the draft.').join('\n'));
		await expect.poll(dockReserve).toBeGreaterThan(before);
		expect(bottomGap()).toBeLessThanOrEqual(0.5);

		const viewport = conversation();
		viewport.scrollTop -= 240;
		await paintedFrames(4);
		const readingTop = viewport.scrollTop;
		const grown = dockReserve();
		await composer.fill(Array(8).fill('A line in the draft.').join('\n'));
		await expect.poll(dockReserve).toBeGreaterThan(grown);
		expect(viewport.scrollTop).toBe(readingTop);
		expect(bottomGap()).toBeGreaterThan(200);
	} finally {
		idle.mockRestore();
	}
});

test('scroll_to_bottom_finishes_smoothly_before_pending_rows_are_measured', async () => {
	const idle = vi.spyOn(window, 'requestIdleCallback').mockReturnValue(-1);
	const keepingView = vi.spyOn(ScrollView.prototype, 'keepingView');
	try {
		const screen = await openLongChat();
		await expect.poll(() => idle.mock.calls.length).toBeGreaterThan(0);
		expect(waiting()).toBe(0);
		const viewport = conversation();
		viewport.scrollTop -= 1500;
		const button = screen.getByRole('button', { name: 'Scroll to bottom' });
		await expect.element(button).toHaveAttribute('data-active', 'true');
		await paintedFrames(12);
		const start = viewport.scrollTop;
		const [measure] = idle.mock.lastCall!;
		idle.mockRestore();
		keepingView.mockClear();

		(button.element() as HTMLElement).click();
		measure({ didTimeout: false, timeRemaining: () => 50 });
		expect(keepingView).not.toHaveBeenCalled();
		await paintedFrames(2);
		expect(bottomGap()).toBeGreaterThan(0.5);
		await expect.poll(() => viewport.scrollTop).toBeGreaterThan(start);
		await expect.poll(bottomGap).toBeLessThanOrEqual(0.5);
		await expect.poll(() => keepingView.mock.calls.length).toBeGreaterThan(0);
		await measured();
		expect(bottomGap()).toBeLessThanOrEqual(0.5);
	} finally {
		idle.mockRestore();
		keepingView.mockRestore();
	}
});

test('the_reading_position_holds_during_a_press_and_the_fill_after_it', async () => {
	const screen = await atTop(exchanges(60));
	expect(conversation().scrollTop).toBe(0);
	const top = topOf(rowOf('u41'));
	press(screen);
	expect(Math.abs(topOf(rowOf('u41')) - top)).toBeLessThan(1);
	expect(rowOf('a40').hasAttribute('data-waiting')).toBe(false);
	expect(rowOf('u21').hasAttribute('data-waiting')).toBe(true);
	expect(await drift(() => topOf(rowOf('u41')))).toBeLessThan(1);
	expect(waiting()).toBe(0);
});

test('a_press_while_still_filling_keeps_the_reading_position_and_fills_everything', async () => {
	const screen = await atTop(exchanges(90));
	const top = topOf(rowOf('u71'));
	press(screen);
	expect(waiting()).toBeGreaterThan(0);
	press(screen);
	expect(Math.abs(topOf(rowOf('u71')) - top)).toBeLessThan(1);
	expect(await drift(() => topOf(rowOf('u71')))).toBeLessThan(1);
	expect(waiting()).toBe(0);
	expect(rowOf('u31').textContent).toContain('Question number 31.');
});

test('a_jump_shows_the_target_without_filling_the_rows_between_first', async () => {
	await atTop(exchanges(60));
	conversation().scrollTop = conversation().scrollHeight;
	await paintedFrames(4);
	clickTick(5);
	expect(rowOf('u5').textContent).toContain('Question number 5.');
	expect(Math.abs(fromTop('u5'))).toBeLessThan(40);
	expect(rowOf('a25').hasAttribute('data-waiting')).toBe(true);
	expect(await drift(() => topOf(rowOf('u5')))).toBeLessThan(1);
	expect(waiting()).toBe(0);
	expect(rowOf('a25').textContent).toContain('Reply number 25.');
});

test('a_jump_to_a_filled_row_scrolls_smoothly', async () => {
	await atTop(exchanges(60));
	await measured();
	clickTick(55);
	await paintedFrames(2);
	expect(Math.abs(fromTop('u55'))).toBeGreaterThan(40);
	await expect.poll(() => Math.abs(fromTop('u55')), { timeout: 5000 }).toBeLessThan(40);
});

test('a_second_jump_while_filling_shows_its_target_at_once', async () => {
	await atTop(exchanges(90));
	clickTick(5);
	clickTick(40);
	expect(rowOf('u40').textContent).toContain('Question number 40.');
	expect(Math.abs(fromTop('u40'))).toBeLessThan(40);
	expect(rowOf('a20').hasAttribute('data-waiting')).toBe(true);
	expect(await drift(() => topOf(rowOf('u40')))).toBeLessThan(1);
	expect(waiting()).toBe(0);
});

test('filling_waits_while_the_learner_scrolls_and_then_finishes_on_its_own', async () => {
	const screen = await atTop(exchanges(60));
	press(screen);
	const left = waiting();
	for (let frame = 0; frame < 20; frame++) {
		conversation().scrollTop += 5;
		await paintedFrames(1);
	}
	expect(waiting()).toBe(left);
	await expect.poll(waiting).toBe(0);
});

test('the_idle_cleanup_is_scheduled_again_once_older_rows_are_filled', async () => {
	const screen = await atTop(exchanges(60));
	cleanup.schedule.mockClear();
	press(screen);
	await paintedFrames(1);
	expect(cleanup.schedule).not.toHaveBeenCalled();
	await expect.poll(waiting).toBe(0);
	await expect.poll(() => cleanup.schedule.mock.calls.length).toBeGreaterThan(0);
});

test('a_reply_streamed_during_a_fill_arrives_filled_and_nothing_is_emptied', async () => {
	let emit: ((event: api.TurnEvent) => void) | undefined;
	vi.mocked(api.streamTurn).mockImplementation((_id, receive, _signal, opened) => {
		emit = receive;
		opened?.();
		return new Promise<boolean>(() => {});
	});
	vi.mocked(api.getSession).mockResolvedValue({
		...teachSession(exchanges(60)),
		turn_in_flight: true
	});
	const screen = await render(SessionThread, { id: 'one' });
	screen.container.style.cssText = 'display:flex;flex-direction:column;height:600px';
	await expect.poll(() => emit).toBeDefined();
	await expect.element(loadPrevious(screen)).toBeInTheDocument();
	await expect.poll(waiting).toBe(0);
	press(screen);
	expect(waiting()).toBeGreaterThan(0);
	/** Only the older rows are kept from a screen reader, never the log. */
	expect(screen.getByRole('log').element().getAttribute('aria-live')).toBeNull();
	expect(rowOf('u21').getAttribute('aria-live')).toBe('off');
	emit!({
		type: 'message_end',
		message: {
			kind: 'assistant',
			entry_id: 'live',
			stop_reason: 'stop',
			parts: [{ type: 'text', text: 'A streamed reply.' }]
		}
	});
	await expect.element(screen.getByText('A streamed reply.')).toBeInTheDocument();
	expect(rowOf('live').hasAttribute('data-waiting')).toBe(false);
	expect(rowOf('live').getAttribute('aria-live')).toBeNull();
	expect(rowOf('a60').textContent).toContain('Reply number 60.');
	await expect.poll(waiting).toBe(0);
});

/** Exchanges where the tutor reads a file before replying: two drawn rows, four entries. */
function exchangesWithToolWork(count: number): Entries {
	return exchanges(count).flatMap((entry): Entries => {
		if (entry.kind !== 'assistant') return [entry];
		const call = `call-${entry.entry_id}`;
		return [
			{
				kind: 'assistant',
				entry_id: `tool-${entry.entry_id}`,
				stop_reason: 'stop',
				parts: [{ type: 'tool_call', tool_call_id: call, tool_name: 'read', arguments: '{}' }]
			},
			{
				kind: 'tool_result',
				entry_id: `result-${entry.entry_id}`,
				tool_call_id: call,
				tool_name: 'read',
				text: 'file contents',
				is_error: false
			},
			entry
		];
	});
}

test('tool_only_replies_do_not_count_towards_the_newest_rows', async () => {
	const screen = await renderScrolling(exchangesWithToolWork(15));
	await expect.element(screen.getByText('Question number 1.')).toBeInTheDocument();
	await expect.element(loadPrevious(screen)).not.toBeInTheDocument();
});

test('loading_previous_messages_adds_forty_drawn_rows_past_tool_only_replies', async () => {
	const screen = await renderScrolling(exchangesWithToolWork(60));
	await expect.element(screen.getByText('Question number 41.')).toBeInTheDocument();
	await expect.element(screen.getByText('Reply number 40.')).not.toBeInTheDocument();
	press(screen);
	await expect.element(screen.getByText('Question number 21.')).toBeInTheDocument();
	await expect.element(screen.getByText('Reply number 20.')).not.toBeInTheDocument();
});

test('a_message_sent_after_reverting_the_first_one_arrives_filled', async () => {
	const screen = await renderScrolling(exchanges(60));
	await expect.element(loadPrevious(screen)).toBeInTheDocument();
	const reload = async (entries: Entries) => {
		vi.mocked(api.getSession).mockResolvedValue({ ...teachSession(entries), rewinds: 1 });
		window.dispatchEvent(new CustomEvent('verstehen:sessions-changed', { detail: 'one' }));
	};
	await reload([]);
	await expect.element(screen.getByText('Reply number 60.')).not.toBeInTheDocument();
	await reload([{ kind: 'user', entry_id: 'again', text: 'Start over.' }]);
	await expect.element(screen.getByText('Start over.')).toBeInTheDocument();
	expect(rowOf('again').getAttribute('aria-live')).toBeNull();
});

test('a_preloaded_thread_renders_the_entry_heading_and_plan_on_mount_without_refetching', async () => {
	const initial: api.SessionDetail = {
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		id: 'one',
		title: 'Slopes lesson',
		kind: 'teach',
		turn_in_flight: false,
		turn_error: null,
		entries: [
			{ kind: 'user', entry_id: 'u', text: 'Study slopes' },
			{
				kind: 'tool_result',
				entry_id: 'p',
				tool_call_id: 'plan',
				tool_name: 'plan_init',
				is_error: false,
				text: 'Plan',
				details: { ok: true, tree: { nodes: [{ id: 'slope', title: 'Measure rise' }], edges: [] } }
			}
		]
	};
	const target = document.createElement('div');
	document.body.append(target);
	const thread = flushSync(() =>
		mount(SessionThreadHost, { target, props: { id: 'one', initial } })
	);
	try {
		expect(target.textContent).toContain('Study slopes');
		expect(target.querySelector('h1')?.textContent).toBe('Slopes lesson');
		expect(target.querySelector('aside')?.textContent).toBe('Measure rise');
		expect(api.getSession).not.toHaveBeenCalled();
		await expect.poll(() => vi.mocked(api.getJobs).mock.calls.length).toBeGreaterThan(0);
		expect(api.getSession).not.toHaveBeenCalled();
	} finally {
		await unmount(thread);
		target.remove();
	}
});
