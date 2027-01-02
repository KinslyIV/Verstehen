import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/health.json', expectedStatuses: [503] });

test('custom-endpoint', async ({ page }) => {
	const fixture = fileURLToPath(
		new URL('../../../backend/tests/fixtures/fake_openai/fake_openai.py', import.meta.url)
	);
	const script = fileURLToPath(new URL('../scripts/custom-endpoint.json', import.meta.url));
	const server = spawn('python3', [fixture, script], { stdio: ['ignore', 'pipe', 'inherit'] });
	const stopped = once(server, 'exit');
	const lines = createInterface({ input: server.stdout });
	try {
		const address = await Promise.race([
			once(lines, 'line').then(([line]) => String(line)),
			stopped.then(() => {
				throw new Error('Fake endpoint exited before printing its address');
			})
		]);
		await page.goto('/settings');
		const accounts = page.getByRole('button', { name: 'Accounts', exact: true });
		await accounts.click();
		const section = page.getByRole('region', { name: 'Custom endpoints' });
		await section.getByRole('button', { name: 'Add endpoint' }).click();
		const form = section.getByRole('form', { name: 'Add endpoint' });
		await form.getByLabel('Name', { exact: true }).fill('Local classroom');
		await form.getByLabel('Address').fill(address);
		await form.getByLabel('API key (optional)').fill('fake-key');
		await form.screenshot({ path: test.info().outputPath('endpoint-form.png') });
		await form.getByRole('button', { name: 'Save endpoint' }).click();
		const endpoint = section.getByRole('article', { name: 'Local classroom' });
		await endpoint.getByRole('button', { name: 'local-small', exact: true }).click();
		await expect(endpoint.getByText('Context size 32,768 (reported)')).toBeVisible();
		await endpoint.getByRole('button', { name: 'local-teacher', exact: true }).click();
		await expect(endpoint.getByText('Context size unknown, using 8,192')).toBeVisible();
		await endpoint.getByRole('spinbutton', { name: 'Context correction' }).fill('120000');
		await endpoint.getByRole('button', { name: 'Save context' }).click();
		await expect(endpoint.getByText('Context size 120,000 (set by you)')).toBeVisible();
		await section.screenshot({ path: test.info().outputPath('endpoint-section.png') });

		const small = endpoint.getByRole('checkbox', { name: 'Enable local-small' });
		const models = page.getByRole('button', { name: 'Models', exact: true });
		const choose = page.getByRole('button', { name: 'Choose Main model' });
		const menu = page.getByRole('group', { name: 'Model menu' });
		await small.click();
		await expect(small).not.toBeChecked();
		await expect(small).toBeEnabled();
		await models.click();
		await choose.click();
		await expect(menu.getByRole('button', { name: 'local-teacher', exact: true })).toBeVisible();
		await expect(menu.getByRole('button', { name: 'local-small', exact: true })).toHaveCount(0);
		await accounts.click();
		await small.click();
		await expect(small).toBeChecked();
		await expect(small).toBeEnabled();
		await models.click();
		await choose.click();
		await expect(menu.getByRole('button', { name: 'local-small', exact: true })).toBeVisible();
		await expect(menu.getByText('Local classroom')).toBeVisible();
		await menu.screenshot({ path: test.info().outputPath('endpoint-model-menu.png') });
		await menu.getByRole('button', { name: 'local-teacher', exact: true }).click();
		await expect(page.getByRole('button', { name: 'Choose Main model' })).toContainText(
			'local-teacher'
		);

		await page.goto('/');
		const composer = page.getByRole('textbox', { name: 'What do you want to learn?' });
		await composer.fill('Where does slope come from?');
		await page.getByRole('button', { name: 'Send', exact: true }).click();
		await expect(page.getByText('What is the slope of a horizontal line?')).toBeVisible();
		await expect(page.getByText('Zero', { exact: true })).toBeVisible();
		await page.screenshot({
			path: test.info().outputPath('endpoint-lesson.png'),
			animations: 'disabled'
		});
		await page.reload();
		await expect(page.getByText('What is the slope of a horizontal line?')).toBeVisible();

		await page.goto('/settings');
		await accounts.click();
		await endpoint.getByRole('button', { name: 'local-teacher', exact: true }).click();
		await expect(endpoint.getByText('Context size 120,000 (set by you)')).toBeVisible();
		await endpoint.getByRole('button', { name: 'Edit', exact: true }).click();
		const editor = section.getByRole('form', { name: 'Edit endpoint' });
		await expect(editor.getByLabel('API key (optional)')).toHaveValue('');
		await editor.getByLabel('Name', { exact: true }).fill('Updated classroom');
		await editor.getByRole('button', { name: 'Save endpoint' }).click();
		const updated = section.getByRole('article', { name: 'Updated classroom' });
		await expect(updated.getByText('Context size 120,000 (set by you)')).toBeVisible();
		await updated.getByRole('button', { name: 'Remove', exact: true }).click();
		await expect(updated).toHaveCount(0);

		await page.goto('/');
		await composer.fill('Keep this draft');
		await page.getByRole('button', { name: 'Send', exact: true }).click();
		await expect(
			page.getByText('The selected account was removed or is unavailable.')
		).toBeVisible();
		await expect(composer).toHaveText('Keep this draft');
	} finally {
		lines.close();
		server.kill();
		await stopped;
	}
});
