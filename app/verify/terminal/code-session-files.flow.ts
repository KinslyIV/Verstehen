import { mkdir, writeFile } from 'node:fs/promises';
import { basename, resolve } from 'node:path';
import { test, expect } from '../fixtures';
import { dragSelect, fileTreeRow, openFilesTab, pdfTextSpan, writePdf } from '../files';
import { expectPrompt } from '../terminal';

test.use({
	script: 'verify/scripts/health.json',
	fakeFolderPicker: 'temp',
	fakeFilePicker: 'temp',
	viewport: { width: 1600, height: 900 }
});

test('code-session-files', async ({
	page,
	context,
	dataDirectory,
	projectFolder,
	pickedFile
}, testInfo) => {
	test.setTimeout(90_000);
	await context.grantPermissions(['clipboard-read', 'clipboard-write']);

	const workspace = resolve(dataDirectory, 'workspace');
	await mkdir(workspace);
	const shelfDocs = resolve(dataDirectory, 'shelf-docs');
	await mkdir(shelfDocs);
	await writeFile(resolve(shelfDocs, 'guide.md'), '# Guide\n\nInherited coding reference.\n');

	await writePdf(resolve(projectFolder, 'lecture.pdf'), [
		'Limits describe approach.',
		'Derivatives measure change.'
	]);
	await writeFile(
		resolve(projectFolder, 'notes.md'),
		'# Spec\n\nEuler identity: $e^{i\\pi} + 1 = 0$\n'
	);
	await mkdir(resolve(projectFolder, 'sub'));
	await writeFile(resolve(projectFolder, 'sub', 'extra.txt'), 'extra notes\n');
	await writeFile(pickedFile, '# Standalone\n\nA single attached file.\n');

	const created = await page.request.post('/api/code/sessions', { data: { folder: workspace } });
	expect(created.status()).toBe(200);
	const sessionId: string = (await created.json()).id;

	await page.goto(`/session/${sessionId}`);
	const panes = page.locator('[data-terminal-pane]');
	await expect(panes).toHaveCount(1);
	await expectPrompt(panes.first(), 'workspace');
	await panes.first().click();
	await page.keyboard.type("printf 'kept-%s\\n' output");
	await page.keyboard.press('Enter');
	await expect(panes.first()).toContainText('kept-output');
	await expect(page.getByRole('button', { name: 'Toggle right panel' })).toHaveAttribute(
		'aria-expanded',
		'false'
	);

	await openFilesTab(page);
	const panel = page.getByRole('complementary', { name: 'Files' });
	await expect(panel).toBeVisible();
	await expect(panel.getByRole('tab', { name: 'Files', exact: true })).toHaveAttribute(
		'aria-selected',
		'true'
	);
	for (const label of ['Plan', 'Jobs', 'Side chat', 'Activity'])
		await expect(panel.getByRole('tab', { name: label, exact: true })).toHaveCount(0);
	await expect(page.getByTestId('files-empty')).toContainText(
		'Attach a folder or file to read it here beside your terminals.'
	);

	await page.getByRole('button', { name: 'Attach folder', exact: true }).click();
	await expect(page.getByTestId('attached-item')).toHaveCount(1);
	await page.getByRole('button', { name: 'Attach to Files' }).click();
	await page.getByRole('menuitem', { name: 'Attach file…' }).click();
	await expect(page.getByTestId('attached-item')).toHaveCount(2);

	await fileTreeRow(page, 'notes.md').click();
	await expect(page.getByTestId('markdown-viewer').locator('.katex')).toBeVisible();
	await page.screenshot({
		path: testInfo.outputPath('code-files-markdown.png'),
		animations: 'disabled'
	});

	await fileTreeRow(page, 'lecture.pdf').click();
	const pdf = page.getByTestId('pdf-viewer');
	await expect(pdf).toBeVisible();
	await expect(pdf.locator('canvas').first()).toBeVisible();
	await expect(pdf.locator('.textLayer').first()).toContainText('Limits describe approach.');
	await expect(page.getByTestId('pdf-ask-page')).toHaveCount(0);
	for (const id of ['files-toolbar', 'pdf-toolbar'])
		expect((await page.getByTestId(id).boundingBox())!.height).toBe(33);
	await dragSelect(page, pdfTextSpan(page, 1, 'Limits describe approach.'));
	await expect(page.getByTestId('selection-toolbar')).toHaveCount(0);
	await page.screenshot({
		path: testInfo.outputPath('code-files-pdf.png'),
		animations: 'disabled'
	});

	// Select area needs no Drawing Pad here: the bar offers Copy alone.
	await page.getByTestId('pdf-area-toggle').click();
	const surface = (await page.getByTestId('pdf-area-surface').first().boundingBox())!;
	await page.mouse.move(surface.x + surface.width * 0.06, surface.y + surface.height * 0.17);
	await page.mouse.down();
	await page.mouse.move(surface.x + surface.width * 0.72, surface.y + surface.height * 0.34, {
		steps: 8
	});
	await page.mouse.up();
	const copy = page.getByTestId('pdf-area-copy');
	await expect(copy).toBeVisible();
	for (const id of ['pdf-area-ask', 'pdf-area-side-chat', 'send-to-pad'])
		await expect(page.getByTestId(id)).toHaveCount(0);
	await copy.click();
	await expect(copy).toHaveText('Copied');
	const types = await page.evaluate(async () => (await navigator.clipboard.read())[0].types);
	expect(types).toEqual(['image/png']);
	await page.screenshot({
		path: testInfo.outputPath('code-files-pdf-copy.png'),
		animations: 'disabled'
	});
	await page.keyboard.press('Escape');
	await page.keyboard.press('Escape');
	await expect(page.getByTestId('pdf-area-surface')).toHaveCount(0);

	await fileTreeRow(page, 'sub').click();
	await expect(fileTreeRow(page, 'extra.txt')).toBeVisible();
	await fileTreeRow(page, basename(projectFolder)).hover();
	await page.getByRole('button', { name: `More actions for ${basename(projectFolder)}` }).click();
	await page.getByRole('menuitem', { name: 'Copy path' }).click();
	expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(projectFolder);
	await fileTreeRow(page, 'extra.txt').hover();
	await page.getByRole('button', { name: 'More actions for extra.txt' }).click();
	await page.getByRole('menuitem', { name: 'Copy path' }).click();
	expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
		resolve(projectFolder, 'sub', 'extra.txt')
	);

	const folderResponse = await page.request.post('/api/graph/sources', {
		data: { action: 'create-folder', name: 'Shelf', parent_id: null }
	});
	const folderId: string = (await folderResponse.json()).created_folder_id;
	await page.request.post(`/api/files/folders/${folderId}/attachments`, {
		data: { paths: [shelfDocs] }
	});
	await page.request.post('/api/graph/sources', {
		data: { action: 'move', kind: 'source', id: sessionId, parent_id: folderId }
	});

	await page.reload();
	await expectPrompt(panes.first(), 'kept-output');
	await expect(page.getByTestId('files-panel')).toBeVisible();
	await expect(page.getByTestId('file-tabs').getByRole('tab')).toHaveText([
		'notes.md',
		'lecture.pdf'
	]);
	await expect(page.getByTestId('inherited-group')).toHaveText('From Shelf');
	await expect(fileTreeRow(page, basename(shelfDocs))).toBeVisible();
	await fileTreeRow(page, basename(shelfDocs)).hover();
	await page.getByRole('button', { name: `More actions for ${basename(shelfDocs)}` }).click();
	await expect(page.getByRole('menuitem', { name: 'Detach' })).toHaveCount(0);
	await page.getByRole('menuitem', { name: 'Copy path' }).click();
	expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(shelfDocs);
});
