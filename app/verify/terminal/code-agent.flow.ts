import { readFile, rm } from 'node:fs/promises';
import { basename, resolve } from 'node:path';
import { test, expect } from '../fixtures';
import { scriptExtractors, setGraphSettings } from '../graph';

test.use({ script: 'verify/scripts/code-agent.json', fakeFolderPicker: 'temp', fakeAgents: true });

type FakeAgentRecord = {
	argv: string[];
	conversation_id: string;
	token_in_environment: boolean;
	mcp_overrides: Record<string, unknown>;
	pi_mcp: Record<string, unknown> | null;
};

test('code-agent', async ({ page, request, projectFolder, sidecarControl }) => {
	const record = async (agent: 'claude' | 'codex' | 'pi') =>
		JSON.parse(
			await readFile(resolve(projectFolder, `.fake-agent-${agent}.json`), 'utf8')
		) as FakeAgentRecord;
	const agentPane = (index: number) => page.locator('[data-terminal-pane]').nth(index);

	await scriptExtractors(request);
	await setGraphSettings(request, { extraction_chunk_tokens: 500 });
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

	// The top bar's ring counts the conversation's prose; tool calls and results are not in it.
	const ring = page.getByTestId('coverage-ring');
	await expect(ring).toHaveAttribute('data-fill', /^0\.[1-9]/);
	await ring.click();
	const popover = page.getByTestId('coverage-ring-popover');
	await expect(popover).toContainText('0 / 2');
	await page.screenshot({
		path: test.info().outputPath('code-agent-ring.png'),
		animations: 'disabled'
	});
	await popover.getByTestId('coverage-extract').click();
	await expect(popover.getByTestId('coverage-extract')).toHaveText('Running');
	await expect(ring).toHaveAttribute('data-fill', '0.00', { timeout: 30_000 });
	await expect(popover).toContainText('2 / 2');
	await page.screenshot({
		path: test.info().outputPath('code-agent-extracted.png'),
		animations: 'disabled'
	});
	await page.keyboard.press('Escape');
	const graph = await (await request.get('/api/graph')).json();
	expect(graph.propositions.map((node: { name: string }) => node.name)).toEqual([
		'Generators are lazy'
	]);
	expect(Object.values(graph.sessions)).toEqual([`Code · ${basename(projectFolder)}`]);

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
	await expect(page.getByTestId('code-split-right-agent-shell')).toBeVisible();
	await expect(page.getByTestId('code-split-right-agent-claude')).toBeVisible();
	await expect(page.getByTestId('code-split-right-agent-codex')).toBeVisible();
	await expect(page.getByTestId('code-split-right-agent-pi')).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('code-agent-split-picker.png'),
		animations: 'disabled'
	});
	await page.getByTestId('code-split-right-agent-claude').click();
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

	await page.getByTestId('code-add-tab').click();
	await page.getByTestId('code-add-agent-pi').click();
	await expect(page.getByTestId('code-tab')).toHaveCount(4);
	await expect(page.getByTestId('code-tab').last()).toHaveText('Pi');
	await expect(agentPane(0)).toContainText('hook called');
	const pi = await record('pi');
	expect(pi.token_in_environment).toBe(true);
	expect(pi.argv).toEqual([
		'-e',
		expect.stringMatching(/\/verstehen\.ts$/),
		'--append-system-prompt',
		expect.stringMatching(/\/prompt\.md$/),
		'--session-id',
		pi.conversation_id
	]);
	expect(pi.pi_mcp).toEqual({
		name: 'verstehen',
		url: expect.stringMatching(/^http:\/\/127\.0\.0\.1:\d+\/api\/code\/mcp$/),
		headers: { Authorization: 'pane token' },
		exposure: 'direct'
	});
	await page.screenshot({
		path: test.info().outputPath('code-agent-pi.png'),
		animations: 'disabled'
	});

	await agentPane(0).click();
	await page.keyboard.type('crash');
	await page.keyboard.press('Enter');
	await expect(page.getByTestId('code-pane-exited')).toHaveText('Exited (3)');
	await page.reload();
	await expect(agentPane(0)).toContainText('hook called');
	const resumedPi = await record('pi');
	expect(resumedPi.argv.slice(-2)).toEqual([
		'--session',
		resolve(projectFolder, '.fake-agent', `${pi.conversation_id}.jsonl`)
	]);
	expect(resumedPi.conversation_id).toBe(pi.conversation_id);
	await expect(page.getByTestId('code-pane-notice')).toHaveCount(0);
	await page.screenshot({
		path: test.info().outputPath('code-agent-pi-resumed.png'),
		animations: 'disabled'
	});

	// The pi conversation's prose joins the ring and is extracted like the others.
	await ring.click();
	await expect(popover).toContainText('6 / 8');
	await popover.getByTestId('coverage-extract').click();
	await expect(ring).toHaveAttribute('data-fill', '0.00', { timeout: 30_000 });
	await expect(popover).toContainText('8 / 8');
	await page.screenshot({
		path: test.info().outputPath('code-agent-pi-extracted.png'),
		animations: 'disabled'
	});
	await page.keyboard.press('Escape');

	// The sidebar menu reports the same coverage, and deleting the session offers the graph choice.
	await page.getByTestId('session-list').getByRole('link').first().click({ button: 'right' });
	await expect(page.getByTestId('ctx-coverage')).toContainText('fully extracted');
	await page.screenshot({
		path: test.info().outputPath('code-agent-menu.png'),
		animations: 'disabled'
	});
	await page.getByRole('menuitem', { name: 'Delete' }).click();
	const dialog = page.getByTestId('delete-session-dialog');
	await expect(dialog).toContainText('project folder');
	await dialog.getByRole('checkbox').check();
	await page.screenshot({
		path: test.info().outputPath('code-agent-delete.png'),
		animations: 'disabled'
	});
	await dialog.getByTestId('delete-confirm').click();
	await expect(dialog).toBeHidden();
	await expect
		.poll(async () => (await (await request.get('/api/graph')).json()).propositions)
		.toEqual([]);
});
