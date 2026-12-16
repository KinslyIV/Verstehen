import { writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { test, expect, codexLoginFile } from '../fixtures';
import { openJobsTab, seedTeaching } from '../jobs';
import { selectOption } from '../questions';
import { sendLessonMessage } from '../teaching';

test.use({
	script: 'verify/scripts/health.json',
	fakeCodex: 'verify/scripts/codex-lessons.json'
});

test('codex-lessons', async ({ page, request, dataDirectory, appendEntries }, testInfo) => {
	const screenshot = (name: string) =>
		page.screenshot({ path: testInfo.outputPath(`${name}.png`), animations: 'disabled' });

	// Device-code sign-in: cancel, start again, and resume the pending sign-in after a reload.
	await page.goto('/settings');
	await page.getByRole('button', { name: 'Accounts', exact: true }).click();
	const account = page.getByRole('region', { name: 'Codex account' });
	await expect(account.getByText('Needs sign-in', { exact: true })).toBeVisible();
	await account.getByRole('button', { name: 'Sign in', exact: true }).click();
	const code = account.getByTestId('codex-user-code');
	await expect(code).toHaveText('FAKE-CODE');
	await account.getByRole('button', { name: 'Cancel' }).click();
	await expect(code).toHaveCount(0);
	await account.getByRole('button', { name: 'Sign in', exact: true }).click();
	await expect(code).toBeVisible();
	await page.reload();
	await page.getByRole('button', { name: 'Accounts', exact: true }).click();
	await expect(code).toHaveText('FAKE-CODE');
	await expect(
		account.getByRole('link', { name: 'https://auth.openai.com/codex/device' })
	).toBeVisible();
	await account.scrollIntoViewIfNeeded();
	await screenshot('accounts-device-code');
	await writeFile(resolve(dataDirectory, codexLoginFile), '');
	await expect(account.getByText('Connected', { exact: true })).toBeVisible();
	await expect(code).toHaveCount(0);
	await expect(account.getByRole('button', { name: 'Sign out' })).toBeVisible();
	await expect(account.getByRole('switch', { name: 'Allow background use' })).toBeChecked();
	await screenshot('accounts-signed-in');

	// The new models serve every slot; Vision lists only the ones that take images.
	await page.getByRole('button', { name: 'Models', exact: true }).click();
	const menu = page.getByLabel('Model menu');
	for (const [slot, key] of [
		['Main', 'strong'],
		['Cheap', 'cheap'],
		['Vision', 'vision']
	]) {
		await page.getByRole('button', { name: `Choose ${slot} model` }).click();
		await menu.getByRole('button', { name: 'Codex', exact: true }).click();
		await expect(menu.getByRole('button', { name: 'GPT Fake Text', exact: true })).toHaveCount(
			slot === 'Vision' ? 0 : 1
		);
		await menu.getByRole('button', { name: 'GPT Fake', exact: true }).click();
		if (slot === 'Main') {
			await screenshot('model-menu');
			await menu.getByRole('button', { name: 'Set as default' }).click();
		}
		await expect
			.poll(async () => (await (await request.get('/api/settings')).json()).models[key].account)
			.toBe('codex');
		await page.keyboard.press('Escape');
		await expect(menu).toHaveCount(0);
	}
	await screenshot('model-slots');

	// A question holds the Codex turn open; the answer continues it.
	await page.goto('/session/new?mode=teach');
	await expect(page.getByRole('button', { name: 'Choose model', exact: true })).toHaveText(
		/GPT Fake/
	);
	await sendLessonMessage(page, 'Teach me about the planets');
	const dock = page.getByTestId('question-dock');
	await expect(dock).toContainText('Which planet is closest to the Sun?');
	await expect(page.getByRole('button', { name: 'Stop', exact: true })).toHaveCount(0);
	await screenshot('lesson-question');
	await selectOption(page, 'Mercury');
	await dock.getByRole('button', { name: 'Submit answer' }).click();
	await expect(
		page.getByTestId('answered-card').getByText('correct', { exact: true })
	).toBeVisible();
	await expect(page.getByText('so it also has the shortest year.', { exact: false })).toBeVisible();
	await expect(page.getByRole('link', { name: 'Planets near the Sun' })).toBeVisible();
	await expect(page.getByTestId('stats-cost')).toHaveText('Codex');
	await screenshot('lesson-continued');

	// A Research job runs on Codex with its own web search.
	const id = await seedTeaching(request, appendEntries, 'Secant slopes');
	await page.goto(`/session/${id}`);
	await openJobsTab(page);
	await sendLessonMessage(page, 'Explain secant slopes');
	await expect(page.getByTestId('dispatch-card')).toBeVisible();
	const row = page.getByTestId('job-row');
	await expect(row.getByTestId('job-cost')).toHaveText('Codex');
	await expect(page.getByTestId('research-complete-badge')).toContainText('1 source', {
		timeout: 15_000
	});
	await expect(row).toContainText('Finished');
	await expect(page.getByText('The brief agrees', { exact: false })).toBeVisible();
	await screenshot('research-finished');
});
