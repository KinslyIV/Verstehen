import { test, expect } from '../fixtures';
import { startLesson } from '../questions';

test.use({ script: 'verify/scripts/question-probe-answer.json', pluginsEnabled: true });

test('drawing-pad', async ({ page, context, request }) => {
	const enabled = await request.put('/api/plugins/drawing-pad/enabled', {
		data: { enabled: true }
	});
	expect(enabled.ok()).toBe(true);

	await startLesson(page);
	await expect(page.getByTestId('question-dock')).toBeVisible();

	const action = page.getByTestId('plugin-action-drawing-pad:session-drawing-pad');
	await expect(action).toBeVisible();
	await action.click();

	const dialog = page.getByRole('dialog', { name: 'Drawing Pad' });
	await expect(dialog).toBeVisible();
	await expect(dialog.locator('[data-qr] svg')).toBeVisible();
	const urlInput = dialog.locator('[data-url]');
	await expect(urlInput).toHaveValue(/^http:\/\/.+:\d+\/\?token=.+/);
	const padUrl = await urlInput.inputValue();

	await page.screenshot({
		path: test.info().outputPath('drawing-pad-qr-dialog.png'),
		animations: 'disabled'
	});

	const tablet = await context.newPage();
	await tablet.setViewportSize({ width: 820, height: 1180 });
	await tablet.goto(padUrl);
	const sendButton = tablet.getByRole('button', { name: 'Send', exact: true });
	const clearButton = tablet.getByRole('button', { name: 'Clear', exact: true });
	await expect(sendButton).toBeVisible();
	const canvas = tablet.locator('canvas.interactive').first();
	await expect(canvas).toBeVisible();
	const box = await canvas.boundingBox();
	expect(box).not.toBeNull();

	await tablet.mouse.move(box!.x + box!.width * 0.3, box!.y + box!.height * 0.4);
	await tablet.mouse.down();
	await tablet.mouse.move(box!.x + box!.width * 0.65, box!.y + box!.height * 0.55, { steps: 10 });
	await tablet.mouse.up();

	await sendButton.click();
	await expect(tablet.getByRole('status')).toHaveText('Attached to question answer!');

	await clearButton.click();
	await expect(tablet.getByRole('status')).toHaveText('Canvas cleared.');
	await tablet.mouse.move(box!.x + box!.width * 0.35, box!.y + box!.height * 0.6);
	await tablet.mouse.down();
	await tablet.mouse.move(box!.x + box!.width * 0.6, box!.y + box!.height * 0.35, { steps: 10 });
	await tablet.mouse.up();
	await sendButton.click();
	await expect(tablet.getByRole('status')).toHaveText('Attached to question answer!');

	await tablet.screenshot({
		path: test.info().outputPath('drawing-pad-tablet.png'),
		animations: 'disabled'
	});
	await tablet.close();

	await expect(dialog.locator('[data-status]')).toContainText(
		'Attached drawing to question answer'
	);
	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();
	await expect(page.getByTestId('question-dock').locator('img[alt^="drawing-"]')).toHaveCount(2);
	await page.screenshot({
		path: test.info().outputPath('drawing-pad-attached.png'),
		animations: 'disabled'
	});
});
