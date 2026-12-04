import { writeFileSync } from 'node:fs';
import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { sideThread } from '../side-chat';

test.use({
	script: 'verify/scripts/composer-images.json',
	fakeFolderPicker: 'temp',
	fakeFilePicker: 'temp',
	viewport: { width: 1400, height: 900 },
	expectedStatuses: [404]
});

async function drawImage(page: Page, type: 'image/png' | 'image/jpeg', color: string) {
	const base64 = await page.evaluate(
		async ([mime, fill]) => {
			const canvas = document.createElement('canvas');
			canvas.width = 160;
			canvas.height = 100;
			const context = canvas.getContext('2d')!;
			context.fillStyle = fill!;
			context.fillRect(0, 0, 160, 100);
			context.strokeStyle = 'white';
			context.lineWidth = 6;
			context.beginPath();
			context.moveTo(10, 90);
			context.lineTo(150, 10);
			context.stroke();
			const blob = await new Promise<Blob>((done) => canvas.toBlob((made) => done(made!), mime));
			const bytes = new Uint8Array(await blob.arrayBuffer());
			return btoa(String.fromCharCode(...bytes));
		},
		[type, color]
	);
	return {
		name: type === 'image/png' ? 'slope.png' : 'curves.jpg',
		mimeType: type,
		buffer: Buffer.from(base64, 'base64')
	};
}

async function chooseImage(
	page: Page,
	trigger: Locator,
	file: Awaited<ReturnType<typeof drawImage>>
) {
	const [chooser] = await Promise.all([page.waitForEvent('filechooser'), trigger.click()]);
	await chooser.setFiles(file);
}

async function showAttachMenu(page: Page, screenshotPath: string) {
	await page.getByTestId('composer-attach').click();
	await expect(page.getByTestId('composer-attach-image')).toContainText('Attach image…');
	await expect(page.getByTestId('composer-attach-file')).toContainText('Attach file…');
	await expect(page.getByTestId('composer-attach-folder')).toContainText('Attach folder…');
	await page.screenshot({ path: screenshotPath, animations: 'disabled' });
}

async function attachFromMenu(page: Page, file: Awaited<ReturnType<typeof drawImage>>) {
	await page.getByTestId('composer-attach').click();
	await chooseImage(page, page.getByTestId('composer-attach-image'), file);
}

/** Pastes plain text into a field the way a file manager's copied path arrives. */
async function pasteText(field: Locator, text: string) {
	await field.evaluate((element, pasted) => {
		const transfer = new DataTransfer();
		transfer.setData('text/plain', pasted);
		element.dispatchEvent(
			new ClipboardEvent('paste', { clipboardData: transfer, bubbles: true, cancelable: true })
		);
	}, text);
}

async function expectLoadedThumbnail(thumbnail: Locator) {
	await expect(thumbnail).toBeVisible();
	await expect
		.poll(() => thumbnail.locator('img').evaluate((image: HTMLImageElement) => image.naturalWidth))
		.toBeGreaterThan(0);
}

test('composer-images', async ({ page }, testInfo) => {
	test.setTimeout(90_000);
	const png = await (async () => {
		await page.goto('/session/new');
		return drawImage(page, 'image/png', '#2563eb');
	})();
	const jpeg = await drawImage(page, 'image/jpeg', '#16a34a');
	const learnerInput = page.getByRole('textbox', { name: 'What do you want to learn?' });
	const sendButton = page.getByRole('button', { name: 'Send', exact: true });

	await showAttachMenu(page, testInfo.outputPath('unified-attach-menu.png'));
	await chooseImage(page, page.getByTestId('composer-attach-image'), png);
	const pending = page.getByTestId('composer-image');
	await expect(pending).toHaveCount(1);
	await expect(pending).toHaveAttribute('data-status', 'ready');
	await expect(sendButton).toBeEnabled();
	await page.screenshot({
		path: testInfo.outputPath('pending-image-strip.png'),
		animations: 'disabled'
	});

	await sendButton.click();
	await expect(page).toHaveURL(/\/session\/[^/]+$/);
	await expect(page.getByText('I can see your picture', { exact: false })).toBeVisible();
	const id = page.url().split('/').at(-1)!;
	const sent = page.getByTestId('message-image');
	await expect(sent).toHaveCount(1);
	await expectLoadedThumbnail(sent);
	await expect(page.getByRole('button', { name: 'Copy your message' })).toHaveCount(0);
	await expect(page.locator('[data-slot="message"] .bg-muted').first()).toHaveCount(0);
	const record = await (await page.request.get(`/api/sessions/${id}`)).json();
	expect(record.title).toBe('Untitled session');
	await sent.click();
	const zoom = page.getByTestId('zoom-dialog');
	await expect(zoom).toBeVisible();
	await expect(zoom.getByRole('img', { name: 'Zoomed view' })).toBeVisible();
	await page.screenshot({ path: testInfo.outputPath('zoom-dialog.png'), animations: 'disabled' });
	await page.getByTestId('zoom-close').click();
	await expect(zoom).toBeHidden();
	await expect(sendButton).toBeVisible();

	await expect(learnerInput).toBeVisible();
	expect((await learnerInput.boundingBox())!.height).toBeLessThan(80);
	await showAttachMenu(page, testInfo.outputPath('session-attach-menu.png'));
	await chooseImage(page, page.getByTestId('composer-attach-image'), jpeg);
	await expect(page.getByTestId('composer-image')).toHaveAttribute('data-status', 'ready');
	await learnerInput.fill('Here is a second graph with two curves');
	await sendButton.click();
	await expect(page.getByText('Thanks for the second picture', { exact: false })).toBeVisible();
	await expect(
		page.getByText('Here is a second graph with two curves', { exact: true })
	).toBeVisible();
	await expect(page.getByTestId('message-image')).toHaveCount(2);
	await expectLoadedThumbnail(page.getByTestId('message-image').nth(1));
	await expect(page.getByRole('button', { name: 'Copy your message' })).toHaveCount(1);
	await expect(page.getByTestId('composer-image')).toHaveCount(0);
	await page.screenshot({
		path: testInfo.outputPath('session-with-images.png'),
		animations: 'disabled'
	});

	await attachFromMenu(page, png);
	await expect(page.getByTestId('composer-image')).toHaveAttribute('data-status', 'ready');
	await learnerInput.fill('Does this still work?');
	await page.keyboard.press('Control+k');
	await page.getByRole('button', { name: 'Scripted title', exact: true }).click();
	await page.keyboard.press('Escape');
	await expect(page.getByTestId('composer-images-notice')).toContainText(
		'Current model does not accept images'
	);
	await expect(sendButton).toBeDisabled();
	await page.screenshot({
		path: testInfo.outputPath('text-only-guard.png'),
		animations: 'disabled'
	});
	await page.getByRole('button', { name: /Remove image/ }).click();
	await expect(page.getByTestId('composer-image')).toHaveCount(0);
	await expect(sendButton).toBeEnabled();
	await page.getByTestId('composer-attach').click();
	await page.getByTestId('composer-attach-image').click();
	await expect(page.getByTestId('composer-images-notice')).toContainText(
		'Current model does not accept images'
	);
	await page.keyboard.press('Control+k');
	await page.getByRole('button', { name: 'Scripted teacher', exact: true }).click();
	await page.keyboard.press('Escape');
	await expect(page.getByTestId('composer-images-notice')).not.toBeAttached();
	await learnerInput.fill('');

	await page.getByTestId('side-conversation-button').last().click();
	await expect(sideThread(page)).toBeVisible();
	await chooseImage(page, page.getByTestId('side-chat-attach-image'), png);
	await expect(sideThread(page).getByTestId('composer-image')).toHaveAttribute(
		'data-status',
		'ready'
	);
	const sideInput = sideThread(page).getByTestId('side-thread-input');
	await sideInput.fill('What does this picture show?');
	await sideInput.press('Enter');
	await expect(
		sideThread(page).getByText('In the picture, the line rises', { exact: false })
	).toBeVisible();
	const sideImage = sideThread(page).getByTestId('message-image');
	await expect(sideImage).toHaveCount(1);
	await expectLoadedThumbnail(sideImage);
	await page.screenshot({
		path: testInfo.outputPath('side-chat-images.png'),
		animations: 'disabled'
	});
	await sideImage.click();
	await expect(page.getByTestId('zoom-dialog').last()).toBeVisible();
	await page.screenshot({
		path: testInfo.outputPath('side-chat-zoom.png'),
		animations: 'disabled'
	});
	await page.getByTestId('zoom-close').last().click();

	const pastedPath = testInfo.outputPath('Pasted shot.png');
	writeFileSync(pastedPath, png.buffer);
	await pasteText(sideInput, pastedPath);
	const sidePasted = sideThread(page).getByTestId('composer-image');
	await expect(sidePasted).toHaveAttribute('data-status', 'ready');
	await expectLoadedThumbnail(sidePasted);
	await expect(sideInput).toHaveValue('');
	await pasteText(sideInput, testInfo.outputPath('missing.png'));
	await expect(sideThread(page).getByTestId('composer-images-notice')).toContainText(
		'missing.png: That image does not exist.'
	);
	await page.screenshot({
		path: testInfo.outputPath('side-chat-pasted-path.png'),
		animations: 'disabled'
	});

	await pasteText(learnerInput, `file://${encodeURI(pastedPath)}`);
	const mainPasted = learnerInput
		.locator('xpath=ancestor::*[@data-slot="input-group"][1]')
		.getByTestId('composer-image');
	await expect(mainPasted).toHaveAttribute('data-status', 'ready');
	await expectLoadedThumbnail(mainPasted);
	await expect(learnerInput).toHaveValue('');
	await page.screenshot({
		path: testInfo.outputPath('composer-pasted-path.png'),
		animations: 'disabled'
	});
});
