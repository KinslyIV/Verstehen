import { test, expect } from '../fixtures';
import { loneMarkerRows } from '../terminal';

test.use({
	script: 'verify/scripts/health.json',
	fakeFolderPicker: 'temp',
	ligatureTestFont: true,
	deviceScaleFactor: 1.25
});

const colors = {
	background: '#102030',
	foreground: '#e0e0e0',
	cursor: '#ffcc00',
	selection_background: '#445566',
	palette: [
		'#000000',
		'#ff0055',
		'#00cc66',
		'#ffaa00',
		'#3377ff',
		'#aa44ff',
		'#00cccc',
		'#cccccc',
		'#555555',
		'#ff5588',
		'#33ff99',
		'#ffcc33',
		'#6699ff',
		'#cc77ff',
		'#33ffff',
		'#ffffff'
	]
};

test('code-terminal-settings', async ({ page, request }) => {
	await page.goto('/');
	await page.getByTestId('sidebar-new-code').click();
	await page.getByTestId('choose-code-folder').click();
	const pane = page.locator('[data-terminal-pane]').first();
	await expect(pane).toHaveAttribute('data-terminal-ready', 'true');
	await expect(pane).toHaveAttribute('data-terminal-renderer', 'dom');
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
	const ligatures = dialog.getByRole('switch', { name: 'Ligatures' });
	await ligatures.click();
	await expect(ligatures).toBeChecked();
	const fontSaved = page.waitForResponse(
		(response) =>
			response.url().endsWith('/api/settings') && response.request().method() === 'PATCH'
	);
	await dialog.getByTestId('terminal-font-select').selectOption('Verstehen Ligature Test');
	await fontSaved;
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

	await expect.poll(() => loneMarkerRows(pane)).toBe(0);
	await expect(pane).toHaveAttribute('data-terminal-ligatures', 'true');
	await expect(pane.locator('.xterm-rows')).not.toHaveCSS('letter-spacing', '0px');
	await expect(pane.locator('.xterm-rows')).toHaveCSS('font-feature-settings', '"calt", "liga"');
	await pane.click();
	await page.keyboard.type("printf '=> != -> ===\\n'");
	await page.keyboard.press('Enter');
	await expect(pane).toContainText('=> != -> ===');
	const screen = pane.locator('.xterm-screen');
	const joined = await screen.screenshot({
		path: test.info().outputPath('terminal-ligatures-on.png'),
		animations: 'disabled'
	});

	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	await dialog.getByRole('button', { name: 'Terminal', exact: true }).click();
	await ligatures.click();
	await expect(ligatures).not.toBeChecked();
	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();
	await expect(pane).not.toHaveAttribute('data-terminal-ligatures', 'true');
	await expect(pane.locator('.xterm-rows')).toHaveCSS('font-feature-settings', 'normal');
	await expect
		.poll(async () => (await screen.screenshot()).equals(joined), { timeout: 5000 })
		.toBe(false);
	await screen.screenshot({
		path: test.info().outputPath('terminal-ligatures-off.png'),
		animations: 'disabled'
	});

	const viewport = pane.locator('.xterm-scrollable-element');
	const themeBackground = await viewport.evaluate(
		(element) => getComputedStyle(element).backgroundColor
	);
	expect(themeBackground).not.toBe('rgb(16, 32, 48)');
	await page.evaluate(async (terminalColors) => {
		const current = await (await fetch('/api/settings')).json();
		const response = await fetch('/api/settings', {
			method: 'PATCH',
			headers: { 'content-type': 'application/json' },
			body: JSON.stringify({ terminal: { ...current.terminal, colors: terminalColors } })
		});
		window.dispatchEvent(
			new CustomEvent('verstehen:settings-changed', { detail: await response.json() })
		);
	}, colors);
	await expect(viewport).toHaveCSS('background-color', 'rgb(16, 32, 48)');
	await expect(page.getByTestId('code-pane').first()).toHaveCSS(
		'background-color',
		'rgb(16, 32, 48)'
	);
	await pane.click();
	await page.keyboard.type("printf '\\033[31mRED-TEXT\\033[0m\\n'");
	await page.keyboard.press('Enter');
	await expect(pane).toContainText('RED-TEXT');
	await expect(pane.locator('.xterm-fg-1').first()).toHaveCSS('color', 'rgb(255, 0, 85)');
	await screen.screenshot({
		path: test.info().outputPath('terminal-custom-colors.png'),
		animations: 'disabled'
	});
	await page.screenshot({
		path: test.info().outputPath('terminal-custom-colors-page.png'),
		animations: 'disabled'
	});

	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	await dialog.getByRole('button', { name: 'Terminal', exact: true }).click();
	const colorsRow = dialog.getByTestId('terminal-row-colors');
	await expect(colorsRow.getByTestId('terminal-swatches')).toBeVisible();
	await expect(colorsRow.getByText('Ask Chat to port your kitty theme')).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('settings-terminal-colors.png'),
		animations: 'disabled'
	});
	const reset = colorsRow.getByRole('button', { name: 'Reset colors' });
	await expect(reset).toBeEnabled();
	await reset.click();
	await expect(colorsRow.getByText('Verstehen theme')).toBeVisible();
	await expect(reset).toBeDisabled();
	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();
	await expect(viewport).toHaveCSS('background-color', themeBackground);
	await expect(page.getByTestId('code-pane').first()).not.toHaveCSS(
		'background-color',
		'rgb(16, 32, 48)'
	);
	await page.screenshot({
		path: test.info().outputPath('terminal-colors-reset.png'),
		animations: 'disabled'
	});

	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	await dialog.getByRole('button', { name: 'Terminal', exact: true }).click();
	const gpu = dialog.getByRole('switch', { name: 'GPU rendering' });
	await expect(gpu).not.toBeChecked();
	await gpu.click();
	await expect(gpu).toBeChecked();
	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();
	await expect(pane).toHaveAttribute('data-terminal-renderer', 'webgl');
	await pane.click();
	await page.keyboard.type('echo gpu-rendering-check');
	await page.keyboard.press('Enter');
	await expect(pane).toContainText('gpu-rendering-check');
	await screen.screenshot({
		path: test.info().outputPath('terminal-gpu-rendering.png'),
		animations: 'disabled'
	});

	const settings = await (await request.get('/api/settings')).json();
	expect(settings.terminal).toEqual({
		font_family: 'Verstehen Ligature Test',
		font_size: 20,
		ligatures: false,
		gpu_rendering: true,
		colors: null
	});
});
