import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import { SideChatFeed } from './feed.svelte.js';
import SideChatPanel from './side-chat-panel.svelte';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSideChats: vi.fn(),
	askSideChat: vi.fn(),
	streamSideChat: vi.fn(),
	stopSideChat: vi.fn(),
	uploadImage: vi.fn(),
	getImage: vi.fn()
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
	messages
});

let current = 'b';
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
		expect.objectContaining({ retry: true, thread_id: 'side_b', text: '' }),
		expect.anything()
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
		expect.objectContaining({ text: '', images: [sent] }),
		expect.anything()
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
