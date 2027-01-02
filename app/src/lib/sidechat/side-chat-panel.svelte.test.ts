import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import { scheduleCleanup } from '#lib/layout/idle-cleanup.js';
import { rewindPreview } from '#lib/session/revert-fixtures.js';
import { SideChatFeed } from './feed.svelte.js';
import { FakePeer, FakeSocket, installLiveFakes, settle } from './live-fakes.js';
import SideChatPanel from './side-chat-panel.svelte';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSideChats: vi.fn(),
	askSideChat: vi.fn(),
	streamSideChat: vi.fn(),
	stopSideChat: vi.fn(),
	setSideChatShare: vi.fn(),
	uploadImage: vi.fn(),
	getImage: vi.fn(),
	previewRewind: vi.fn(),
	rewindSession: vi.fn()
}));
vi.mock('#lib/layout/idle-cleanup.js', async (original) => ({
	...(await original<typeof import('#lib/layout/idle-cleanup.js')>()),
	scheduleCleanup: vi.fn()
}));
const sent: api.UserImage = { sha256: 'e'.repeat(64), extension: 'png', width: 20, height: 10 };
const png = () => new File([new Uint8Array(4)], 'a.png', { type: 'image/png' });
function pickFile() {
	const input = document.querySelector<HTMLInputElement>('[data-testid="side-chat-image-input"]')!;
	const transfer = new DataTransfer();
	transfer.items.add(png());
	input.files = transfer.files;
	input.dispatchEvent(new Event('change', { bubbles: true }));
}

const user = (text: string) => ({
	id: text,
	role: 'user' as const,
	text,
	stopped: false,
	pending: false
});
const helper = (text: string, extra = {}) => ({
	id: `answer ${text}`,
	role: 'assistant' as const,
	text,
	stopped: false,
	pending: false,
	...extra
});
const thread = (segment: string, messages: api.SideExchange[] = []): api.SideThread => ({
	id: `side_${segment}`,
	anchor: { entry_id: segment, block_text: '' },
	messages,
	share_with_tutor: true
});

let current = $state('b');
const feedFor = (threads: api.SideThread[] = []) => {
	const feed = new SideChatFeed(
		'one',
		() => current,
		() => ''
	);
	feed.threads = threads;
	return feed;
};

beforeEach(() => {
	current = 'b';
	vi.mocked(api.askSideChat).mockReset();
	vi.mocked(api.streamSideChat).mockReset().mockResolvedValue(true);
	vi.mocked(api.setSideChatShare).mockReset().mockResolvedValue(thread('b'));
	vi.mocked(api.stopSideChat).mockReset().mockResolvedValue();
	vi.mocked(api.uploadImage).mockReset().mockResolvedValue(sent);
	vi.mocked(api.getImage)
		.mockReset()
		.mockResolvedValue(new Blob([new Uint8Array(4)], { type: 'image/png' }));
});

test('an_empty_thread_asks_for_a_first_side_question', async () => {
	const screen = await render(SideChatPanel, { feed: feedFor() });
	await expect
		.element(screen.getByRole('textbox', { name: 'Side question' }))
		.toHaveAttribute('aria-placeholder', 'Ask a side question…');
	await expect.element(screen.getByRole('button', { name: 'Send side question' })).toBeDisabled();
	await expect
		.element(screen.getByRole('button', { name: 'Retry answer' }))
		.not.toBeInTheDocument();
});

test('a_streaming_answer_shows_answering_until_text_arrives_and_offers_stop', async () => {
	const feed = feedFor([thread('b', [user('Why?')])]);
	feed.live = { side_b: '' };
	const screen = await render(SideChatPanel, { feed });
	await expect.element(screen.getByText('Answering')).toBeVisible();
	await expect
		.element(screen.getByRole('button', { name: 'Retry answer' }))
		.not.toBeInTheDocument();
	feed.live = { side_b: 'Because **reasons**' };
	await expect.element(screen.getByText('reasons')).toBeVisible();
	await expect.element(screen.getByText('Answering')).not.toBeInTheDocument();
	await screen.getByRole('button', { name: 'Stop side answer' }).click();
	expect(api.stopSideChat).toHaveBeenCalledWith('one', 'side_b');
});

test('a_stopped_answer_keeps_its_text_and_says_stopped', async () => {
	const feed = feedFor([thread('b', [user('Why?'), helper('Partial text', { stopped: true })])]);
	const screen = await render(SideChatPanel, { feed });
	await expect.element(screen.getByText('Partial text')).toBeVisible();
	await expect.element(screen.getByText('Stopped')).toBeVisible();
	await expect
		.element(screen.getByRole('button', { name: 'Retry answer' }))
		.not.toBeInTheDocument();
});

test('a_failed_answer_shows_its_error_and_retry_asks_again_on_the_same_thread', async () => {
	const failed = thread('b', [user('Why?'), helper('', { error: 'Provider failed' })]);
	const feed = feedFor([failed]);
	vi.mocked(api.askSideChat).mockResolvedValue(failed);
	const screen = await render(SideChatPanel, { feed });
	await expect.element(screen.getByText('Provider failed')).toBeVisible();
	await screen.getByRole('button', { name: 'Retry answer' }).click();
	expect(api.askSideChat).toHaveBeenCalledWith(
		'one',
		expect.objectContaining({ retry: true, thread_id: 'side_b', text: '' })
	);
});

test('a_failed_ask_keeps_the_question_in_the_draft', async () => {
	const feed = feedFor();
	vi.mocked(api.askSideChat).mockRejectedValue(new api.ApiError(409, undefined, 'Still answering'));
	const screen = await render(SideChatPanel, { feed });
	const input = screen.getByRole('textbox', { name: 'Side question' });
	await input.fill('What is slope?');
	await screen.getByRole('button', { name: 'Send side question' }).click();
	await expect.element(screen.getByText('Still answering')).toBeVisible();
	await expect.element(input).toHaveTextContent('What is slope?');
});

test('drafts_are_kept_per_thread', async () => {
	const feed = feedFor([thread('a', [user('Earlier')]), thread('b')]);
	const screen = await render(SideChatPanel, { feed });
	const input = screen.getByRole('textbox', { name: 'Side question' });
	await input.fill('Draft for b');
	feed.open('a');
	await expect.element(input).toHaveTextContent('');
	await input.fill('Draft for a');
	feed.goToCurrentStep();
	await expect.element(input).toHaveTextContent('Draft for b');
	feed.open('a');
	await expect.element(input).toHaveTextContent('Draft for a');
});

test('go_to_current_step_appears_only_off_the_current_segment', async () => {
	const feed = feedFor([thread('a', [user('Earlier')]), thread('b')]);
	const screen = await render(SideChatPanel, { feed });
	await expect.element(screen.getByTestId('side-current-step')).not.toBeInTheDocument();
	feed.open('a');
	await expect.element(screen.getByTestId('side-current-step')).toBeVisible();
	await screen.getByTestId('side-current-step').click();
	await expect.element(screen.getByTestId('side-current-step')).not.toBeInTheDocument();
	expect(feed.segmentId).toBe('b');
});

test('an_attached_image_alone_can_be_asked_and_leaves_the_composer_once_saved', async () => {
	const asked = thread('b', [{ ...user(''), images: [sent] }]);
	vi.mocked(api.askSideChat).mockResolvedValue(asked);
	const screen = await render(SideChatPanel, { feed: feedFor() });
	await expect.element(screen.getByRole('button', { name: 'Send side question' })).toBeDisabled();
	await expect.element(screen.getByRole('button', { name: 'Attach image' })).toBeVisible();
	pickFile();
	await expect
		.element(screen.getByTestId('composer-image'))
		.toHaveAttribute('data-status', 'ready');
	await screen.getByRole('button', { name: 'Send side question' }).click();
	expect(api.askSideChat).toHaveBeenCalledWith(
		'one',
		expect.objectContaining({ text: '', images: [sent] })
	);
	await expect.element(screen.getByTestId('composer-image')).not.toBeInTheDocument();
});

test('a_failed_ask_keeps_the_attached_image', async () => {
	vi.mocked(api.askSideChat).mockRejectedValue(new Error('offline'));
	const screen = await render(SideChatPanel, { feed: feedFor() });
	pickFile();
	await expect
		.element(screen.getByTestId('composer-image'))
		.toHaveAttribute('data-status', 'ready');
	await screen.getByRole('button', { name: 'Send side question' }).click();
	await expect.element(screen.getByText('offline')).toBeVisible();
	await expect.element(screen.getByTestId('composer-image')).toBeVisible();
});

test('a_text_only_model_blocks_side_question_images', async () => {
	const screen = await render(SideChatPanel, { feed: feedFor(), acceptsImages: false });
	await screen.getByRole('button', { name: 'Attach image' }).click();
	await expect
		.element(screen.getByTestId('composer-images-notice'))
		.toHaveTextContent('Current model does not accept images');
	await expect.element(screen.getByTestId('composer-image')).not.toBeInTheDocument();
});

test('a_pasted_image_attaches_to_the_side_question', async () => {
	const screen = await render(SideChatPanel, { feed: feedFor() });
	const transfer = new DataTransfer();
	transfer.items.add(png());
	const paste = new ClipboardEvent('paste', {
		clipboardData: transfer,
		bubbles: true,
		cancelable: true
	});
	const input = screen.getByRole('textbox', { name: 'Side question' });
	await expect.element(input).toBeInTheDocument();
	input.element().dispatchEvent(paste);
	expect(paste.defaultPrevented).toBe(true);
	await expect.element(screen.getByTestId('composer-image')).toBeVisible();
});

test('sent_side_question_images_show_above_the_text_and_open_the_zoom_dialog', async () => {
	const feed = feedFor([thread('b', [{ ...user('What is this?'), images: [sent] }])]);
	const screen = await render(SideChatPanel, { feed });
	await expect.element(screen.getByText('What is this?')).toBeVisible();
	await screen.getByTestId('message-image').click();
	expect(api.getImage).toHaveBeenCalledWith('e'.repeat(64), 'png', expect.any(AbortSignal));
	await expect.element(screen.getByTestId('zoom-close')).toBeVisible();
});

test('an_image_only_side_question_shows_no_empty_text', async () => {
	const feed = feedFor([thread('b', [{ ...user(''), images: [sent] }])]);
	const screen = await render(SideChatPanel, { feed });
	await expect.element(screen.getByTestId('message-image')).toBeVisible();
	expect(screen.getByTestId('side-learner-message').element().querySelector('p')).toBeNull();
});

test('a_failed_send_restores_images_to_its_own_thread_after_switching_threads', async () => {
	const feed = feedFor([thread('a', [user('Earlier')]), thread('b')]);
	let fail: (error: Error) => void = () => {};
	vi.mocked(api.askSideChat).mockReturnValue(
		new Promise((_resolve, reject) => {
			fail = reject;
		})
	);
	const screen = await render(SideChatPanel, { feed });
	pickFile();
	await expect
		.element(screen.getByTestId('composer-image'))
		.toHaveAttribute('data-status', 'ready');
	await screen.getByRole('button', { name: 'Send side question' }).click();
	feed.open('a');
	await expect.element(screen.getByTestId('composer-image')).not.toBeInTheDocument();
	fail(new Error('offline'));
	await expect.poll(() => feed.errors['side_b']).toBeDefined();
	await expect.element(screen.getByTestId('composer-image')).not.toBeInTheDocument();
	feed.goToCurrentStep();
	await expect.element(screen.getByTestId('composer-image')).toBeVisible();
});

test('attached_images_survive_remounting_the_panel_and_clear_when_the_feed_is_disposed', async () => {
	const feed = feedFor();
	const first = await render(SideChatPanel, { feed });
	pickFile();
	await expect.element(first.getByTestId('composer-image')).toHaveAttribute('data-status', 'ready');
	await first.unmount();
	const second = await render(SideChatPanel, { feed });
	await expect.element(second.getByTestId('composer-image')).toBeVisible();
	feed.dispose();
	await expect.element(second.getByTestId('composer-image')).not.toBeInTheDocument();
});

test('send_to_main_is_on_by_default_and_turned_off_before_asking_creates_a_private_thread', async () => {
	vi.mocked(api.askSideChat).mockResolvedValue({
		...thread('b', [user('Why?')]),
		share_with_tutor: false
	});
	const feed = feedFor();
	const screen = await render(SideChatPanel, { feed });
	const toggle = screen.getByRole('switch', { name: 'Send to main' });
	await expect.element(toggle).toBeChecked();
	await toggle.click();
	await expect.element(toggle).not.toBeChecked();
	expect(api.setSideChatShare).not.toHaveBeenCalled();
	await screen.getByRole('textbox', { name: 'Side question' }).fill('Why?');
	await screen.getByRole('button', { name: 'Send side question' }).click();
	expect(api.askSideChat).toHaveBeenCalledWith(
		'one',
		expect.objectContaining({ anchor: { entry_id: 'b' }, share_with_tutor: false })
	);
	await expect.poll(() => feed.pendingShare).toEqual({});
	await expect.element(toggle).not.toBeChecked();
	expect(api.setSideChatShare).not.toHaveBeenCalled();
});

test('a_toggle_while_the_first_question_is_being_saved_is_kept', async () => {
	let save: (saved: api.SideThread) => void = () => {};
	vi.mocked(api.askSideChat).mockReturnValue(new Promise((resolve) => (save = resolve)));
	const feed = feedFor();
	const screen = await render(SideChatPanel, { feed });
	await screen.getByRole('textbox', { name: 'Side question' }).fill('Why?');
	await screen.getByRole('button', { name: 'Send side question' }).click();
	const toggle = screen.getByRole('switch', { name: 'Send to main' });
	await toggle.click();
	save(thread('b', [user('Why?')]));
	await expect
		.poll(() => vi.mocked(api.setSideChatShare).mock.calls)
		.toEqual([['one', 'side_b', false]]);
	await expect.element(toggle).not.toBeChecked();
});

test('a_saved_thread_toggles_at_once_and_reverts_with_the_error_when_saving_fails', async () => {
	const feed = feedFor([thread('b', [user('Why?')])]);
	const screen = await render(SideChatPanel, { feed });
	const toggle = screen.getByRole('switch', { name: 'Send to main' });
	await toggle.click();
	expect(api.setSideChatShare).toHaveBeenCalledWith('one', 'side_b', false);
	await expect.element(toggle).not.toBeChecked();
	vi.mocked(api.setSideChatShare).mockRejectedValue(new Error('offline'));
	await toggle.click();
	await expect.element(screen.getByText('offline')).toBeVisible();
	await expect.element(toggle).not.toBeChecked();
});

test('overlapping_toggle_failures_roll_back_to_the_last_confirmed_state', async () => {
	let failFirst: (error: Error) => void = () => {};
	vi.mocked(api.setSideChatShare).mockReturnValueOnce(
		new Promise((_resolve, reject) => (failFirst = reject))
	);
	const feed = feedFor([thread('b', [user('Why?')])]);
	const screen = await render(SideChatPanel, { feed });
	const toggle = screen.getByRole('switch', { name: 'Send to main' });
	await expect.element(toggle).toBeChecked();

	await toggle.click();
	await expect.element(toggle).not.toBeChecked();
	await toggle.click();
	await expect.element(toggle).toBeChecked();

	failFirst(new Error('offline'));
	await expect.element(toggle).toBeChecked();
	expect(api.setSideChatShare).toHaveBeenCalledTimes(1);
});

test('a_reverted_side_question_replaces_its_threads_unsent_draft_after_a_warning', async () => {
	const question = { ...user('Why?'), quotes: ['The passage'], images: [sent] };
	const feed = feedFor([thread('b', [user('Earlier'), question, helper('Because')])]);
	vi.mocked(api.previewRewind).mockResolvedValue(rewindPreview({ side_messages: 2 }));
	vi.mocked(api.rewindSession).mockResolvedValue(null);
	vi.mocked(api.getSideChats).mockResolvedValue({
		threads: [thread('b', [user('Earlier')])],
		answering: {}
	});
	feed.pendingQuote = 'Unsent passage';
	feed.setDraft('Unsent text');
	feed.images.addUploaded([{ ...sent, sha256: 'f'.repeat(64) }]);
	const screen = await render(SideChatPanel, { feed });
	const revert = screen.getByRole('button', { name: 'Revert this side question' }).last();
	(revert.element() as HTMLElement).focus();
	await revert.click();
	const losses = screen.getByTestId('revert-losses');
	await expect.element(losses).toMatchTextContent(/2 side messages/);
	await expect
		.element(losses)
		.toMatchTextContent(/Your unsent side question \(text, 1 quote, 1 image\)/);
	await screen.getByRole('button', { name: 'Cancel' }).click();
	expect([feed.draft, feed.pendingQuote]).toEqual(['Unsent text', 'Unsent passage']);
	expect(feed.images.uploaded).toHaveLength(1);
	await revert.click();
	await expect.element(losses).toBeVisible();
	await screen.getByRole('button', { name: 'Revert', exact: true }).click();
	await expect.element(screen.getByText('Because')).not.toBeInTheDocument();
	const field = screen.getByRole('textbox', { name: 'Side question' });
	await expect.element(field).toHaveTextContent('Why?');
	await expect.element(field).toHaveFocus();
	await expect.element(screen.getByTestId('side-pending-quote')).toHaveTextContent('The passage');
	expect(feed.images.uploaded).toEqual([sent]);
	const target = { entry_id: 'Why?', thread_id: 'side_b' };
	expect(api.rewindSession).toHaveBeenCalledWith('one', expect.any(String), target, 'v');
});

/** A side question whose revert the server commits while its reply is lost. */
async function loseTheSideReply(prepare: (feed: SideChatFeed) => void) {
	const question = { ...user('Why?'), quotes: ['The passage'], images: [sent] };
	const feed = feedFor([thread('b', [user('Earlier'), question, helper('Because')])]);
	prepare(feed);
	vi.mocked(api.rewindSession).mockRejectedValueOnce(new TypeError('Failed to fetch'));
	await expect(feed.revert('side_b', 'Why?', 'v', 'r')).rejects.toThrow('Failed to fetch');
	vi.mocked(api.getSideChats).mockResolvedValue({
		threads: [thread('b', [user('Earlier')])],
		answering: {}
	});
	return feed;
}
const other = { ...sent, sha256: 'f'.repeat(64) };

test('side_work_added_after_a_lost_revert_reply_joins_the_restored_question', async () => {
	const feed = await loseTheSideReply((feed) => feed.setDraft('Confirmed'));
	feed.setDraft('Written since');
	feed.pendingQuote = 'New passage';
	feed.images.addUploaded([other]);
	await feed.refresh();
	expect(feed.draft).toBe('> The passage\n\nWhy?\n\nWritten since');
	expect(feed.pendingQuote).toBe('New passage');
	expect(feed.images.uploaded).toEqual([sent, other]);
	await feed.refresh();
	expect(feed.draft).toBe('> The passage\n\nWhy?\n\nWritten since');
});

test.each(['', 'New text'])('an_offscreen_revert_keeps_its_quote_with_draft_%s', async (added) => {
	const feed = await loseTheSideReply((feed) => feed.setDraft(''));
	feed.setDraft(added);
	feed.open('a', 'Another passage');
	await feed.refresh();
	expect(feed.pendingQuote).toBe('Another passage');
	feed.open('b');
	expect(feed.draft).toBe(added ? '> The passage\n\nWhy?\n\nNew text' : '> The passage\n\nWhy?');
	expect(feed.images.uploaded).toEqual([sent]);
});

test('a_confirmed_side_draft_is_still_replaced_after_a_lost_revert_reply', async () => {
	const feed = await loseTheSideReply((feed) => {
		feed.setDraft('Confirmed');
		feed.pendingQuote = 'Confirmed passage';
	});
	await feed.refresh();
	expect([feed.draft, feed.pendingQuote]).toEqual(['Why?', 'The passage']);
	expect(feed.images.uploaded).toEqual([sent]);
});

test('a_side_revert_the_server_never_received_restores_nothing', async () => {
	const feed = await loseTheSideReply((feed) => feed.setDraft('Mine'));
	vi.mocked(api.getSideChats).mockResolvedValue({ threads: feed.threads, answering: {} });
	await feed.refresh();
	expect(feed.draft).toBe('Mine');
});

test('a_finished_side_answer_schedules_a_memory_cleanup', async () => {
	const asked = thread('b', [user('Why?')]);
	vi.mocked(api.askSideChat).mockResolvedValue(asked);
	vi.mocked(api.streamSideChat).mockImplementation(async (_session, _thread, onEvent) => {
		onEvent({ type: 'done' });
		return true;
	});
	vi.mocked(scheduleCleanup).mockClear();
	const screen = await render(SideChatPanel, { feed: feedFor() });
	await screen.getByRole('textbox', { name: 'Side question' }).fill('Why?');
	await screen.getByRole('button', { name: 'Send side question' }).click();
	await expect.poll(() => vi.mocked(scheduleCleanup).mock.calls.length).toBeGreaterThan(0);
});

let restoreLive = () => {};
afterEach(() => restoreLive());

async function startLive(feed: SideChatFeed) {
	({ restore: restoreLive } = installLiveFakes());
	vi.mocked(api.getSideChats).mockReset().mockResolvedValue({ threads: [], answering: {} });
	const screen = await render(SideChatPanel, { feed });
	await screen.getByTestId('side-live-start').click();
	await settle();
	const socket = FakeSocket.instances[0]!;
	socket.open();
	socket.receive({ type: 'answer', sdp: 'remote-answer' });
	await settle();
	FakePeer.instances[0]!.connect();
	return { screen, socket };
}

test('live_explains_codex_usage_and_saving_before_it_starts', async () => {
	const screen = await render(SideChatPanel, { feed: feedFor() });
	await expect
		.element(screen.getByTestId('side-live-hint'))
		.toHaveTextContent(
			"Live counts toward your Codex limit, even when muted. Speech is saved to each step's side chat."
		);
	await expect.element(screen.getByTestId('side-live-start')).toBeEnabled();
});

test('live_sends_the_segment_and_the_unsaved_send_to_main_choice_with_the_offer', async () => {
	const feed = feedFor();
	feed.setShareWithTutor(false);
	const { screen, socket } = await startLive(feed);

	expect(socket.sent).toEqual([
		{ type: 'offer', sdp: 'local-offer', segmentId: 'b', shareWithTutor: false }
	]);
	await expect.element(screen.getByTestId('side-live-status')).toHaveTextContent('Listening');
	await expect.element(screen.getByTestId('side-share-toggle')).toBeEnabled();
	feed.setDraft('typed while live');
	await expect.element(screen.getByRole('button', { name: 'Send side question' })).toBeEnabled();
});

test('live_shows_captions_and_mute_and_hang_up_reload_the_saved_side_chat', async () => {
	const feed = feedFor();
	const { screen, socket } = await startLive(feed);
	socket.receive({ type: 'delta', role: 'user', delta: 'What is a tan' });
	await expect
		.element(screen.getByTestId('side-live-caption'))
		.toHaveTextContent('You: What is a tan');
	socket.receive({ type: 'transcript', role: 'user', text: 'What is a tangent?' });
	await expect
		.element(screen.getByTestId('side-live-caption'))
		.toHaveTextContent('You: What is a tangent?');

	await screen.getByRole('button', { name: 'Mute microphone' }).click();
	await expect.element(screen.getByTestId('side-live-status')).toHaveTextContent('Muted');
	await screen.getByRole('button', { name: 'Unmute microphone' }).click();

	vi.mocked(api.getSideChats).mockResolvedValue({
		threads: [thread('b', [user('What is a tangent?'), helper('A line that touches.')])],
		answering: {}
	});
	await screen.getByRole('button', { name: 'Hang up' }).click();
	await expect.poll(() => socket.sent.at(-1)).toEqual({ type: 'stop' });
	expect(api.getSideChats).not.toHaveBeenCalled();
	socket.receive({ type: 'closed' });
	await expect.element(screen.getByText('A line that touches.')).toBeVisible();
	await expect.element(screen.getByTestId('side-live')).not.toBeInTheDocument();
	await expect.element(screen.getByTestId('side-share-toggle')).toBeEnabled();
});

test('live_can_start_for_the_current_step_while_viewing_an_older_thread', async () => {
	const feed = feedFor([thread('a', [user('Earlier')]), thread('b')]);
	feed.open('a');
	const { socket } = await startLive(feed);
	expect(socket.sent[0]).toMatchObject({ type: 'offer', segmentId: 'b' });
});

test('changing_steps_and_unmounting_the_panel_keep_the_call', async () => {
	const feed = feedFor([thread('a', [user('Earlier')]), thread('b')]);
	const { screen, socket } = await startLive(feed);
	feed.open('a');
	current = 'c';
	await settle();
	await screen.unmount();
	expect(socket.sent).toHaveLength(1);
	expect(feed.voice.status).toBe('live');
	expect(FakePeer.instances[0]!.closed).toBe(false);
	feed.dispose();
	expect(socket.sent.at(-1)).toEqual({ type: 'stop' });
	expect(FakePeer.instances[0]!.closed).toBe(true);
});

test('a_saved_live_call_spends_the_unsaved_threads_send_to_main_choice', async () => {
	const feed = feedFor();
	feed.setShareWithTutor(false);
	const { socket } = await startLive(feed);
	vi.mocked(api.getSideChats).mockResolvedValue({
		threads: [{ ...thread('b', [user('Hi'), helper('Hello')]), share_with_tutor: false }],
		answering: {}
	});
	socket.receive({ type: 'closed' });

	await expect.poll(() => feed.pendingShare).toEqual({});
	expect(feed.shareWithTutor).toBe(false);
});

test('live_waits_for_the_confirmed_sharing_choice', async () => {
	const feed = feedFor([thread('b')]);
	const save = Promise.withResolvers<api.SideThread>();
	vi.mocked(api.setSideChatShare).mockReturnValueOnce(save.promise);
	feed.setShareWithTutor(false);
	expect(feed.canStartLive).toBe(false);
	await feed.startLive();
	expect(feed.voice.status).toBe('idle');
	save.reject(new Error('Offline'));
	await settle();
	expect(feed.shareWithTutor).toBe(true);
	expect(feed.canStartLive).toBe(true);
});

test('long_live_calls_keep_the_latest_caption_visible', async () => {
	const { socket } = await startLive(feedFor());
	socket.receive({ type: 'transcript', role: 'user', text: 'Question 0' });
	await settle();
	const log = document.querySelector<HTMLElement>('[data-testid="side-live-captions"]')!;
	log.style.cssText = 'max-height:80px;overflow-y:auto';
	for (let turn = 1; turn < 20; turn++) {
		socket.receive({ type: 'transcript', role: 'user', text: 'Question ' + turn });
	}
	await settle();
	expect(log.scrollTop).toBeGreaterThan(0);
	expect(log.scrollHeight - log.clientHeight - log.scrollTop).toBeLessThan(2);
	socket.receive({ type: 'closed' });
});

test('live_uses_sharing_changes_made_while_waiting_for_microphone_permission', async () => {
	const { getUserMedia, restore } = installLiveFakes();
	restoreLive = restore;
	const permission = Promise.withResolvers<void>();
	const allow = getUserMedia.getMockImplementation()!;
	getUserMedia.mockImplementation(async () => {
		await permission.promise;
		return allow();
	});
	const feed = feedFor();
	feed.open('a');
	feed.setShareWithTutor(false);
	feed.open('b');
	const started = feed.startLive();
	try {
		feed.setShareWithTutor(false);
		expect(FakeSocket.instances).toEqual([]);
		permission.resolve();
		await started;
		const socket = FakeSocket.instances[0]!;
		socket.open();
		expect(socket.sent).toEqual([
			{ type: 'offer', sdp: 'local-offer', segmentId: 'b', shareWithTutor: false },
			{ type: 'share', segmentId: 'a', shareWithTutor: false }
		]);
	} finally {
		feed.dispose();
	}
});

test('live_waits_for_a_sharing_patch_started_before_the_socket_opens', async () => {
	({ restore: restoreLive } = installLiveFakes());
	const feed = feedFor([thread('b')]);
	const patch = Promise.withResolvers<api.SideThread>();
	vi.mocked(api.setSideChatShare).mockReturnValueOnce(patch.promise);
	try {
		await feed.startLive();
		const socket = FakeSocket.instances[0]!;
		feed.setShareWithTutor(false);
		socket.open();
		expect(socket.sent).toEqual([]);
		expect(api.setSideChatShare).toHaveBeenCalledWith('one', 'side_b', false);
		patch.resolve({ ...thread('b'), share_with_tutor: false });
		await expect
			.poll(() => socket.sent)
			.toEqual([{ type: 'offer', sdp: 'local-offer', segmentId: 'b', shareWithTutor: false }]);
		feed.setShareWithTutor(true);
		expect(socket.sent.at(-1)).toEqual({ type: 'share', segmentId: 'b', shareWithTutor: true });
		expect(api.setSideChatShare).toHaveBeenCalledTimes(1);
	} finally {
		feed.dispose();
	}
});
