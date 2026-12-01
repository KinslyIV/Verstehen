import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/health.json', fakeFolderPicker: 'temp' });

test('code-terminal-settings', async ({ page, request }) => {
	await page.goto('/');
	await page.getByTestId('sidebar-new-code').click();
	await page.getByTestId('choose-code-folder').click();
	const pane = page.locator('[data-terminal-pane]').first();
	await expect(pane).toHaveAttribute('data-terminal-ready', 'true');
	const measuredSize = () =>
		pane.locator('.xterm-accessibility').evaluate((element) => getComputedStyle(element).fontSize);
	await pane.click();
	await page.keyboard.type('echo terminal-size-check');
	await page.keyboard.press('Enter');
	await expect(pane).toContainText('terminal-size-check');
	await expect.poll(measuredSize).toBe('13px');
	const columns = await pane.locator('.xterm-screen').evaluate((element) => element.clientWidth);
	await page.screenshot({
		path: test.info().outputPath('terminal-size-13.png'),
		animations: 'disabled'
	});

	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	const dialog = page.getByTestId('settings-dialog');
	await dialog.getByRole('button', { name: 'Terminal', exact: true }).click();
	await expect(dialog.getByRole('heading', { name: 'Terminal', exact: true })).toBeVisible();
	await expect(dialog.getByTestId('terminal-font-select')).toBeEnabled();
	const size = dialog.getByRole('spinbutton', { name: 'Font size' });
	await size.fill('20');
	const saved = page.waitForResponse(
		(response) =>
			response.url().endsWith('/api/settings') && response.request().method() === 'PATCH'
	);
	await size.press('Enter');
	await saved;
	await dialog.getByRole('switch', { name: 'Ligatures' }).click();
	await expect(dialog.getByRole('switch', { name: 'Ligatures' })).toBeChecked();
	await page.screenshot({
		path: test.info().outputPath('settings-terminal.png'),
		animations: 'disabled'
	});
	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();

	await expect.poll(measuredSize).toBe('20px');
	await expect(pane.locator('.xterm-screen')).not.toHaveJSProperty('clientWidth', columns);
	await expect(pane).toHaveAttribute('data-terminal-ready', 'true');
	await page.screenshot({
		path: test.info().outputPath('terminal-size-20.png'),
		animations: 'disabled'
	});

	const settings = await (await request.get('/api/settings')).json();
	expect(settings.terminal).toEqual({ font_family: null, font_size: 20, ligatures: true });
});
