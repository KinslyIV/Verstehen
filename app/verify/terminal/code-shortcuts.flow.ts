import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/health.json', fakeFolderPicker: 'temp' });

test('code-shortcuts', async ({ page }) => {
	await page.goto('/session/new?mode=code');
	await page.getByTestId('choose-code-folder').click();
	const pane = page.locator('[data-terminal-pane]').first();
	await expect(pane).toHaveAttribute('data-terminal-ready', 'true');
	await pane.click();
	const search = page.getByLabel('Search sessions');

	for (const [key, byte] of [
		['Control+j', '0a'],
		['Escape', '1b']
	] as const) {
		await page.keyboard.type(
			`sh -c 'stty raw -echo; printf "ARMED-%s" ${byte}; dd bs=1 count=1 2>/dev/null | od -An -tx1 | tr -d " \\n" | sed "s/^/GOT=/"; stty sane; echo'`
		);
		await page.keyboard.press('Enter');
		await expect(pane).toContainText(`ARMED-${byte}`);
		await page.keyboard.press(key);
		await expect(pane).toContainText(`GOT=${byte}`);
	}
	await expect(page.getByRole('complementary', { name: 'Plan and activity' })).toHaveCount(0);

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
