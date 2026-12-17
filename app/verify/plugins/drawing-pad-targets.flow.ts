import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import type { BrowserContext, Locator, Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { createSession } from '../compaction';
import { writePng } from '../files';
import { sideThread } from '../side-chat';

test.use({
	script: 'verify/scripts/health.json',
	pluginsEnabled: true,
	fakeNotePicker: 'temp',
	viewport: { width: 1600, height: 900 }
});

const FIGURE_WIDTH = 320;
const FIGURE = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${FIGURE_WIDTH} 180"><rect width="320" height="180" fill="#dbeafe"/><circle cx="160" cy="90" r="60" fill="#2563eb"/></svg>`;
const DIAGRAMS = [
	'A flowchart, then a chart:',
	'```mermaid\ngraph LR\n  limit[Limit] --> slope[Slope]\n  slope --> derivative[Derivative]\n```',
	'```mermaid\npie title Practice\n  "Limits" : 40\n  "Slopes" : 60\n```'
].join('\n\n');

async function openPad(page: Page, context: BrowserContext): Promise<Page> {
	await page.getByTestId('plugin-action-drawing-pad:session-drawing-pad').click();
	const dialog = page.getByRole('dialog', { name: 'Drawing Pad' });
	await expect(dialog.locator('[data-url]')).toHaveValue(/token=.+/);
	const url = await dialog.locator('[data-url]').inputValue();
	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();
	const tablet = await context.newPage();
	await tablet.setViewportSize({ width: 1180, height: 820 });
	const stream = tablet.waitForResponse((response) => response.url().includes('/api/events'));
	await tablet.goto(url);
	expect((await stream).ok()).toBe(true);
	return tablet;
}

async function draw(tablet: Page): Promise<void> {
	const box = (await tablet.locator('canvas.interactive').first().boundingBox())!;
	await tablet.mouse.move(box.x + 400, box.y + 300);
	await tablet.mouse.down();
	await tablet.mouse.move(box.x + 600, box.y + 420, { steps: 10 });
	await tablet.mouse.up();
}

async function sendTo(tablet: Page, target: string, status: string): Promise<void> {
	await tablet.getByRole('combobox', { name: 'Send to' }).selectOption(target);
	await tablet.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(tablet.getByRole('status')).toHaveText(status);
}

async function sendToPad(page: Page, figure: Locator, tablet: Page, status: string) {
	const control = figure.getByTestId('send-to-pad');
	await control.getByRole('button', { name: 'Send to Drawing Pad' }).click();
	await expect(control.getByRole('status')).toHaveText('Sent to pad');
	await expect(tablet.getByRole('status')).toHaveText(status);
}

test('drawing-pad-targets', async ({
	page,
	context,
	request,
	appendEntries,
	pickedNote,
	dataDirectory
}, testInfo) => {
	test.setTimeout(90_000);
	const shot = (target: Page, name: string) =>
		target.screenshot({ path: testInfo.outputPath(name), animations: 'disabled' });
	const photo = resolve(dataDirectory, 'photo.png');
	await writePng(photo);
	const uploaded = await request.post('/api/images', { data: await readFile(photo) });
	expect(uploaded.ok()).toBe(true);

	const session = await createSession(request, 'Derivatives');
	await appendEntries(session, [
		{ kind: 'user', entry_id: 'u-1', text: 'What is this?', images: [await uploaded.json()] },
		{
			kind: 'assistant',
			entry_id: 'a-1',
			stop_reason: 'stop',
			parts: [{ type: 'text', text: DIAGRAMS }]
		},
		{
			kind: 'marker',
			entry_id: 'steer-1',
			marker_type: 'subagent-steer',
			content: 'A figure',
			display: true,
			details: { kind: 'visual', result: { svg: FIGURE } }
		}
	]);

	await page.goto(`/session/${session}`);
	await expect(page.getByTestId('visual-card')).toBeVisible();
	await expect(page.getByTestId('send-to-pad')).toHaveCount(0);
	const enabled = await request.put('/api/plugins/drawing-pad/enabled', {
		data: { enabled: true }
	});
	expect(enabled.ok()).toBe(true);
	await expect(page.getByTestId('send-to-pad')).toHaveCount(3);

	const figure = page.getByTestId('visual-card');
	await figure.getByRole('button', { name: 'Send to Drawing Pad' }).click();
	await expect(figure.getByTestId('send-to-pad')).toContainText(
		'Open Drawing Pad on your tablet first'
	);

	const tablet = await openPad(page, context);
	await draw(tablet);
	await sendTo(tablet, 'notes', 'Open a note in Verstehen first.');
	await sendTo(tablet, 'side-chat', 'Attached to side chat!');
	await expect(sideThread(page).getByTestId('composer-image')).toHaveAttribute(
		'data-status',
		'ready'
	);
	await shot(page, 'side-chat-attached.png');

	await page.getByRole('tab', { name: 'Notes' }).click();
	await page.getByRole('button', { name: 'New', exact: true }).click();
	const editor = page.getByTestId('note-editor').locator('.ProseMirror');
	await editor.click();
	await page.keyboard.type('Slopes');
	await page.getByRole('tab', { name: 'Plan', exact: true }).click();
	await sendTo(tablet, 'notes', 'Attached to notes!');
	const images = page.getByTestId('note-editor').locator('img');
	const imageWidth = (index: number) =>
		images.nth(index).evaluate((element) => (element as HTMLImageElement).naturalWidth);
	await expect(images).toHaveCount(1);
	await expect.poll(() => imageWidth(0)).toBeGreaterThan(0);
	await expect
		.poll(() => readFile(pickedNote, 'utf8'))
		.toMatch(/^Slopes\n\n!\[[^\]]*\]\(lecture-notes\.assets\/[^)]*drawing-[^)]*\.png\)\n$/);
	await shot(page, 'notes-attached.png');

	await sendToPad(page, figure, tablet, 'Added figure to canvas.');
	await shot(tablet, 'tablet-figure.png');
	await sendTo(tablet, 'notes', 'Attached to notes!');
	await expect(images).toHaveCount(2);
	await expect
		.poll(async () => (await imageWidth(1)) - (await imageWidth(0)))
		.toBeGreaterThan(FIGURE_WIDTH);

	const diagrams = page.getByTestId('md-mermaid');
	await sendToPad(page, diagrams.nth(0), tablet, 'Added diagram to canvas.');
	await shot(tablet, 'tablet-diagram.png');
	await tablet.getByRole('button', { name: 'Clear', exact: true }).click();
	await sendToPad(page, diagrams.nth(1), tablet, 'Added diagram to canvas.');
	await shot(tablet, 'tablet-picture-diagram.png');
	await diagrams.nth(0).scrollIntoViewIfNeeded();
	await shot(page, 'desktop-buttons.png');

	await page.getByTestId('message-image').click();
	await sendToPad(page, page.getByTestId('zoom-dialog'), tablet, 'Added image to canvas.');
	await shot(page, 'desktop-image.png');
	await page.getByTestId('zoom-close').click();
	await sendTo(tablet, 'notes', 'Attached to notes!');
	await expect(images).toHaveCount(3);
	await shot(tablet, 'tablet-all.png');
	await tablet.close();
});
