import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { userEvent, type Locator } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import { ComposerImages } from '#lib/session/composer-images.svelte.js';
import Composer from './composer.svelte';

const connection = vi.hoisted(() => ({ mode: 'sidecar' as 'sidecar' | 'remote' }));
vi.mock('#lib/api/connection.js', async (original) => ({
	...(await original<typeof import('#lib/api/connection.js')>()),
	clientMode: () => connection.mode
}));
vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	uploadImage: vi.fn()
}));

const stored: api.UserImage = { sha256: 'a'.repeat(64), extension: 'png', width: 8, height: 6 };
const png = (name = 'a.png') => new File([new Uint8Array(4)], name, { type: 'image/png' });
const transferOf = (...files: File[]) => {
	const transfer = new DataTransfer();
	files.forEach((file) => transfer.items.add(file));
	return transfer;
};
const imageInput = () =>
	document.querySelector<HTMLInputElement>('[data-testid="composer-image-input"]')!;
async function editor(screen: { getByRole: (role: 'textbox') => Locator }) {
	await expect.element(screen.getByRole('textbox')).toBeInTheDocument();
	return screen.getByRole('textbox').element();
}
function pickFiles(...files: File[]) {
	imageInput().files = transferOf(...files).files;
	imageInput().dispatchEvent(new Event('change', { bubbles: true }));
}

beforeEach(() => {
	connection.mode = 'sidecar';
	vi.mocked(api.uploadImage).mockReset().mockResolvedValue(stored);
});
test('enter_sends_but_shift_enter_keeps_a_newline', async () => {
	const send = vi.fn();
	const screen = await render(Composer, { onsend: send });
	await screen.getByRole('textbox').fill('Algebra');
	await userEvent.keyboard('{Shift>}{Enter}{/Shift}');
	expect(send).not.toHaveBeenCalled();
	await userEvent.keyboard('{Enter}');
	expect(send).toHaveBeenCalledOnce();
});
test('enter_in_a_list_continues_it_and_ctrl_enter_sends', async () => {
	const send = vi.fn();
	const screen = await render(Composer, { onsend: send });
	await screen.getByRole('textbox').click();
	await userEvent.keyboard('- one{Enter}two');
	expect(send).not.toHaveBeenCalled();
	await userEvent.keyboard('{Control>}{Enter}{/Control}');
	expect(send).toHaveBeenCalledOnce();
});
test('running_turn_exposes_stop_instead_of_send', async () => {
	const stop = vi.fn();
	const screen = await render(Composer, { busy: true, onsend: vi.fn(), onstop: stop });
	await screen.getByRole('button', { name: 'Stop', exact: true }).click();
	expect(stop).toHaveBeenCalledOnce();
	await expect
		.element(screen.getByRole('button', { name: 'Send', exact: true }))
		.not.toBeInTheDocument();
});

test('running_turn_sends_typed_text_with_enter_or_send_and_empty_enter_stops', async () => {
	const send = vi.fn();
	const stop = vi.fn();
	const screen = await render(Composer, { busy: true, onsend: send, onstop: stop });
	await screen.getByRole('textbox').fill('Use a bike');
	await userEvent.keyboard('{Enter}');
	expect(send).toHaveBeenCalledOnce();
	await screen.getByRole('button', { name: 'Send', exact: true }).click();
	expect(send).toHaveBeenCalledTimes(2);
	await screen.getByRole('textbox').fill('');
	await userEvent.keyboard('{Enter}');
	expect(stop).toHaveBeenCalledOnce();
});

test('next_problem_replaces_send_for_an_empty_draft_and_enter_sends_it', async () => {
	const next = vi.fn();
	const send = vi.fn();
	const screen = await render(Composer, { nextReady: true, onsend: send, onnext: next });
	await expect.element(screen.getByTestId('next-problem')).toBeVisible();
	await expect
		.element(screen.getByRole('button', { name: 'Send', exact: true }))
		.not.toBeInTheDocument();
	await screen.getByRole('textbox').click();
	await userEvent.keyboard('{Enter}');
	expect(next).toHaveBeenCalledOnce();
	await screen.getByTestId('next-problem').click();
	expect(next).toHaveBeenCalledTimes(2);
	expect(send).not.toHaveBeenCalled();
});

test('typing_turns_next_problem_back_into_send_and_enter_outside_the_field_moves_on', async () => {
	const next = vi.fn();
	const send = vi.fn();
	const screen = await render(Composer, { nextReady: true, onsend: send, onnext: next });
	await userEvent.keyboard('{Enter}');
	expect(next).toHaveBeenCalledOnce();
	await screen.getByRole('textbox').fill('Why is that so?');
	await expect.element(screen.getByTestId('next-problem')).not.toBeInTheDocument();
	await userEvent.keyboard('{Enter}');
	expect(send).toHaveBeenCalledOnce();
	expect(next).toHaveBeenCalledOnce();
});

test('reference_chips_show_name_page_and_quote_and_can_be_removed', async () => {
	const remove = vi.fn();
	const screen = await render(Composer, {
		onsend: vi.fn(),
		references: [
			{ path: '/n/lecture4.pdf', name: 'lecture4.pdf', page: 12, quote: 'Entropy grows' },
			{ path: '/n/a.md', name: 'a.md', page: null, quote: null }
		],
		onremovereference: remove
	});
	const chips = screen.getByTestId('composer-references');
	expect(chips.element().textContent).toContain('lecture4.pdf');
	expect(chips.element().textContent).toContain('p. 12');
	expect(chips.element().textContent).toContain('Entropy grows');
	await screen.getByRole('button', { name: 'Remove reference a.md' }).click();
	expect(remove).toHaveBeenCalledWith(1);
});

test('a_new_focus_token_focuses_the_input', async () => {
	const screen = await render(Composer, { onsend: vi.fn(), focusToken: 0 });
	await expect.element(screen.getByRole('textbox')).not.toHaveFocus();
	await screen.rerender({ onsend: vi.fn(), focusToken: 1 });
	await expect.element(screen.getByRole('textbox')).toHaveFocus();
});

test('more_than_five_quotes_show_a_limit_and_block_sending', async () => {
	const send = vi.fn();
	const references = Array.from({ length: 7 }, (_, page) => ({
		path: '/n/a.pdf',
		name: 'a.pdf',
		page: page + 1,
		quote: `Quote ${page}`
	}));
	const screen = await render(Composer, { onsend: send, references });
	await screen.getByRole('textbox').fill('Explain');
	await expect
		.element(screen.getByTestId('composer-references-limit'))
		.toHaveTextContent('At most 5 quotes per message — remove 2 to send.');
	await userEvent.keyboard('{Enter}');
	expect(send).not.toHaveBeenCalled();
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeDisabled();
});

test('the_input_is_one_line_shorter', async () => {
	const screen = await render(Composer, { onsend: vi.fn() });
	const className = (await editor(screen)).className;
	expect(className).toContain('min-h-14');
	expect(className).not.toContain('min-h-20');
});

test('desktop_attach_opens_a_menu_of_image_file_and_folder', async () => {
	const file = vi.fn();
	const folder = vi.fn();
	const screen = await render(Composer, {
		onsend: vi.fn(),
		onattachfile: file,
		onattachfolder: folder
	});
	await screen.getByTestId('composer-attach').click();
	await expect.element(screen.getByTestId('composer-attach-image')).toBeVisible();
	await screen.getByTestId('composer-attach-file').click();
	expect(file).toHaveBeenCalledOnce();
	await screen.getByTestId('composer-attach').click();
	await screen.getByTestId('composer-attach-folder').click();
	expect(folder).toHaveBeenCalledOnce();
});

test('the_menu_image_entry_opens_the_image_picker', async () => {
	const screen = await render(Composer, { onsend: vi.fn(), onattachfile: vi.fn() });
	const open = vi.spyOn(imageInput(), 'click').mockImplementation(() => {});
	await screen.getByTestId('composer-attach').click();
	await screen.getByTestId('composer-attach-image').click();
	expect(open).toHaveBeenCalledOnce();
});

test('the_menu_image_entry_shows_the_text_only_notice_without_opening_the_picker', async () => {
	const file = vi.fn();
	const screen = await render(Composer, {
		onsend: vi.fn(),
		onattachfile: file,
		acceptsImages: false
	});
	const open = vi.spyOn(imageInput(), 'click').mockImplementation(() => {});
	await screen.getByTestId('composer-attach').click();
	await screen.getByTestId('composer-attach-image').click();
	expect(open).not.toHaveBeenCalled();
	await expect
		.element(screen.getByTestId('composer-images-notice'))
		.toHaveTextContent('Current model does not accept images');
	await expect.element(screen.getByTestId('composer-attach-image')).not.toBeInTheDocument();
	await screen.getByTestId('composer-attach').click();
	await screen.getByTestId('composer-attach-file').click();
	expect(file).toHaveBeenCalledOnce();
});

test('a_remote_client_attach_opens_the_image_picker_without_a_menu', async () => {
	connection.mode = 'remote';
	const screen = await render(Composer, { onsend: vi.fn(), onattachfile: vi.fn() });
	const open = vi.spyOn(imageInput(), 'click').mockImplementation(() => {});
	await screen.getByTestId('composer-attach').click();
	expect(open).toHaveBeenCalledOnce();
	await expect.element(screen.getByTestId('composer-attach-image')).not.toBeInTheDocument();
});

test('picked_pasted_and_dropped_images_upload_and_can_be_removed', async () => {
	const images = new ComposerImages();
	const screen = await render(Composer, { onsend: vi.fn(), images });
	pickFiles(png('picked.png'));
	await expect.poll(() => images.uploaded).toEqual([stored]);
	const pasted = new ClipboardEvent('paste', {
		clipboardData: transferOf(png('pasted.png')),
		bubbles: true,
		cancelable: true
	});
	(await editor(screen)).dispatchEvent(pasted);
	expect(pasted.defaultPrevented).toBe(true);
	const dropped = new DragEvent('drop', {
		dataTransfer: transferOf(png('dropped.png')),
		bubbles: true,
		cancelable: true
	});
	(await editor(screen)).dispatchEvent(dropped);
	await expect.poll(() => images.uploaded.length).toBe(3);
	await expect.element(screen.getByTestId('composer-image').nth(2)).toBeVisible();
	await screen.getByRole('button', { name: 'Remove image picked.png' }).click();
	expect(images.items.map((item) => item.name)).toEqual(['pasted.png', 'dropped.png']);
});

test('a_text_paste_is_inserted_as_markdown', async () => {
	const images = new ComposerImages();
	const screen = await render(Composer, { onsend: vi.fn(), images });
	const transfer = new DataTransfer();
	transfer.setData('text/plain', 'hello');
	const paste = new ClipboardEvent('paste', {
		clipboardData: transfer,
		bubbles: true,
		cancelable: true
	});
	(await editor(screen)).dispatchEvent(paste);
	await expect.element(screen.getByRole('textbox')).toHaveTextContent('hello');
	expect(images.items).toEqual([]);
});

test('a_sixth_image_is_refused_with_a_notice', async () => {
	const images = new ComposerImages();
	const screen = await render(Composer, { onsend: vi.fn(), images });
	pickFiles(...Array.from({ length: 6 }, (_, index) => png(`${index}.png`)));
	await expect
		.element(screen.getByTestId('composer-images-notice'))
		.toHaveTextContent('At most 5 images per message.');
	expect(images.items).toHaveLength(5);
	expect(api.uploadImage).toHaveBeenCalledTimes(5);
});

test('an_image_only_message_can_be_sent_with_send_or_enter', async () => {
	const send = vi.fn();
	const images = new ComposerImages();
	const screen = await render(Composer, { onsend: send, images });
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeDisabled();
	images.addUploaded([stored]);
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeEnabled();
	await screen.getByRole('button', { name: 'Send', exact: true }).click();
	await screen.getByRole('textbox').click();
	await userEvent.keyboard('{Enter}');
	expect(send).toHaveBeenCalledTimes(2);
});

test('send_waits_for_an_uploading_image', async () => {
	let finish!: (image: api.UserImage) => void;
	vi.mocked(api.uploadImage).mockReturnValueOnce(new Promise((resolve) => (finish = resolve)));
	const send = vi.fn();
	const images = new ComposerImages();
	const screen = await render(Composer, { onsend: send, images });
	await screen.getByRole('textbox').fill('Look at this');
	pickFiles(png());
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeDisabled();
	await userEvent.keyboard('{Enter}');
	expect(send).not.toHaveBeenCalled();
	finish(stored);
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeEnabled();
});

test('a_failed_upload_shows_its_error_and_blocks_sending_until_removed', async () => {
	vi.mocked(api.uploadImage).mockRejectedValueOnce(new Error('Image is corrupt.'));
	const images = new ComposerImages();
	const screen = await render(Composer, { onsend: vi.fn(), images });
	await screen.getByRole('textbox').fill('Look');
	pickFiles(png('bad.png'));
	await expect
		.element(screen.getByTestId('composer-image-error'))
		.toHaveTextContent('bad.png: Image is corrupt.');
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeDisabled();
	await screen.getByRole('button', { name: 'Remove image bad.png' }).click();
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeEnabled();
});

test('a_text_only_model_blocks_attaching_and_sending_attached_images', async () => {
	const images = new ComposerImages();
	const screen = await render(Composer, { onsend: vi.fn(), images, acceptsImages: false });
	pickFiles(png());
	await expect
		.element(screen.getByTestId('composer-images-notice'))
		.toHaveTextContent('Current model does not accept images');
	expect(images.items).toEqual([]);
	expect(api.uploadImage).not.toHaveBeenCalled();
	images.addUploaded([stored]);
	await screen.getByRole('textbox').fill('Hello');
	await expect
		.element(screen.getByTestId('composer-images-notice'))
		.toMatchTextContent(/Remove the attached images/);
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeDisabled();
});

test('attached_images_turn_next_problem_and_stop_into_send', async () => {
	const images = new ComposerImages();
	images.addUploaded([stored]);
	const screen = await render(Composer, { nextReady: true, onsend: vi.fn(), images });
	await expect.element(screen.getByTestId('next-problem')).not.toBeInTheDocument();
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeEnabled();
	await screen.rerender({ nextReady: false, busy: true, onsend: vi.fn(), images });
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeVisible();
	await expect
		.element(screen.getByRole('button', { name: 'Stop', exact: true }))
		.not.toBeInTheDocument();
});

test('switching_back_to_a_vision_model_clears_a_stale_text_only_notice', async () => {
	const images = new ComposerImages();
	const screen = await render(Composer, { onsend: vi.fn(), images, acceptsImages: false });
	pickFiles(png());
	await expect
		.element(screen.getByTestId('composer-images-notice'))
		.toHaveTextContent('Current model does not accept images');
	await screen.rerender({ onsend: vi.fn(), images, acceptsImages: true });
	await expect.element(screen.getByTestId('composer-images-notice')).not.toBeInTheDocument();
	await screen.rerender({ onsend: vi.fn(), images, acceptsImages: false });
	await expect.element(screen.getByTestId('composer-images-notice')).not.toBeInTheDocument();
});

test('a_disabled_composer_ignores_pasted_dropped_and_picked_images_and_keeps_its_own', async () => {
	const images = new ComposerImages();
	images.addUploaded([stored]);
	const screen = await render(Composer, {
		onsend: vi.fn(),
		onattachfile: vi.fn(),
		images,
		disabled: true
	});
	const pasted = new ClipboardEvent('paste', {
		clipboardData: transferOf(png('pasted.png')),
		bubbles: true,
		cancelable: true
	});
	(await editor(screen)).dispatchEvent(pasted);
	const dropped = new DragEvent('drop', {
		dataTransfer: transferOf(png('dropped.png')),
		bubbles: true,
		cancelable: true
	});
	(await editor(screen)).dispatchEvent(dropped);
	pickFiles(png('picked.png'));
	expect(pasted.defaultPrevented).toBe(true);
	expect(dropped.defaultPrevented).toBe(true);
	expect(imageInput().disabled).toBe(true);
	await expect.element(screen.getByTestId('composer-attach')).toBeDisabled();
	await expect
		.element(screen.getByRole('button', { name: 'Remove image Attached image' }))
		.toBeDisabled();
	expect(api.uploadImage).not.toHaveBeenCalled();
	expect(images.uploaded).toEqual([stored]);
});
