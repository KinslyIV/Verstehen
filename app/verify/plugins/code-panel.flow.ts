import { mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { expectPrompt } from '../terminal';

test.use({
	script: 'verify/scripts/health.json',
	fakeAgents: true,
	fakeFolderPicker: 'temp',
	plugins: ['code-notebook'],
	viewport: { width: 1600, height: 900 }
});

const notebookTab = (page: Page) =>
	page.getByRole('complementary').getByRole('tab', { name: 'Notebook', exact: true });
const filesTab = (page: Page) =>
	page.getByRole('complementary').getByRole('tab', { name: 'Files', exact: true });

test('code-panel', async ({ page, request, dataDirectory }, testInfo) => {
	expect(
		(await request.put('/api/plugins/code-notebook/enabled', { data: { enabled: true } })).ok()
	).toBe(true);
	const workspace = resolve(dataDirectory, 'workspace');
	await mkdir(workspace);
	const created = await page.request.post('/api/code/sessions', { data: { folder: workspace } });
	const sessionId: string = (await created.json()).id;
	await page.goto(`/session/${sessionId}`);
	await expectPrompt(page.locator('[data-terminal-pane]').first(), 'workspace');
	await page.getByTestId('code-add-tab').click();
	await page.getByTestId('code-add-agent-claude').click();
	const agent = page.locator('[data-terminal-pane]').first();
	await expect(agent).toContainText('hook called');

	let calls = 0;
	async function openNotebook(title: string) {
		const answerFile = resolve(workspace, '.fake-demo-answer.json');
		await rm(answerFile, { force: true });
		const file = resolve(dataDirectory, `notebook-${calls++}.json`);
		await writeFile(file, JSON.stringify({ title }));
		await agent.click();
		await page.keyboard.type(`tool open_notebook ${file}`);
		await page.keyboard.press('Enter');
		await expect
			.poll(() => readFile(answerFile, 'utf8').catch(() => ''), { timeout: 20_000 })
			.not.toBe('');
		return JSON.parse(await readFile(answerFile, 'utf8'));
	}

	const toggle = page.getByRole('button', { name: 'Toggle right panel' });
	await expect(toggle).toHaveAttribute('aria-expanded', 'false');
	const first = await openNotebook('Orbits');
	expect(first.isError).toBe(false);
	await expect(toggle).toHaveAttribute('aria-expanded', 'true');
	await expect(notebookTab(page)).toHaveAttribute('aria-selected', 'true');
	await expect(page.getByTestId('notebook-heading')).toHaveText('Notebook: Orbits');
	await page.screenshot({
		path: testInfo.outputPath('notebook-opened.png'),
		animations: 'disabled'
	});

	await filesTab(page).click();
	await openNotebook('Tides');
	await expect(filesTab(page)).toHaveAttribute('aria-selected', 'true');
	await expect(page.getByTestId('tab-dot')).toBeVisible();
	await page.screenshot({ path: testInfo.outputPath('notebook-dot.png'), animations: 'disabled' });
	await notebookTab(page).click();
	await expect(page.getByTestId('tab-dot')).toHaveCount(0);
	await expect(page.getByTestId('notebook-heading')).toHaveText('Notebook: Tides');

	expect(
		(await request.put('/api/plugins/code-notebook/enabled', { data: { enabled: false } })).ok()
	).toBe(true);
	await expect(notebookTab(page)).toHaveCount(0);
	await expect(filesTab(page)).toHaveAttribute('aria-selected', 'true');
	const disabled = await openNotebook('Gone');
	expect(disabled.isError).toBe(true);
	await page.screenshot({
		path: testInfo.outputPath('notebook-disabled.png'),
		animations: 'disabled'
	});
});
