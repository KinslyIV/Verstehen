import { mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { expectPrompt } from '../terminal';

test.use({
	script: 'verify/scripts/health.json',
	fakeAgents: true,
	fakeFolderPicker: 'temp',
	pluginsEnabled: true,
	viewport: { width: 1600, height: 900 }
});

const live = process.env.VERSTEHEN_VERIFY_MARIMO === '1';
const NOTEBOOK = (message: string) => `import marimo

__generated_with = "0.25.2"
app = marimo.App()


@app.cell
def _():
    import marimo as mo

    mo.md("${message}")
    return


if __name__ == "__main__":
    app.run()
`;

const marimoTab = (page: Page) =>
	page.getByRole('complementary').getByRole('tab', { name: 'Marimo', exact: true });

/** A Code session with a Claude pane whose fake agent calls plugin tools: `tool <name> <json file>`. */
async function openSession(page: Page, request: Page['request'], dataDirectory: string) {
	expect(
		(await request.put('/api/plugins/marimo-visualizer/enabled', { data: { enabled: true } })).ok()
	).toBe(true);
	const workspace = resolve(dataDirectory, 'workspace');
	await mkdir(workspace);
	await writeFile(resolve(workspace, 'orbits.py'), NOTEBOOK('Orbits are ellipses'));
	const created = await page.request.post('/api/code/sessions', { data: { folder: workspace } });
	await page.goto(`/session/${(await created.json()).id}`);
	await expectPrompt(page.locator('[data-terminal-pane]').first(), 'workspace');
	await page.getByTestId('code-add-tab').click();
	await page.getByTestId('code-add-agent-claude').click();
	const agent = page.locator('[data-terminal-pane]').first();
	await expect(agent).toContainText('hook called');
	let calls = 0;
	async function showNotebook(path: string, title: string) {
		const answerFile = resolve(workspace, '.fake-demo-answer.json');
		await rm(answerFile, { force: true });
		const file = resolve(dataDirectory, `show-${calls++}.json`);
		await writeFile(file, JSON.stringify({ path, title }));
		await agent.click();
		await page.keyboard.type(`tool marimo_show_notebook ${file}`);
		await page.keyboard.press('Enter');
		await expect
			.poll(() => readFile(answerFile, 'utf8').catch(() => ''), { timeout: 120_000 })
			.not.toBe('');
		return JSON.parse(await readFile(answerFile, 'utf8'));
	}
	return { workspace, showNotebook };
}

test('marimo-code-trust-off', async ({ page, request, dataDirectory }, testInfo) => {
	const { showNotebook } = await openSession(page, request, dataDirectory);
	const refused = await showNotebook('orbits.py', 'Orbits');
	expect(refused.isError).toBe(true);
	expect(JSON.stringify(refused.content)).toContain('Settings → Plugins → Marimo Visualizer');
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await marimoTab(page).click();
	const panel = page.getByRole('complementary');
	await expect(panel.getByText('Trust local Python execution is off')).toBeVisible();
	await expect(panel.getByText('No notebook yet')).toBeVisible();
	await page.screenshot({
		path: testInfo.outputPath('marimo-code-trust-off.png'),
		animations: 'disabled'
	});
});

test('marimo-code', async ({ page, request, dataDirectory }, testInfo) => {
	test.skip(!live, 'Needs uv and the network: run with VERSTEHEN_VERIFY_MARIMO=1');
	test.setTimeout(300_000);
	const { workspace, showNotebook } = await openSession(page, request, dataDirectory);
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await marimoTab(page).click();
	const panel = page.getByRole('complementary');
	await panel.getByText('Run notebooks on this computer').click();
	await panel.getByRole('button', { name: 'Allow local Python for all notebooks' }).click();

	const shown = await showNotebook('orbits.py', 'Orbits');
	expect(shown.isError).toBe(false);
	await expect(panel.frameLocator('iframe').getByText('Orbits are ellipses')).toBeVisible({
		timeout: 60_000
	});
	await expect(panel.getByRole('button', { name: 'Remove' })).toHaveCount(0);
	await page.screenshot({
		path: testInfo.outputPath('marimo-code-shown.png'),
		animations: 'disabled'
	});

	await writeFile(resolve(workspace, 'orbits.py'), NOTEBOOK('Orbits are ellipses, not circles'));
	await panel.getByRole('button', { name: 'Reload' }).click();
	await expect(panel.frameLocator('iframe').getByText('not circles')).toBeVisible({
		timeout: 60_000
	});

	await writeFile(resolve(workspace, 'orbits.py'), NOTEBOOK('Orbits').replace('mo.md', 'oops.md'));
	await panel.getByRole('button', { name: 'Reload' }).click();
	await expect(panel.getByText('Reload failed, showing the last working version.')).toBeVisible({
		timeout: 60_000
	});
	await expect(panel.frameLocator('iframe').getByText('not circles')).toBeVisible();
	await page.screenshot({
		path: testInfo.outputPath('marimo-code-reload-failed.png'),
		animations: 'disabled'
	});
});
