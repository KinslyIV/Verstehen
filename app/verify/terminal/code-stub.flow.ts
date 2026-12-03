import { execFile } from 'node:child_process';
import { resolve } from 'node:path';
import { promisify } from 'node:util';
import { test, expect } from '../fixtures';

const run = promisify(execFile);
test.use({ script: 'none', expectedStatuses: [409] });

test('code-stub', async ({ page, dataDirectory, projectFolder }) => {
	const created = await page.request.post('/api/code/sessions', {
		data: { folder: projectFolder }
	});
	expect(created.ok()).toBe(true);
	const id: string = (await created.json()).id;

	await run(
		resolve('../backend/.venv/bin/python'),
		[
			'-c',
			'import sqlite3, sys; db = sqlite3.connect(sys.argv[1]); db.execute("DELETE FROM code_sessions WHERE session_id = ?", (sys.argv[2],)); db.commit()',
			resolve(dataDirectory, 'verstehen.db'),
			id
		],
		{ env: { ...process.env, VERSTEHEN_DATA_DIR: dataDirectory } }
	);

	await page.goto(`/session/${id}`);
	await expect(page.getByTestId('code-open-on-laptop')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Retry' })).toHaveCount(0);
	await expect(page.locator('[data-terminal-pane]')).toHaveCount(0);
	await page.screenshot({ path: test.info().outputPath('code-stub.png'), animations: 'disabled' });
});
