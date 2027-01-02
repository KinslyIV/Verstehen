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

	const colors = dialog.getByTestId('terminal-colors-select');
	const background = dialog.getByTestId('terminal-background-input');
	const brightBold = dialog.getByRole('switch', { name: 'Bright colors for bold text' });
	const boldWeight = dialog.getByTestId('terminal-bold-weight-select');
	await expect(background).toHaveCount(0);
	await colors.click();
	await page.getByRole('option', { name: 'Kitty default' }).click();
	await expect(background).toHaveValue('#000000');
	await expect(background).toBeEnabled();
	await background.fill('#222222');
	await background.press('Enter');
	await expect(background).toBeEnabled();
	await expect(background).toHaveValue('#222222');
	await expect(colors).toHaveText('Kitty default');
	await boldWeight.click();
	await page.getByRole('option', { name: 'SemiBold' }).click();
	await expect(brightBold).toBeEnabled();
	await brightBold.click();
	await expect(brightBold).not.toBeChecked();
	const storedLines = dialog.getByTestId('terminal-scrollback-input');
	await expect(storedLines).toBeEnabled();
	await expect(storedLines).toHaveValue('10000');
	await storedLines.fill('20000');
	await storedLines.press('Enter');
	await expect(storedLines).toBeEnabled();
	await expect(storedLines).toHaveValue('20000');
	await brightBold.scrollIntoViewIfNeeded();
	await page.screenshot({
		path: test.info().outputPath('settings-terminal-kitty.png'),
		animations: 'disabled'
	});
	await background.scrollIntoViewIfNeeded();
	await page.screenshot({
		path: test.info().outputPath('settings-terminal-kitty-colors.png'),
		animations: 'disabled'
	});

	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();
	const rows = pane.locator('.xterm-rows');
	await pane.locator('.xterm').click();
	await page.keyboard.type('seq 1 12000');
	await page.keyboard.press('Enter');
	await expect(rows).toContainText('12000');
	await expect(rows).toContainText('11999');
	await page.reload();
	await expect(pane).toHaveAttribute('data-terminal-ready', 'true');
	await pane.locator('.xterm').click();
	await pane.locator('.xterm').hover();
	const slider = (await pane
		.locator('.xterm-scrollbar.xterm-vertical .xterm-slider')
		.boundingBox())!;
	await page.mouse.move(slider.x + slider.width / 2, slider.y + slider.height / 2);
	await page.mouse.down();
	await page.mouse.move(slider.x + slider.width / 2, 0, { steps: 5 });
	await page.mouse.up();
	await expect(rows).toContainText('seq 1 12000');
	await page.keyboard.type("printf '\\033[1;31mbold-%s\\033[0m plain\\n' red");
	await page.keyboard.press('Enter');
	const boldText = pane.locator('.xterm-bold.xterm-fg-1', { hasText: 'bold-red' });
	await expect(boldText).toHaveCSS('color', 'rgb(204, 4, 3)');
	await expect(boldText).toHaveCSS('font-weight', '600');
	await expect(pane.locator('.xterm-scrollable-element')).toHaveCSS(
		'background-color',
		'rgb(34, 34, 34)'
	);
	await page.screenshot({
		path: test.info().outputPath('terminal-kitty.png'),
		animations: 'disabled'
	});
});
