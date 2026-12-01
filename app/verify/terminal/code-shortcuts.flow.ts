import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/health.json', fakeFolderPicker: 'temp' });

test('code-shortcuts', async ({ page }) => {
	await page.goto('/session/new?mode=code');
	await page.getByTestId('choose-code-folder').click();
	const pane = page.locator('[data-terminal-pane]').first();
	await expect(pane).toHaveAttribute('data-terminal-ready', 'true');
	await pane.click();
	const search = page.getByLabel('Search sessions');

	await page.keyboard.press('Control+j');
	await page.keyboard.press('Control+Shift+F');
	await expect(search).not.toBeFocused();
	await expect(page.getByRole('complementary', { name: 'Plan and activity' })).toHaveCount(0);
	await expect(page.locator('.xterm-helper-textarea')).toBeFocused();

	await page.getByTestId('code-toolbar').click({ position: { x: 4, y: 4 } });
	await page.keyboard.press('Control+Shift+F');
	await expect(search).toBeFocused();
	await page.screenshot({
		path: test.info().outputPath('code-shortcuts.png'),
		animations: 'disabled'
	});
});
