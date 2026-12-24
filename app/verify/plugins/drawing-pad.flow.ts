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

	// Save the current canvas as a reusable drawing/template and verify drawer flows.
	await tablet.getByRole('button', { name: /^Saved/ }).click();
	const drawer = tablet.getByRole('dialog', { name: 'Saved drawings' });
	await expect(drawer).toBeVisible();
	await drawer.getByLabel('Drawing or template name').fill('Axes template');
	await drawer.getByRole('button', { name: 'Save as' }).click();
	await expect(drawer.getByText('Axes template', { exact: true })).toBeVisible();
	await expect(drawer.getByText('Open: Axes template')).toBeVisible();
	await tablet.screenshot({
		path: test.info().outputPath('drawing-pad-saved-drawer.png'),
		animations: 'disabled'
	});
	await drawer.getByRole('button', { name: 'Close saved drawings' }).click();
	await expect(drawer).toBeHidden();

	// Persist send target preference and cookie auth across a reload without ?token= in URL.
	const targetSelect = tablet.getByLabel('Send to');
	const savedNotes = tablet.waitForResponse(
		(response) =>
			response.url().endsWith('/api/prefs') && response.request().postDataJSON()?.target === 'notes'
	);
	await targetSelect.selectOption('notes');
	expect((await savedNotes).ok()).toBe(true);
	const bareUrl = new URL(padUrl);
	bareUrl.search = '';
	await tablet.goto(bareUrl.toString());
	await expect(tablet.getByLabel('Send to')).toHaveValue('notes');
	await tablet.getByLabel('Send to').selectOption('lesson');
	await expect(tablet.getByRole('button', { name: 'Saved (1)' })).toBeVisible();

	// Load saved drawing as a detached template, then enter immersive fullscreen with full controls.
	await tablet.getByRole('button', { name: 'Saved (1)' }).click();
	await expect(drawer).toBeVisible();
	await drawer.getByRole('button', { name: 'Template' }).click();
	await expect(drawer).toBeHidden();
	await expect(tablet.getByRole('status')).toHaveText('Loaded "Axes template" as template.');

	await tablet.getByRole('button', { name: 'Fullscreen', exact: true }).click();
	await expect(tablet.locator('header.pad-bar')).toHaveCount(0);
	const floatingControls = tablet.getByRole('region', { name: 'Fullscreen controls' });
	await expect(floatingControls).toBeVisible();
	await expect(floatingControls.getByRole('button', { name: 'Saved (1)' })).toBeVisible();
	await expect(floatingControls.getByRole('button', { name: 'Clear', exact: true })).toBeVisible();
	await expect(floatingControls.getByLabel('Send to')).toBeVisible();
	await tablet.screenshot({
		path: test.info().outputPath('drawing-pad-fullscreen.png'),
		animations: 'disabled'
	});
	// Open Saved drawer directly from fullscreen.
	await floatingControls.getByRole('button', { name: 'Saved (1)' }).click();
	await expect(drawer).toBeVisible();
	await drawer.getByRole('button', { name: 'Close saved drawings' }).click();
	await expect(drawer).toBeHidden();

	await floatingControls.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(floatingControls.getByRole('status')).toHaveText('Attached to question answer!');
	await floatingControls.getByRole('button', { name: 'Exit fullscreen', exact: true }).click();
	await expect(tablet.locator('header.pad-bar')).toBeVisible();

	// Rotate the link on desktop and verify in-place Reconnect preserves the canvas.
	await tablet.route('**/api/state', async (route) => {
		const response = await route.fetch();
		const state = await response.json();
		state.prefs.target = 'notes';
		await route.fulfill({ response, json: state });
	});
	await dialog.locator('[data-rotate]').click();
	await expect(dialog.locator('[data-status]')).toContainText('Link rotated');
	const newPadUrl = await urlInput.inputValue();
	expect(newPadUrl).not.toBe(padUrl);
	await expect(tablet.getByRole('button', { name: 'Reconnect', exact: true })).toBeVisible();
	await tablet.getByRole('button', { name: 'Reconnect', exact: true }).click();
	const reconnectDialog = tablet.getByRole('dialog', { name: 'Reconnect to Verstehen' });
	await expect(reconnectDialog).toBeVisible();
	await reconnectDialog.getByLabel('New link or token').fill(newPadUrl);
	const refreshed = tablet.waitForResponse('**/api/state');
	await reconnectDialog.getByRole('button', { name: 'Connect', exact: true }).click();
	expect((await refreshed).ok()).toBe(true);
	await expect(targetSelect).toHaveValue('lesson');
	await expect(reconnectDialog).toBeHidden();
	await expect(tablet.getByRole('status')).toHaveText('Reconnected to Verstehen.');
	await sendButton.click();
	await expect(tablet.getByRole('status')).toHaveText('Attached to question answer!');

	await clearButton.click();
	await expect(tablet.getByRole('status')).toHaveText('Canvas cleared.');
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
	await expect(page.getByTestId('question-dock').locator('img[alt^="drawing-"]')).toHaveCount(3);
	await page.screenshot({
		path: test.info().outputPath('drawing-pad-attached.png'),
		animations: 'disabled'
	});
});
