import { resolve } from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { createSession } from '../compaction';
import { openPad } from '../drawing-pad';
import { fileTreeRow, openFilesTab, writePdf } from '../files';
import { askSideQuestion, sideThread } from '../side-chat';

test.use({
	script: 'verify/scripts/pdf-area-selection.json',
	pluginsEnabled: true,
	fakeFolderPicker: 'temp',
	viewport: { width: 1600, height: 900 }
});

const ONE_PIXEL =
	'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';

/** Drags a rectangle around the line of text on page 1. */
async function drawArea(page: Page) {
	const toggle = page.getByTestId('pdf-area-toggle');
	if ((await toggle.getAttribute('aria-pressed')) !== 'true') await toggle.click();
	const box = (await page.getByTestId('pdf-area-surface').first().boundingBox())!;
	await page.mouse.move(box.x + box.width * 0.06, box.y + box.height * 0.17);
	await page.mouse.down();
	await page.mouse.move(box.x + box.width * 0.72, box.y + box.height * 0.34, { steps: 8 });
	await page.mouse.up();
	await expect(page.getByTestId('pdf-area-actions')).toBeVisible();
}

/** Counts dark pixels mid-canvas: the tablet decodes a picture after it reports adding it. */
const inkOn = (tablet: Page) =>
	tablet
		.locator('canvas.static')
		.first()
		.evaluate((canvas: HTMLCanvasElement) => {
			const { width, height } = canvas;
			const context = canvas.getContext('2d')!;
			const { data } = context.getImageData(width / 4, height / 4, width / 2, height / 2);
			let ink = 0;
			for (let at = 0; at < data.length; at += 4)
				if (data[at] < 64 && data[at + 1] < 64 && data[at + 3] > 200) ink++;
			return ink;
		});

/** The clipboard's one image: its types and size. */
const copiedPicture = (page: Page) =>
	page.evaluate(async () => {
		const [item] = await navigator.clipboard.read();
		const bitmap = await createImageBitmap(await item.getType('image/png'));
		return { types: item.types, width: bitmap.width, height: bitmap.height };
	});

/** The bar never leaves the part of the reader that is on screen. */
async function expectBarInside(page: Page) {
	const bar = (await page.getByTestId('pdf-area-actions').boundingBox())!;
	const view = (await page.getByTestId('pdf-scroller').boundingBox())!;
	expect(bar.x).toBeGreaterThanOrEqual(view.x);
	expect(bar.x + bar.width).toBeLessThanOrEqual(view.x + view.width);
	expect(bar.y).toBeGreaterThanOrEqual(view.y);
	expect(bar.y + bar.height).toBeLessThanOrEqual(view.y + view.height);
}

async function openPdf(page: Page) {
	await page.getByRole('tab', { name: 'Files', exact: true }).click();
	await expect(page.getByTestId('pdf-viewer').locator('canvas').first()).toBeVisible();
}

test('pdf-area-selection', async ({
	page,
	context,
	request,
	appendEntries,
	projectFolder
}, testInfo) => {
	test.setTimeout(90_000);
	const shot = (name: string, target = page) =>
		target.screenshot({ path: testInfo.outputPath(name), animations: 'disabled' });
	await writePdf(resolve(projectFolder, 'lecture.pdf'), [
		'Derivatives measure change.',
		'Limits describe approach.'
	]);
	const enabled = await request.put('/api/plugins/drawing-pad/enabled', {
		data: { enabled: true }
	});
	expect(enabled.ok()).toBe(true);
	const session = await createSession(request, 'Derivatives');
	await appendEntries(session, [
		{ kind: 'user', entry_id: 'u-1', text: 'Teach me derivatives.' },
		{
			kind: 'assistant',
			entry_id: 'a-1',
			stop_reason: 'stop',
			parts: [{ type: 'text', text: 'Open your lecture notes and show me what puzzles you.' }]
		}
	]);

	await page.goto(`/session/${session}`);
	await openFilesTab(page);
	await page.getByRole('button', { name: 'Attach folder', exact: true }).click();
	await fileTreeRow(page, 'lecture.pdf').click();
	await expect(page.getByTestId('pdf-viewer').locator('canvas').first()).toBeVisible();

	// Ask: the crop and its page join the composer, and nothing is sent yet.
	await drawArea(page);
	await expectBarInside(page);
	await shot('area-selected.png');
	await page.getByTestId('pdf-area-ask').click();
	await expect(page.getByTestId('composer-image')).toHaveAttribute('data-status', 'ready');
	await expect(page.getByTestId('composer-references')).toContainText('lecture.pdf');
	await expect(page.getByTestId('composer-references')).toContainText('p. 1');
	await expect(page.getByTestId('pdf-area-toggle')).toHaveAttribute('aria-pressed', 'false');
	await expect(page.getByTestId('pdf-area')).toHaveCount(0);
	await shot('composer.png');
	await page
		.getByRole('textbox', { name: 'What do you want to learn?' })
		.fill('What does this mean?');
	await page.keyboard.press('Enter');
	await expect(page.getByText('That picture shows the sentence')).toBeVisible();
	await expect(page.getByTestId('message-image')).toBeVisible();
	await expect(page.getByTestId('message-reference')).toContainText('p. 1');

	// Side chat: the current step's thread gets the crop and its source line.
	await drawArea(page);
	await page.getByTestId('pdf-area-side-chat').click();
	const side = sideThread(page);
	await expect(side.getByTestId('composer-image')).toHaveAttribute('data-status', 'ready');
	await expect(side.getByTestId('side-pending-quote')).toHaveText('[lecture.pdf · p. 1]');
	await shot('side-chat.png');
	await askSideQuestion(page, 'What is in this picture?');
	await expect(side.getByTestId('side-helper-message')).toContainText('measures change');
	await expect(side.getByTestId('side-learner-message').getByTestId('message-image')).toBeVisible();

	// Drawing Pad: the tablet receives the picture, and the rectangle stays.
	await openPdf(page);
	const tablet = await openPad(page, context);
	await drawArea(page);
	const pad = page.getByTestId('pdf-area-actions').getByTestId('send-to-pad');
	await pad.getByRole('button', { name: 'Send to Drawing Pad' }).click();
	await expect(pad.getByRole('status')).toHaveText('Sent to pad');
	await expect(tablet.getByRole('status')).toHaveText('Added lecture.pdf · p. 1 to canvas.');
	await expect(page.getByTestId('pdf-area')).toBeVisible();
	await expectBarInside(page);
	await shot('sent-to-pad.png');
	await expect.poll(() => inkOn(tablet)).toBeGreaterThan(500);
	await shot('tablet.png', tablet);
	await tablet.close();

	// Copy: the crop goes to the clipboard as a PNG, and the rectangle stays.
	await context.grantPermissions(['clipboard-read', 'clipboard-write']);
	const copy = page.getByTestId('pdf-area-copy');
	await copy.click();
	await expect(copy).toHaveText('Copied');
	const copied = await copiedPicture(page);
	expect(copied.types).toEqual(['image/png']);
	expect(copied.width).toBeGreaterThan(300);
	expect(copied.height).toBeGreaterThan(50);
	await expect(page.getByTestId('pdf-area')).toBeVisible();
	await expectBarInside(page);
	await shot('copied.png');

	// A narrow panel keeps the whole bar on screen.
	const handle = page.getByRole('separator', { name: 'Resize right panel' });
	const box = (await handle.boundingBox())!;
	await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
	await page.mouse.down();
	await page.mouse.move(1290, box.y + box.height / 2, { steps: 8 });
	await page.mouse.up();
	await expect
		.poll(async () => (await page.getByTestId('files-panel').boundingBox())!.width)
		.toBeLessThan(400);
	await drawArea(page);
	await expectBarInside(page);
	await shot('narrow-panel.png');

	// A full composer refuses the picture: the reason shows and the rectangle stays.
	await page.getByTestId('composer-image-input').setInputFiles(
		Array.from({ length: 5 }, (_, index) => ({
			name: `photo-${index}.png`,
			mimeType: 'image/png',
			buffer: Buffer.from(ONE_PIXEL, 'base64')
		}))
	);
	await expect(page.getByTestId('composer-image')).toHaveCount(5);
	await page.getByTestId('pdf-area-ask').click();
	const bar = page.getByTestId('pdf-area-actions');
	await expect(bar.getByRole('alert')).toHaveText('At most 5 images per message.');
	await expect(page.getByTestId('pdf-area')).toBeVisible();
	await expect(page.getByTestId('composer-references')).toHaveCount(0);
	await expectBarInside(page);
	await shot('refused.png');
	await page.keyboard.press('Escape');
	await expect(page.getByTestId('pdf-area-actions')).toHaveCount(0);
	await page.keyboard.press('Escape');
	await expect(page.getByTestId('pdf-area-surface')).toHaveCount(0);
});
