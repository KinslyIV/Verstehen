import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { pasteImage, selectOption, startLesson } from '../questions';
import { confirmRevert, openRevert, revertible } from '../revert';
import { sendLessonMessage } from '../teaching';

test.use({ script: 'verify/scripts/session-revert-answers.json' });

const shot = (page: Page, name: string) =>
	page.screenshot({ path: test.info().outputPath(`${name}.png`), animations: 'disabled' });

test('answers', async ({ page }) => {
	await startLesson(page, 'Teach me slopes');
	const dock = page.getByTestId('question-dock');
	const cards = page.getByTestId('answered-card');

	// Answer both siblings, the first one wrong, with reasoning, confidence, and an image.
	await expect(dock).toContainText('flat line');
	await selectOption(page, 'One');
	await page.keyboard.press('ArrowLeft');
	await expect(dock.getByTestId('confidence-value')).toHaveText('70%');
	const thinking = dock.getByRole('textbox', { name: 'Your thinking' });
	await thinking.fill('It is one line.');
	await pasteImage(thinking);
	await expect(dock.getByTestId('composer-image')).toHaveAttribute('data-status', 'ready');
	await dock.getByRole('button', { name: 'Submit answer' }).click();
	await expect(dock).toContainText('y = x');
	await selectOption(page, 'One');
	await dock.getByRole('button', { name: 'Submit answer' }).click();
	await expect(page.getByText('The first one needs another look.')).toBeVisible();
	await expect(cards).toHaveCount(2);

	// Cancel changes nothing; focus returns to the Revert button.
	const second = revertible(cards.nth(1));
	let dialog = await openRevert(page, second);
	await expect(dialog.getByTestId('revert-losses')).toContainText('1 answered question');
	await dialog.getByRole('button', { name: 'Cancel' }).click();
	await expect(dialog).toHaveCount(0);
	await expect(second.getByTestId('revert-button')).toBeFocused();
	await expect(cards).toHaveCount(2);

	// Reverting the first answer reopens both as drafts, without the grading.
	dialog = await openRevert(page, revertible(cards.first()));
	await expect(dialog.getByTestId('revert-losses')).toContainText('2 answered questions');
	await shot(page, 'confirm-answers');
	await confirmRevert(dialog);
	await expect(cards).toHaveCount(0);
	await expect(page.getByText('The first one needs another look.')).toHaveCount(0);
	await expect(dock).toContainText('flat line');
	await expect(thinking).toHaveValue('It is one line.');
	await expect(thinking).toBeFocused();
	await expect(dock.getByRole('radio', { name: /One$/ })).toHaveAttribute('aria-checked', 'true');
	await expect(dock.getByTestId('confidence-value')).toHaveText('70%');
	await expect(dock.getByTestId('composer-image')).toHaveCount(1);
	await shot(page, 'answer-restored');

	// Reverting the opening message would delete this unsent answer; Cancel keeps all of it.
	const opening = page.locator('[data-slot="message"]', { hasText: 'Teach me slopes' });
	dialog = await openRevert(page, opening);
	await expect(dialog.getByTestId('revert-losses')).toContainText(
		'Your unsent answer to the open question (answer, 1 image)'
	);
	await shot(page, 'confirm-open-question');
	await dialog.getByRole('button', { name: 'Cancel' }).click();
	await expect(thinking).toHaveValue('It is one line.');
	await expect(dock.getByTestId('confidence-value')).toHaveText('70%');
	await expect(dock.getByTestId('composer-image')).toHaveCount(1);
	await selectOption(page, 'Zero');
	await dock.getByRole('button', { name: 'Submit answer' }).click();
	await expect(dock).toContainText('y = x');
	await expect(dock.getByRole('radio', { name: /One$/ })).toHaveAttribute('aria-checked', 'true');
	await dock.getByRole('button', { name: 'Submit answer' }).click();
	await expect(page.getByText('Both are right now.')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeVisible();
});

test.describe('messages', () => {
	test.use({ script: 'verify/scripts/session-revert-messages.json' });

	test('queued, running and first', async ({ page, request }) => {
		await startLesson(page, 'Teach me slopes');
		const session = async () =>
			(await request.get(`/api/sessions/${page.url().split('/').pop()}`)).json();
		const composer = page.getByRole('textbox', { name: 'What do you want to learn?' });
		const opening = page.locator('[data-slot="message"]', { hasText: 'Teach me slopes' });
		await selectOption(page, 'Zero');
		await page.getByTestId('question-dock').getByRole('button', { name: 'Submit answer' }).click();
		await expect(page.getByText('That is right.')).toBeVisible();
		await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeVisible();

		// A queued message is withdrawn while the reply keeps running.
		await sendLessonMessage(page, 'Tell me more');
		await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
		await sendLessonMessage(page, 'And quickly');
		const queued = page.getByTestId('queued-steers').getByText('And quickly');
		await expect(queued).toBeVisible();
		await composer.fill('Typed after queueing');
		let dialog = await openRevert(page, revertible(queued));
		await expect(dialog.getByTestId('revert-losses')).toContainText('1 queued message');
		await expect(dialog.getByTestId('revert-losses')).toContainText('Your unsent message (text)');
		await shot(page, 'confirm-queued');
		await confirmRevert(dialog);
		await expect(page.getByTestId('queued-steers')).toHaveCount(0);
		await expect(composer).toHaveValue('And quickly');
		expect((await session()).turn_in_flight).toBe(true);

		// Reverting the message stops its reply and replaces the unsent message; Cancel keeps it.
		await composer.fill('A half-typed thought');
		await pasteImage(composer);
		const attached = page.getByTestId('composer-image');
		await expect(attached).toHaveAttribute('data-status', 'ready');
		const message = page.locator('[data-slot="message"]', { hasText: 'Tell me more' });
		dialog = await openRevert(page, message);
		await expect(dialog.getByTestId('revert-losses')).toContainText('The reply being written');
		await expect(dialog.getByTestId('revert-losses')).toContainText(
			'Your unsent message (text, 1 image)'
		);
		await shot(page, 'confirm-streaming');
		await dialog.getByRole('button', { name: 'Cancel' }).click();
		await expect(composer).toHaveValue('A half-typed thought');
		await expect(attached).toHaveCount(1);
		await confirmRevert(await openRevert(page, message));
		await expect(composer).toHaveValue('Tell me more');
		await expect(attached).toHaveCount(0);
		await expect(composer).toBeFocused();
		await expect(message).toHaveCount(0);
		await expect(page.getByTestId('working-indicator')).toHaveCount(0);
		await shot(page, 'message-restored');
		await page.reload();
		await expect(page.getByText('That is right.')).toBeVisible();
		await expect(message).toHaveCount(0);
		expect((await session()).turn_in_flight).toBe(false);
		await sendLessonMessage(page, 'Tell me a little more');
		await expect(page.getByText('A fresh reply to the edited message.')).toBeVisible();
		await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeVisible();

		// Reverting the first message leaves the same session, empty.
		const url = page.url();
		await confirmRevert(await openRevert(page, opening));
		await expect(composer).toHaveValue('Teach me slopes');
		expect(page.url()).toBe(url);
		expect((await session()).entries).toEqual([]);
		await page.reload();
		await expect(composer).toBeVisible();
		expect((await session()).entries).toEqual([]);
	});
});

test.describe('touch', () => {
	test.use({ hasTouch: true, isMobile: true, viewport: { width: 360, height: 780 } });

	test('tapping a message shows its Revert', async ({ page }) => {
		await startLesson(page, 'Teach me slopes');
		const message = page.locator('[data-slot="message"]', { hasText: 'Teach me slopes' });
		const revert = message.getByTestId('revert-button');
		await expect(revert).toHaveCSS('opacity', '0');
		await message.getByText('Teach me slopes').tap();
		await expect(revert).toHaveCSS('opacity', '1');
		await revert.tap();
		await expect(page.getByTestId('revert-losses')).toContainText('2 messages');
		await page.screenshot({ path: test.info().outputPath('phone.png'), animations: 'disabled' });
	});
});
