import { access } from 'node:fs/promises';
import { basename, resolve } from 'node:path';
import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/health.json', fakeFolderPicker: 'temp' });

test('code-session', async ({ page, projectFolder }) => {
	await page.goto('/');
	await page.getByTestId('sidebar-new-code').click();
	await expect(page.getByTestId('recent-code-folders')).toBeVisible();
	await page.getByTestId('choose-code-folder').click();

	await expect(page.getByTestId('code-folder-badge')).toHaveText(basename(projectFolder));
	await expect(page.getByTestId('code-folder-badge')).toHaveAttribute('title', projectFolder);
	await expect(page.getByTestId('code-pane-close')).toHaveCount(0);
	await expect(page.getByTestId('code-tab').first()).toHaveText('Shell');
	await expect(page.getByPlaceholder('What do you want to learn?')).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Toggle right panel' })).toHaveCount(0);
	await expect(page.getByTestId('phase-chip')).toHaveCount(0);
	const panes = page.locator('[data-terminal-pane]');
	await expect(panes).toHaveCount(1);
	await expect(panes.first()).toHaveAttribute('data-terminal-ready', 'true');

	await panes.first().click();
	await page.keyboard.type('echo hi && touch .verify-hi');
	await page.keyboard.press('Enter');
	await expect(panes.first()).toContainText('hi');
	await expect
		.poll(() =>
			access(resolve(projectFolder, '.verify-hi')).then(
				() => true,
				() => false
			)
		)
		.toBe(true);
	await page.screenshot({
		path: test.info().outputPath('code-terminal.png'),
		animations: 'disabled'
	});

	await page.getByTestId('code-split-right').click();
	await expect(panes).toHaveCount(2);
	await expect(page.getByTestId('code-split-right')).toBeDisabled();
	await expect(page.getByTestId('code-split-down')).toBeDisabled();
	await expect(panes.nth(1)).toHaveAttribute('data-terminal-ready', 'true');
	await expect(panes.nth(1)).toContainText('project');
	const close = page.getByTestId('code-pane-close').first();
	await page.mouse.move(0, 0);
	await page.getByTestId('code-toolbar').hover();
	await expect(close).toHaveCSS('opacity', '0');
	await page.screenshot({ path: test.info().outputPath('code-split.png'), animations: 'disabled' });
	await page.getByTestId('code-pane').first().hover();
	await expect(close).toHaveCSS('opacity', '1');
	await page.screenshot({
		path: test.info().outputPath('code-split-hover.png'),
		animations: 'disabled'
	});

	await page.getByTestId('code-add-tab').click();
	await page.getByTestId('code-add-agent-shell').click();
	await expect(page.getByTestId('code-tab')).toHaveCount(2);
	await expect(page.locator('[data-terminal-pane]')).toHaveCount(1);
	await expect(page.locator('[data-terminal-pane]').first()).toHaveAttribute(
		'data-terminal-ready',
		'true'
	);
	await expect(page.locator('[data-terminal-pane]').first()).toContainText('project');
	await page.screenshot({ path: test.info().outputPath('code-tabs.png'), animations: 'disabled' });

	await page.getByTestId('code-tab').first().getByRole('button').first().click();
	await expect(panes).toHaveCount(2);
	await expect(panes.first()).toContainText('hi');

	await page.reload();
	await expect(page.getByTestId('code-tab')).toHaveCount(2);
	await expect(page.getByTestId('code-folder-badge')).toHaveText(basename(projectFolder));
	await expect(panes).toHaveCount(2);
	await expect(panes.first()).toHaveAttribute('data-terminal-ready', 'true');
	await expect(panes.nth(1)).toHaveAttribute('data-terminal-ready', 'true');
	await panes.first().click();
	await page.keyboard.type('touch .verify-reload');
	await page.keyboard.press('Enter');
	await expect
		.poll(() =>
			access(resolve(projectFolder, '.verify-reload')).then(
				() => true,
				() => false
			)
		)
		.toBe(true);
	await page.screenshot({
		path: test.info().outputPath('code-reload.png'),
		animations: 'disabled'
	});
});
