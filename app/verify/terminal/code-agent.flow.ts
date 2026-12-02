import { readFile, rm } from 'node:fs/promises';
import { resolve } from 'node:path';
import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/health.json', fakeFolderPicker: 'temp', fakeAgents: true });

type FakeAgentRecord = {
	argv: string[];
	conversation_id: string;
	token_in_environment: boolean;
	mcp_overrides: Record<string, unknown>;
};

test('code-agent', async ({ page, projectFolder, sidecarControl }) => {
	const record = async (agent: 'claude' | 'codex') =>
		JSON.parse(
			await readFile(resolve(projectFolder, `.fake-agent-${agent}.json`), 'utf8')
		) as FakeAgentRecord;
	const agentPane = (index: number) => page.locator('[data-terminal-pane]').nth(index);

	await page.goto('/');
	await page.getByTestId('sidebar-new-code').click();
	await page.getByTestId('choose-code-folder').click();
	await expect(page.getByTestId('code-tab').first()).toHaveText('Shell');

	await page.getByTestId('code-add-tab').click();
	await page.getByTestId('code-add-agent-claude').click();
	await expect(page.getByTestId('code-tab')).toHaveCount(2);
	const claude = agentPane(0);
	await expect(claude).toContainText('hook called');
	const first = await record('claude');
	expect(first.token_in_environment).toBe(true);
	expect(first.argv).toEqual([
		'--append-system-prompt-file',
		expect.stringMatching(/\/prompt\.md$/),
		'--mcp-config',
		expect.stringMatching(/\/mcp\.json$/),
		'--settings',
		expect.stringMatching(/\/settings\.json$/),
		'--allowedTools',
		'mcp__verstehen__*',
		'--session-id',
		first.conversation_id
	]);
	expect(first.argv.join(' ')).not.toMatch(/Bearer|token/i);
	await expect(page.getByTestId('code-pane-notice')).toHaveCount(0);
	await page.screenshot({
		path: test.info().outputPath('code-agent-claude.png'),
		animations: 'disabled'
	});

	await claude.click();
	await page.keyboard.type('crash');
	await page.keyboard.press('Enter');
	await expect(page.getByTestId('code-pane-exited')).toHaveText('Exited (3)');
	await page.reload();
	await expect(agentPane(0)).toContainText('hook called');
	const resumed = await record('claude');
	expect(resumed.argv.slice(-2)).toEqual(['--resume', first.conversation_id]);
	expect(resumed.conversation_id).toBe(first.conversation_id);
	await expect(page.getByTestId('code-pane-notice')).toHaveCount(0);
	await page.screenshot({
		path: test.info().outputPath('code-agent-resumed.png'),
		animations: 'disabled'
	});

	await agentPane(0).click();
	await page.keyboard.type('crash');
	await page.keyboard.press('Enter');
	await expect(page.getByTestId('code-pane-exited')).toHaveText('Exited (3)');
	await rm(resolve(projectFolder, '.fake-agent', `${first.conversation_id}.jsonl`));
	await page.reload();
	await expect(page.getByTestId('code-pane-notice')).toHaveText(
		'Previous conversation not found, started a new one'
	);
	await expect(agentPane(0)).toContainText('hook called');
	const fresh = await record('claude');
	expect(fresh.argv.slice(-2)).toEqual(['--session-id', fresh.conversation_id]);
	expect(fresh.conversation_id).not.toBe(first.conversation_id);
	await page.screenshot({
		path: test.info().outputPath('code-agent-notice.png'),
		animations: 'disabled'
	});
	await page.getByTestId('code-split-right').click();
	await expect(page.locator('[data-terminal-pane]')).toHaveCount(2);
	await agentPane(0).hover();
	await page.getByTestId('code-pane-notice-dismiss').click();
	await expect(page.getByTestId('code-pane-notice')).toHaveCount(0);
	await expect(page.locator('[data-terminal-pane]')).toHaveCount(2);

	await page.getByTestId('code-add-tab').click();
	await page.getByTestId('code-add-agent-codex').click();
	await expect(page.getByTestId('code-tab')).toHaveCount(3);
	await expect(agentPane(0)).toContainText('hook called');
	const codex = await record('codex');
	expect(codex.token_in_environment).toBe(true);
	expect(codex.argv.filter((argument) => argument === '-c')).toHaveLength(5);
	expect(codex.mcp_overrides).toMatchObject({
		'mcp_servers.verstehen.bearer_token_env_var': 'VERSTEHEN_CODE_TOKEN',
		'mcp_servers.verstehen.default_tools_approval_mode': 'approve'
	});
	await page.screenshot({
		path: test.info().outputPath('code-agent-codex.png'),
		animations: 'disabled'
	});

	await rm(resolve(projectFolder, '.fake-agent-codex.json'));
	const sessionUrl = page.url();
	await page.goto('about:blank');
	await sidecarControl.restart();
	await page.goto(sessionUrl);
	await expect(agentPane(0)).toContainText('hook called');
	const resumedCodex = await record('codex');
	expect(resumedCodex.argv[0]).toBe('resume');
	expect(resumedCodex.argv.at(-1)).toBe(codex.conversation_id);
	expect(resumedCodex.conversation_id).toBe(codex.conversation_id);
	await expect(page.getByTestId('code-pane-notice')).toHaveCount(0);
	await page.screenshot({
		path: test.info().outputPath('code-agent-codex-resumed.png'),
		animations: 'disabled'
	});
});
