import { test, expect } from '../fixtures';
import { createSession } from '../compaction';

test.use({ script: 'verify/scripts/health.json', viewport: { width: 1600, height: 900 } });

test('folder-instructions', async ({ page, request }, testInfo) => {
	const created = await request.post('/api/graph/sources', {
		data: { action: 'create-folder', name: 'Physics', parent_id: null }
	});
	const folderId: string = (await created.json()).created_folder_id;
	const sessionId = await createSession(request, 'Inside physics');
	await request.post('/api/graph/sources', {
		data: { action: 'move', kind: 'source', id: sessionId, parent_id: folderId }
	});
	const saved = async () => {
		const sources = await (await request.get('/api/graph/sources')).json();
		return sources.organization.folders.find(
			(folder: { name: string }) => folder.name === 'Physics'
		)?.instructions;
	};

	// The folder menu opens an empty instructions editor; saving stores the text on the folder.
	await page.goto(`/session/${sessionId}`);
	await page.getByTestId(`sidebar-folder-${folderId}`).click({ button: 'right' });
	await page.getByRole('menuitem', { name: 'Instructions…' }).click();
	const dialog = page.getByTestId('folder-instructions-dialog');
	await expect(dialog).toContainText("A subfolder's instructions take precedence.");
	await expect(dialog.getByTestId('folder-instructions-save')).toBeDisabled();
	await dialog.getByTestId('folder-instructions-text').fill('Use **SI units** throughout.');
	await expect(dialog).toContainText('Markdown · 28 / 10,000');
	await page.screenshot({ path: testInfo.outputPath('dialog.png'), animations: 'disabled' });
	await dialog.getByTestId('folder-instructions-save').click();
	await expect(dialog).toHaveCount(0);
	await expect.poll(saved).toBe('Use **SI units** throughout.');

	// Reopening shows the saved text, and clearing it removes the instructions.
	await page.getByTestId(`sidebar-folder-${folderId}`).click({ button: 'right' });
	await page.getByRole('menuitem', { name: 'Instructions…' }).click();
	await expect(dialog.getByTestId('folder-instructions-text')).toHaveValue(
		'Use **SI units** throughout.'
	);
	await dialog.getByTestId('folder-instructions-text').fill('');
	await dialog.getByTestId('folder-instructions-save').click();
	await expect(dialog).toHaveCount(0);
	await expect.poll(saved).toBeUndefined();
});
