import { mkdir, readFile, unlink, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { test, expect } from '../fixtures';

test.use({
	script: 'verify/scripts/health.json',
	fakeAgents: true,
	isolatedAgentHome: true,
	contextOptions: { permissions: ['clipboard-read', 'clipboard-write'] }
});

test('external agents settings', async ({ page, dataDirectory }) => {
	await page.goto('/settings');
	await page.getByRole('button', { name: 'External Agents', exact: true }).click();
	await expect(page.getByRole('heading', { name: 'External Agents' })).toBeVisible();
	await expect(page.getByText('When you turn on teaching', { exact: false })).toContainText(
		'including earlier messages'
	);
	await expect(
		page.getByText('Codex may ask you to review and trust', { exact: false })
	).toBeVisible();
	await expect(page.getByRole('group', { name: 'pi', exact: true })).toBeVisible();
	await expect(page.getByRole('group', { name: 'Oh My Pi', exact: true })).toBeVisible();

	const claude = page.getByRole('group', { name: 'Claude Code', exact: true });
	await expect(claude.getByRole('status')).toHaveText('Disabled');
	await claude.getByRole('button', { name: 'Enable', exact: true }).click();
	await expect(claude.getByRole('status')).toHaveText('Enabled');
	await page.reload();
	await expect(claude.getByRole('status')).toHaveText('Enabled');
	const refresh = page.getByRole('button', { name: 'Refresh', exact: true });
	await unlink(resolve(dataDirectory, 'agent-home/.claude/skills/verstehen/SKILL.md'));
	await refresh.click();
	await expect(claude.getByRole('status')).toHaveText('Needs repair');
	await claude.getByRole('button', { name: 'Repair', exact: true }).click();
	await expect(claude.getByRole('status')).toHaveText('Enabled');
	await claude.getByRole('button', { name: 'Disable', exact: true }).click();
	await expect(claude.getByRole('status')).toHaveText('Disabled');

	const codexHome = resolve(dataDirectory, 'agent-home/.codex');
	await mkdir(codexHome, { recursive: true });
	const codexConfig = resolve(codexHome, 'config.toml');
	const personalConfig = '[mcp_servers.verstehen_external]\ncommand = "personal-command"\n';
	await writeFile(codexConfig, personalConfig);
	await refresh.click();
	const codex = page.getByRole('group', { name: 'Codex', exact: true });
	await expect(codex.getByRole('status')).toHaveText('Configuration conflict');
	expect(await readFile(codexConfig, 'utf8')).toBe(personalConfig);

	await page.getByRole('button', { name: 'Copy MCP config' }).click();
	await expect(page.getByText('Copied MCP config.')).toBeVisible();
	expect(JSON.parse(await page.evaluate(() => navigator.clipboard.readText()))).toEqual({
		mcpServers: {
			verstehen: {
				command: expect.stringMatching(/\/verstehen$/),
				args: ['mcp'],
				env: { VERSTEHEN_DATA_DIR: dataDirectory }
			}
		}
	});
});
