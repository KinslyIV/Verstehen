import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import type { Locator } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import PracticeDock from '#lib/practice/practice-dock.svelte';
import ThinkingCard from '#lib/practice/thinking-card.svelte';
import { ComposerImages } from '#lib/session/composer-images.svelte.js';
import AnsweredCard from './answered-card.svelte';
import QuestionDock from './question-dock.svelte';
import { buildAnswer } from './question-core.js';
import { parseQuestionInput } from './question-input.js';
import { probeArguments } from './question-fixtures.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	uploadImage: vi.fn(),
	getImage: vi.fn()
}));

const stored: api.UserImage = { sha256: 'a'.repeat(64), extension: 'png', width: 8, height: 6 };
const png = (name = 'a.png') => new File([new Uint8Array(4)], name, { type: 'image/png' });
const transferOf = (...files: File[]) => {
	const transfer = new DataTransfer();
	files.forEach((file) => transfer.items.add(file));
	return transfer;
};
const paste = async (box: Locator, ...files: File[]) => {
	await expect.element(box).toBeInTheDocument();
	const target = box.element();
	const event = new ClipboardEvent('paste', {
		clipboardData: transferOf(...files),
		bubbles: true,
		cancelable: true
	});
	target.dispatchEvent(event);
	return event;
};
const recall = () =>
	parseQuestionInput('recall', { question: 'Sketch the graph.', correctAnswer: 'A parabola' })!;
const questionProps = (extra = {}) => ({
	question: recall(),
	expanded: true,
	busy: false,
	modelMenuOpen: false,
	onexpand: () => {},
	onstop: () => {},
	onsubmit: () => {},
	...extra
});
const practiceProps = (extra = {}) => ({
	statement: 'Differentiate $x^2$.',
	expanded: true,
	busy: false,
	modelMenuOpen: false,
	onexpand: () => {},
	onsubmit: () => {},
	onstop: () => {},
	...extra
});

beforeEach(() => {
	vi.mocked(api.uploadImage).mockReset().mockResolvedValue(stored);
	vi.mocked(api.getImage)
		.mockReset()
		.mockResolvedValue(new Blob([new Uint8Array(4)], { type: 'image/png' }));
});
afterEach(() => document.body.replaceChildren());

test('a_pasted_image_alone_submits_a_free_text_answer', async () => {
	const images = new ComposerImages();
	const submit = vi.fn();
	const screen = await render(QuestionDock, questionProps({ images, onsubmit: submit }));
	const button = screen.getByRole('button', { name: 'Submit answer' });
	await expect.element(button).toBeDisabled();
	const event = await paste(screen.getByRole('textbox', { name: 'Your answer' }), png());
	expect(event.defaultPrevented).toBe(true);
	await expect.poll(() => images.uploaded).toEqual([stored]);
	await expect.element(screen.getByTestId('composer-image')).toBeVisible();
	await button.click();
	expect(submit).toHaveBeenCalledOnce();
});

test('choice_thinking_takes_images_but_they_alone_never_submit', async () => {
	const images = new ComposerImages();
	const screen = await render(
		QuestionDock,
		questionProps({ question: parseQuestionInput('probe', probeArguments)!, images })
	);
	await paste(screen.getByRole('textbox', { name: 'Your thinking' }), png());
	await expect.poll(() => images.uploaded).toEqual([stored]);
	await expect.element(screen.getByRole('button', { name: 'Submit answer' })).toBeDisabled();
});

test('the_attach_button_opens_the_picker_and_picked_images_upload', async () => {
	const images = new ComposerImages();
	const screen = await render(QuestionDock, questionProps({ images }));
	const input = document.querySelector<HTMLInputElement>('[data-testid="dock-image-input"]')!;
	const open = vi.spyOn(input, 'click').mockImplementation(() => {});
	await screen.getByRole('button', { name: 'Attach image' }).click();
	expect(open).toHaveBeenCalledOnce();
	input.files = transferOf(png('picked.png')).files;
	input.dispatchEvent(new Event('change', { bubbles: true }));
	await expect.poll(() => images.uploaded).toEqual([stored]);
});

test('an_upload_in_progress_blocks_submitting', async () => {
	vi.mocked(api.uploadImage).mockReturnValue(new Promise(() => {}));
	const uploading = new ComposerImages();
	const screen = await render(QuestionDock, questionProps({ images: uploading }));
	await screen.getByRole('textbox', { name: 'Your answer' }).fill('A parabola');
	await paste(screen.getByRole('textbox', { name: 'Your answer' }), png());
	await expect.element(screen.getByRole('button', { name: 'Submit answer' })).toBeDisabled();
});

test('a_text_only_model_refuses_attached_and_new_images', async () => {
	const attached = new ComposerImages();
	attached.addUploaded([stored]);
	const textOnly = await render(
		QuestionDock,
		questionProps({ images: attached, acceptsImages: false })
	);
	const notice = textOnly.getByTestId('composer-images-notice');
	await expect.element(notice).toBeVisible();
	expect(notice.element().textContent).toContain('Remove the attached images to send');
	await expect.element(textOnly.getByRole('button', { name: 'Submit answer' })).toBeDisabled();
	await textOnly.getByRole('button', { name: 'Attach image' }).click();
	await expect.element(textOnly.getByTestId('composer-images-notice')).toBeVisible();
});

test('a_pasted_image_alone_submits_practice_thinking', async () => {
	const images = new ComposerImages();
	const submit = vi.fn();
	const screen = await render(PracticeDock, practiceProps({ images, onsubmit: submit }));
	const button = screen.getByRole('button', { name: 'Submit thinking' });
	await expect.element(button).toBeDisabled();
	await paste(screen.getByRole('textbox', { name: 'Your thinking' }), png());
	await expect.poll(() => images.uploaded).toEqual([stored]);
	await button.click();
	expect(submit).toHaveBeenCalledOnce();
});

test('practice_thinking_images_are_refused_for_a_text_only_model', async () => {
	const images = new ComposerImages();
	images.addUploaded([stored]);
	const screen = await render(PracticeDock, practiceProps({ images, acceptsImages: false }));
	await screen.getByRole('textbox', { name: 'Your thinking' }).fill('Maybe 2x');
	await expect.element(screen.getByRole('button', { name: 'Submit thinking' })).toBeDisabled();
});

test('the_answered_card_shows_free_text_answer_images', async () => {
	const answer = { ...buildAnswer(recall(), { text: '' }), images: [stored] };
	const screen = await render(AnsweredCard, { answer, source: recall() });
	await expect.element(screen.getByTestId('message-image')).toBeVisible();
});

test('the_thinking_card_shows_image_only_thinking', async () => {
	const screen = await render(ThinkingCard, { text: '', images: [stored, stored] });
	await expect.element(screen.getByTestId('message-image').nth(1)).toBeVisible();
	expect(screen.getByTestId('thinking-card').element().querySelector('p')).toBeNull();
});
