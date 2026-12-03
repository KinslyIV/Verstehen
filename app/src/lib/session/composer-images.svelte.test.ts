import { beforeEach, expect, test, vi } from 'vitest';
import * as api from '#lib/api/client.js';
import {
	ComposerImages,
	MAX_IMAGE_BYTES,
	MAX_USER_IMAGES,
	TEXT_ONLY_NOTICE,
	dropFiles,
	pasteImages
} from './composer-images.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	uploadImage: vi.fn()
}));

const stored = (digit: number): api.UserImage => ({
	sha256: String(digit).repeat(64),
	extension: 'png',
	width: 10,
	height: 10
});
const file = (name = 'a.png', type = 'image/png') => new File([new Uint8Array(4)], name, { type });

function deferredUpload() {
	let resolve!: (image: api.UserImage) => void;
	let reject!: (error: Error) => void;
	vi.mocked(api.uploadImage).mockImplementationOnce(
		() =>
			new Promise((ok, fail) => {
				resolve = ok;
				reject = fail;
			})
	);
	return { resolve: (image: api.UserImage) => resolve(image), reject: (e: Error) => reject(e) };
}

beforeEach(() => {
	vi.mocked(api.uploadImage).mockReset();
});

test('an_attached_image_uploads_at_once_and_exposes_the_stored_image_when_done', async () => {
	const upload = deferredUpload();
	const images = new ComposerImages();
	images.add([file()]);
	expect(images.uploading).toBe(true);
	expect(images.uploaded).toEqual([]);
	expect(images.items[0]!.previewUrl).toMatch(/^blob:/);
	upload.resolve(stored(1));
	await vi.waitFor(() => expect(images.uploading).toBe(false));
	expect(images.uploaded).toEqual([stored(1)]);
});

test('every_supported_format_is_accepted_even_when_the_browser_omits_the_type', () => {
	vi.mocked(api.uploadImage).mockResolvedValue(stored(1));
	const images = new ComposerImages();
	images.add([
		file('a.png', 'image/png'),
		file('b.jpg', 'image/jpeg'),
		file('c.gif', 'image/gif'),
		file('d.webp', 'image/webp'),
		file('e.bmp', 'image/bmp')
	]);
	expect(images.notice).toBeNull();
	expect(images.items).toHaveLength(5);
	images.clear();
	images.add([file('f.WEBP', '')]);
	expect(images.items).toHaveLength(1);
});

test('unsupported_and_oversized_files_are_refused_with_a_notice_and_never_uploaded', () => {
	const images = new ComposerImages();
	images.add([file('logo.svg', 'image/svg+xml')]);
	expect(images.notice).toBe('logo.svg is not a PNG, JPEG, GIF, WebP or BMP image.');
	const big = file('big.png');
	Object.defineProperty(big, 'size', { value: MAX_IMAGE_BYTES + 1 });
	images.add([big]);
	expect(images.notice).toBe('big.png is larger than 25 MB.');
	expect(images.items).toEqual([]);
	expect(api.uploadImage).not.toHaveBeenCalled();
});

test('no_more_than_five_images_are_ever_uploaded_for_one_message', () => {
	vi.mocked(api.uploadImage).mockResolvedValue(stored(1));
	const images = new ComposerImages();
	images.add(Array.from({ length: MAX_USER_IMAGES + 2 }, (_, index) => file(`${index}.png`)));
	expect(images.items).toHaveLength(MAX_USER_IMAGES);
	expect(api.uploadImage).toHaveBeenCalledTimes(MAX_USER_IMAGES);
	expect(images.notice).toBe('At most 5 images per message.');
});

test('a_text_only_model_refuses_attachments_with_a_notice', () => {
	const images = new ComposerImages();
	images.add([file()], false);
	expect(images.notice).toBe(TEXT_ONLY_NOTICE);
	expect(images.items).toEqual([]);
	expect(api.uploadImage).not.toHaveBeenCalled();
});

test('removing_an_image_aborts_its_upload_and_revokes_the_preview', () => {
	const revoke = vi.spyOn(URL, 'revokeObjectURL');
	let signal: AbortSignal | undefined;
	vi.mocked(api.uploadImage).mockImplementationOnce((_blob, abort) => {
		signal = abort;
		return new Promise(() => {});
	});
	const images = new ComposerImages();
	images.add([file()]);
	const { id, previewUrl } = images.items[0]!;
	images.remove(id);
	expect(signal?.aborted).toBe(true);
	expect(revoke).toHaveBeenCalledWith(previewUrl);
	expect(images.items).toEqual([]);
});

test('a_failed_upload_keeps_its_error_and_blocks_until_removed', async () => {
	const upload = deferredUpload();
	const images = new ComposerImages();
	images.add([file()]);
	upload.reject(new Error('Image is corrupt.'));
	await vi.waitFor(() => expect(images.failed).toBe(true));
	expect(images.items[0]!.error).toBe('Image is corrupt.');
	images.remove(images.items[0]!.id);
	expect(images.failed).toBe(false);
});

test('taken_images_come_back_on_failure_and_lose_their_preview_once_accepted', async () => {
	const revoke = vi.spyOn(URL, 'revokeObjectURL');
	vi.mocked(api.uploadImage).mockResolvedValue(stored(2));
	const images = new ComposerImages();
	images.add([file()]);
	await vi.waitFor(() => expect(images.uploaded).toHaveLength(1));
	const taken = images.take();
	expect(images.items).toEqual([]);
	images.restore(taken);
	expect(images.uploaded).toEqual([stored(2)]);
	revoke.mockClear();
	images.release(images.take());
	expect(revoke).toHaveBeenCalledOnce();
});

test('images_being_sent_keep_their_slots_so_a_failed_send_never_restores_past_the_limit', async () => {
	vi.mocked(api.uploadImage).mockImplementation(async () => stored(3));
	const images = new ComposerImages();
	images.add([file(), file(), file()]);
	await vi.waitFor(() => expect(images.uploaded).toHaveLength(3));
	const taken = images.take();
	images.add([file(), file(), file(), file()]);
	expect(images.items).toHaveLength(2);
	expect(images.notice).toBe(`At most ${MAX_USER_IMAGES} images per message.`);
	images.restore(taken);
	expect(images.items).toHaveLength(MAX_USER_IMAGES);
	await vi.waitFor(() => expect(images.uploaded).toHaveLength(MAX_USER_IMAGES));
	images.release(images.take());
	images.add([file()]);
	expect(images.items).toHaveLength(1);
	expect(images.notice).toBeNull();
});

test('pasting_an_image_attaches_it_while_a_text_paste_is_left_to_the_browser', () => {
	const attach = vi.fn();
	const withImage = new DataTransfer();
	withImage.items.add(file());
	const imagePaste = new ClipboardEvent('paste', { clipboardData: withImage, cancelable: true });
	pasteImages(imagePaste, attach);
	expect(imagePaste.defaultPrevented).toBe(true);
	expect(attach).toHaveBeenCalledWith([expect.any(File)]);

	attach.mockClear();
	const withText = new DataTransfer();
	withText.setData('text/plain', 'hello');
	const textPaste = new ClipboardEvent('paste', { clipboardData: withText, cancelable: true });
	pasteImages(textPaste, attach);
	expect(textPaste.defaultPrevented).toBe(false);
	expect(attach).not.toHaveBeenCalled();
});

test('dropping_files_attaches_them_and_other_drags_are_ignored', () => {
	const attach = vi.fn();
	const transfer = new DataTransfer();
	transfer.items.add(file());
	const drop = new DragEvent('drop', { dataTransfer: transfer, cancelable: true });
	dropFiles(drop, attach);
	expect(drop.defaultPrevented).toBe(true);
	expect(attach).toHaveBeenCalledWith([expect.any(File)]);

	attach.mockClear();
	const text = new DataTransfer();
	text.setData('text/plain', 'x');
	const textDrop = new DragEvent('drop', { dataTransfer: text, cancelable: true });
	dropFiles(textDrop, attach);
	expect(textDrop.defaultPrevented).toBe(false);
	expect(attach).not.toHaveBeenCalled();
});
