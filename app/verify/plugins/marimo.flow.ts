import { test, expect } from '../fixtures';
import { startLesson } from '../questions';
import { sendLessonMessage, waitForPlan } from '../teaching';

test.use({ script: 'verify/scripts/marimo.json', pluginsEnabled: true });

test('marimo', async ({ page, request }) => {
	const live = process.env.VERSTEHEN_VERIFY_MARIMO === '1';
	if (live) test.setTimeout(300_000);
	await page.goto('/settings?section=plugins');
	const toggle = page.getByRole('switch', { name: 'Enable Marimo Visualizer' });
	await expect(toggle).not.toBeChecked();
	await toggle.click();
	await page.getByTestId('plugin-open-settings-marimo-visualizer').click();
	const trust = page.getByRole('switch', { name: 'Trust local Python execution' });
	await expect(trust).toBeEnabled();
	await expect(trust).not.toBeChecked();
	await expect(page.getByText('Python runtime', { exact: true })).toBeVisible();
	const appearance = page.getByRole('combobox', { name: 'Appearance' });
	await appearance.click();
	await page.getByRole('option', { name: 'Dark', exact: true }).click();
	await expect(appearance).toHaveText('Dark');
	await appearance.click();
	await page.getByRole('option', { name: 'Auto', exact: true }).click();
	await expect(appearance).toHaveText('Auto');

	await page.screenshot({
		path: test.info().outputPath('marimo-settings.png'),
		animations: 'disabled'
	});
	if (live) {
		await trust.click();
		await expect(trust).toBeChecked();
	}
	await startLesson(page);
	await waitForPlan(page);
	await sendLessonMessage(page, 'Show me how slope changes height.');
	const card = page.getByTestId('plugin-tool-card');
	await expect(card).toContainText('A changing slope');
	await expect(page.getByText('What happens when the slope doubles?')).toBeVisible({
		timeout: live ? 240_000 : 15_000
	});
	if (live) {
		const notebook = card.frameLocator('iframe');
		await expect(notebook.getByText('Height at x = 3 is 6')).toBeVisible({ timeout: 30_000 });
		await notebook.getByRole('slider').first().press('ArrowRight');
		await expect(notebook.getByText('Height at x = 3 is 9')).toBeVisible();
		await card.getByRole('button', { name: 'View Python Source' }).click();
		await expect(card.getByLabel('Notebook source code')).toContainText('mo.ui.slider');
		await expect(
			card.getByLabel('Notebook source code').getByText('import', { exact: true }).first()
		).toHaveCSS('color', 'rgb(249, 117, 131)');
		await page.screenshot({
			path: test.info().outputPath('marimo-source.png'),
			animations: 'disabled'
		});
		await card.getByRole('button', { name: 'Close', exact: true }).click();
		const download = page.waitForEvent('download');
		await card.getByRole('button', { name: 'Download .py' }).click();
		expect((await download).suggestedFilename()).toMatch(/-v1\.py$/);
		await card.getByRole('button', { name: 'Expand visualizer' }).click();
		await card.getByRole('button', { name: 'Exit expanded view' }).click();
		await expect(notebook.getByText('Height at x = 3 is 9')).toBeVisible();
		// Written, not run by the author: the one running notebook moves to the Marimo tab and back with its state.
		await card.getByRole('button', { name: 'Move to panel' }).click();
		const tools = page.getByRole('complementary', { name: 'Session tools' });
		await expect(tools.getByRole('tab', { name: 'Marimo', exact: true })).toHaveAttribute(
			'aria-selected',
			'true'
		);
		await expect(tools.frameLocator('iframe').getByText('Height at x = 3 is 9')).toBeVisible();
		const notebooks = tools.getByRole('combobox', { name: 'Choose notebook' });
		await expect(notebooks).toHaveText('A changing slope');
		await notebooks.click();
		await expect(page.getByRole('option', { name: 'A changing slope' })).toHaveAttribute(
			'aria-selected',
			'true'
		);
		await page.keyboard.press('Escape');
		await page.screenshot({
			path: test.info().outputPath('marimo-docked.png'),
			animations: 'disabled'
		});
		await tools.getByRole('button', { name: 'Move back to conversation' }).click();
		await expect(notebook.getByText('Height at x = 3 is 9')).toBeVisible();
		await sendLessonMessage(page, 'The height doubles.');
		await expect(page.getByText('Right: the height doubles too.')).toBeVisible();
		await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeVisible();
		await page.waitForTimeout(1000);
		await expect(notebook.getByText('Height at x = 3 is 9')).toBeVisible();
		await page.getByRole('link', { name: 'New session' }).click();
		await expect(card).toHaveCount(0);
		await page.goBack();
		await expect(notebook.getByText('Height at x = 3 is 9')).toBeVisible();
	} else {
		const gate = card.getByText('Run notebooks on this computer');
		await gate.click();
		await expect(
			card.getByRole('button', { name: 'Allow local Python for all notebooks' })
		).toBeVisible();
		await expect(card.locator('iframe')).toHaveCount(0);
	}
	await card.scrollIntoViewIfNeeded();
	await page.screenshot({
		path: test.info().outputPath(live ? 'marimo-live.png' : 'marimo-consent.png'),
		animations: 'disabled'
	});
	await page.reload();
	await expect(card).toContainText('A changing slope');
	if (live)
		await expect(card.frameLocator('iframe').getByRole('slider').first()).toBeVisible({
			timeout: 30_000
		});
	else await expect(card.getByText('Run notebooks on this computer')).toBeVisible();
	expect(
		(await request.put('/api/plugins/marimo-visualizer/enabled', { data: { enabled: false } })).ok()
	).toBe(true);
	await expect(card).toHaveCount(0);
	await expect(page.getByTestId('tool-call-name')).toHaveText('marimo_visualize');
});
