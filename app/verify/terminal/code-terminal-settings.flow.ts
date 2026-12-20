import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/health.json', fakeFolderPicker: 'temp' });

test('code-terminal-settings', async ({ page }) => {
	await page.goto('/');
	await page.getByRole('button', { name: 'Choose session type' }).click();
	await page.getByTestId('sidebar-new-code').click();
	await page.getByTestId('choose-code-folder').click();
	const pane = page.locator('[data-terminal-pane]');
	const accessibility = pane.locator('.xterm-accessibility');
	await expect(pane).toHaveAttribute('data-terminal-ready', 'true');
	await expect(accessibility).toHaveCount(0);

	const dialog = page.getByTestId('settings-dialog');
	const screenReader = dialog.getByRole('switch', { name: 'Screen reader support' });
	const openTerminalSettings = async () => {
		await page.getByRole('link', { name: 'Settings', exact: true }).click();
		await dialog.getByRole('button', { name: 'Terminal', exact: true }).click();
		await expect(screenReader).toBeEnabled();
	};
	await openTerminalSettings();
	await expect(screenReader).not.toBeChecked();
	await screenReader.click();
	await expect(screenReader).toBeChecked();
	await expect(accessibility).toHaveCount(1);
	await page.screenshot({
		path: test.info().outputPath('settings-terminal-screen-reader.png'),
		animations: 'disabled'
	});

	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();
	await page.reload();
	await expect(pane).toHaveAttribute('data-terminal-ready', 'true');
	await expect(accessibility).toHaveCount(1);
	await openTerminalSettings();
	await expect(screenReader).toBeChecked();
	await screenReader.click();
	await expect(screenReader).not.toBeChecked();
	await expect(accessibility).toHaveCount(0);
});
