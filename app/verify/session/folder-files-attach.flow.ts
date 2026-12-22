import { writeFile } from 'node:fs/promises';
import { basename, resolve } from 'node:path';
import { test, expect } from '../fixtures';
import { createSession } from '../compaction';
import { fileTreeRow, openFilesTab } from '../files';

test.use({
	script: 'verify/scripts/health.json',
	fakeFolderPicker: 'temp',
	fakeFilePicker: 'temp',
	viewport: { width: 1600, height: 900 }
});

test('folder-files-attach', async ({ page, context, request, projectFolder }, testInfo) => {
	await context.grantPermissions(['clipboard-read', 'clipboard-write']);
	await writeFile(resolve(projectFolder, 'notes.md'), '# Shelf notes\n\nShared by the folder.\n');
	const created = await request.post('/api/graph/sources', {
		data: { action: 'create-folder', name: 'Shelf', parent_id: null }
	});
	const folderId: string = (await created.json()).created_folder_id;
	const sessionId = await createSession(request, 'Inside the shelf');
	await request.post('/api/graph/sources', {
		data: { action: 'move', kind: 'source', id: sessionId, parent_id: folderId }
	});

	await page.goto(`/session/${sessionId}`);
	await page.getByTestId(`sidebar-folder-${folderId}`).click({ button: 'right' });
	await page.getByRole('menuitem', { name: 'Files…' }).click();
	const dialog = page.getByTestId('folder-files-dialog');
	await expect(dialog).toContainText('Sessions in this folder and its subfolders can read these.');
	await dialog.getByRole('button', { name: '+ Folder' }).click();
	await expect(dialog.getByTestId('folder-file-item')).toHaveCount(1);
	await dialog.getByRole('button', { name: `Copy path of ${basename(projectFolder)}` }).click();
	expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(projectFolder);
	await page.screenshot({ path: testInfo.outputPath('dialog.png'), animations: 'disabled' });
	await page.keyboard.press('Escape');
	await expect(dialog).toHaveCount(0);

	await openFilesTab(page);
	await expect(page.getByTestId('inherited-group')).toHaveText('From Shelf');
	await fileTreeRow(page, basename(projectFolder)).hover();
	await page.getByRole('button', { name: `More actions for ${basename(projectFolder)}` }).click();
	await expect(page.getByRole('menuitem', { name: 'Detach' })).toHaveCount(0);
	await page.keyboard.press('Escape');
	await fileTreeRow(page, basename(projectFolder)).click();
	await fileTreeRow(page, 'notes.md').click();
	await expect(page.getByTestId('markdown-viewer')).toContainText('Shared by the folder.');
	await page.screenshot({ path: testInfo.outputPath('panel.png'), animations: 'disabled' });
});
