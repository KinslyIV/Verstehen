import { test, expect } from '../fixtures';

test.use({
	script: 'verify/scripts/chat-terminal-appearance.json',
	fakeFolderPicker: 'temp',
	ligatureTestFont: true
});

test('chat-terminal-appearance', async ({ page, request }) => {
	await page.goto('/session/new?mode=chat');
	await page
		.getByRole('textbox', { name: 'What do you want to learn?' })
		.fill('Port my kitty theme to the terminals.');
	await page.keyboard.press('Enter');
	await expect(page.getByText('Nothing changes until you apply it.')).toBeVisible();

	const card = page.getByTestId('settings-proposal-card');
	await expect(card).toHaveAttribute('data-state', 'open');
	const change = card.getByTestId('settings-proposal-terminal');
	await expect(change).toContainText('Verstehen Ligature Test');
	await expect(change).toContainText('15 px');
	await expect(change.getByTestId('terminal-swatches')).toBeVisible();
	await card.screenshot({
		path: test.info().outputPath('terminal-proposal-open.png'),
		animations: 'disabled'
	});
	expect((await (await request.get('/api/settings')).json()).terminal.colors).toBeNull();

	await card.getByRole('button', { name: 'Apply' }).click();
	await expect(card.getByTestId('settings-proposal-outcome')).toHaveText('Applied');
	await card.screenshot({
		path: test.info().outputPath('terminal-proposal-applied.png'),
		animations: 'disabled'
	});
	const { terminal } = await (await request.get('/api/settings')).json();
	expect(terminal).toMatchObject({
		font_family: 'Verstehen Ligature Test',
		font_size: 15,
		ligatures: true,
		colors: { background: '#1a1b26', foreground: '#c0caf5' }
	});
	expect(terminal.colors.palette).toHaveLength(16);

	await page.getByTestId('sidebar-new-code').click();
	await page.getByTestId('choose-code-folder').click();
	const pane = page.locator('[data-terminal-pane]').first();
	await expect(pane).toHaveAttribute('data-terminal-ready', 'true');
	await expect(pane.locator('.xterm-scrollable-element')).toHaveCSS(
		'background-color',
		'rgb(26, 27, 38)'
	);
	await expect(page.getByTestId('code-pane').first()).toHaveCSS(
		'background-color',
		'rgb(26, 27, 38)'
	);
	await expect(pane).toContainText('project');
	await page.screenshot({
		path: test.info().outputPath('terminal-with-ported-theme.png'),
		animations: 'disabled'
	});
});
