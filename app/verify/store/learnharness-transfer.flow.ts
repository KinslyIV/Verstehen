import { cp, mkdir, mkdtemp, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test, expect, learnHarnessFixture } from '../fixtures';

test.use({ script: 'verify/scripts/health.json' });

test('learnharness-transfer', async ({ page, request }) => {
	const folder = await mkdtemp(join(tmpdir(), 'learnharness-transfer-'));
	try {
		await cp(learnHarnessFixture, folder, { recursive: true });
		for (const name of await readdir(join(folder, 'jobs'))) {
			const path = join(folder, 'jobs', name);
			const job = JSON.parse(await readFile(path, 'utf8'));
			if (job.status === 'running') {
				job.status = 'error';
				job.error = 'Stopped before transfer';
				await writeFile(path, JSON.stringify(job));
			}
		}
		const note = join(folder, 'core-plugin-data', 'session-notes', 'chat_fx_teach.md');
		await mkdir(dirname(note), { recursive: true });
		await writeFile(note, 'Rise over run');
		await page.goto('/settings?section=learnharness');
		await page.getByLabel('LearnHarness data folder').fill(folder);
		await page.getByRole('button', { name: 'Preview import', exact: true }).click();
		await expect(page.getByTestId('transfer-preview')).toContainText('Slopes');
		await expect(page.getByLabel('Knowledge graph and folders', { exact: false })).toBeChecked();
		await expect(page.getByRole('checkbox', { name: /^Notes/ })).not.toBeChecked();
		await expect(page.getByLabel('Include Slopes', { exact: true })).toBeChecked();
		await page.screenshot({
			path: test.info().outputPath('import-preview.png'),
			animations: 'disabled'
		});
		await page.getByRole('button', { name: 'Apply selected', exact: true }).click();
		await page.getByRole('button', { name: 'Confirm import', exact: true }).click();
		await expect(page.getByRole('status')).toContainText('Transfer complete: 2 sessions.');
		await expect(page.getByRole('status')).toContainText('Backup:');
		await expect(page.getByRole('status')).toContainText('2 added');
		await page.getByRole('button', { name: 'Preview import', exact: true }).click();
		await expect(page.getByTestId('transfer-preview')).toContainText('Up to date');
		await page.getByRole('checkbox', { name: /^Notes/ }).check();
		await page.getByRole('button', { name: 'Apply selected', exact: true }).click();
		await page.getByRole('button', { name: 'Confirm import', exact: true }).click();
		await expect(page.getByRole('status')).toContainText('Transfer complete: 0 sessions.');
		await expect(page.getByRole('status')).toContainText('2 unchanged');
		const sessions = await (await request.get('/api/sessions')).json();
		expect(sessions.sessions).toHaveLength(2);
		await writeFile(note, 'Rewritten in LearnHarness');
		const path = join(folder, 'chats', 'chat_fx_teach.json');
		const fork = JSON.parse(await readFile(path, 'utf8'));
		fork.messages.push({
			id: 'lh-fork',
			role: 'user',
			content: 'A later LearnHarness branch',
			timestamp: Date.now()
		});
		await writeFile(path, JSON.stringify(fork));
		await page.getByRole('button', { name: 'Export', exact: true }).click();
		await page.getByRole('button', { name: 'Preview export', exact: true }).click();
		const action = page.getByRole('combobox', { name: 'Action for Slopes' });
		await expect(action).toHaveText(/Skip: LearnHarness is ahead|Create a copy/);
		await expect(page.getByRole('checkbox', { name: /^Notes/ })).not.toBeChecked();
		await action.click();
		await page.getByRole('option', { name: /Overwrite .*chat_fx_teach/ }).click();
		await expect(action).toHaveText(/Overwrite .*chat_fx_teach/);
		const noteWarning = page.getByText('LearnHarness note differs; its text will be kept.');
		await expect(noteWarning).toBeHidden();
		await page.getByRole('checkbox', { name: /^Notes/ }).check();
		await expect(noteWarning).toBeVisible();
		await page.screenshot({
			path: test.info().outputPath('export-overwrite.png'),
			animations: 'disabled'
		});
		await page.getByRole('button', { name: 'Apply selected', exact: true }).click();
		await expect(page.getByRole('group', { name: 'Confirm transfer' })).toContainText(
			'1 destination sessions will be overwritten'
		);
		await page.getByRole('button', { name: 'Confirm export', exact: true }).click();
		await expect(page.getByRole('status')).toContainText('Transfer complete: 1 session.');
		await expect(page.getByRole('status')).toContainText('1 overwritten');
		const saved = JSON.parse(await readFile(path, 'utf8'));
		expect(saved.messages.some((message: { id: string }) => message.id === 'lh-fork')).toBe(false);
		expect(await readFile(note, 'utf8')).toBe('Rewritten in LearnHarness');
		await page.screenshot({
			path: test.info().outputPath('export-result.png'),
			animations: 'disabled'
		});
		await page.goto('/session/chat_fx_teach');
		await expect(page.getByTestId('answered-card')).toContainText('What is the slope of y = 2x?');
		await page.screenshot({
			path: test.info().outputPath('imported-session.png'),
			animations: 'disabled'
		});
	} finally {
		await rm(folder, { recursive: true, force: true });
	}
});
