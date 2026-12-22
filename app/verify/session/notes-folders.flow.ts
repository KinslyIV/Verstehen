import { mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { createSession } from '../compaction';
import { openFilesTab, writePng } from '../files';

test.use({
	script: 'verify/scripts/health.json',
	fakeFolderPicker: 'temp',
	viewport: { width: 1400, height: 860 }
});

const notesTree = (page: Page) => page.getByTestId('notes-tree');
const treeRow = (page: Page, name: string) =>
	notesTree(page).getByRole('button', { name, exact: true });

async function openNotesTab(page: Page): Promise<void> {
	await openFilesTab(page);
	await page.getByRole('tab', { name: 'Notes' }).click();
	await expect(page.getByTestId('notes-panel')).toBeVisible();
}

test('notes-folders', async ({ page, request, dataDirectory, projectFolder }, testInfo) => {
	test.setTimeout(90_000);
	const collection = resolve(dataDirectory, 'notes');
	await mkdir(resolve(collection, 'algebra', 'groups.assets'), { recursive: true });
	await writeFile(
		resolve(collection, 'algebra', 'groups.md'),
		'# Groups\n\n![](groups.assets/a.png)\n'
	);
	await writePng(resolve(collection, 'algebra', 'groups.assets', 'a.png'));
	await writeFile(resolve(collection, 'inbox.md'), '# Inbox\n');
	await writeFile(resolve(collection, 'scan.pdf'), '%PDF-1.4\n');
	const sessionId = await createSession(request, 'Notes folders');

	await page.goto(`/session/${sessionId}`);
	await openNotesTab(page);
	await expect(treeRow(page, 'My notes')).toBeVisible();
	await expect(treeRow(page, 'inbox.md')).toBeVisible();
	await expect(treeRow(page, 'scan.pdf')).toHaveCount(0);
	await treeRow(page, 'algebra').click();
	await treeRow(page, 'groups.md').click();
	await expect(page.getByRole('tab', { name: 'groups.md', selected: true })).toBeVisible();

	await treeRow(page, 'algebra').hover();
	await notesTree(page).getByRole('button', { name: 'More actions for algebra' }).click();
	await page.getByRole('menuitem', { name: 'New folder here' }).click();
	await expect(page.getByTestId('new-entry-input')).toBeFocused();
	await page.keyboard.type('rings');
	await page.keyboard.press('Enter');
	await expect(treeRow(page, 'rings')).toBeVisible();
	await treeRow(page, 'rings').hover();
	await notesTree(page).getByRole('button', { name: 'More actions for rings' }).click();
	await page.getByRole('menuitem', { name: 'New note here' }).click();
	await expect(page.getByTestId('new-entry-input')).toBeFocused();
	await page.keyboard.type('ideals');
	await page.keyboard.press('Enter');
	await expect(page.getByRole('tab', { name: 'ideals.md', selected: true })).toBeVisible();
	expect(await readFile(resolve(collection, 'algebra', 'rings', 'ideals.md'), 'utf8')).toBe('');
	await page.getByTestId('note-editor').locator('.ProseMirror').click();
	await page.keyboard.type('Ideals absorb multiplication');
	await expect(page.getByTestId('note-save-status')).toHaveText('Saved');
	await page.screenshot({ path: testInfo.outputPath('notes-tree.png'), animations: 'disabled' });
	await page.evaluate(() => document.documentElement.classList.remove('dark'));
	await notesTree(page).getByRole('button', { name: 'algebra', exact: true }).hover();
	await page.screenshot({
		path: testInfo.outputPath('notes-tree-light.png'),
		animations: 'disabled'
	});
	await page.evaluate(() => document.documentElement.classList.add('dark'));

	const editor = page.getByTestId('note-editor');
	await editor.locator('.ProseMirror').click();
	await page.keyboard.press('End');
	await page.keyboard.type(' on both sides');
	const dialog = page.getByTestId('settings-dialog');
	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	await dialog.getByRole('button', { name: 'Notes', exact: true }).click();
	await dialog.getByRole('button', { name: 'Use existing folder' }).click();
	await expect(dialog.getByTestId('notes-folder-status')).toHaveText(
		`Notes are now kept in ${projectFolder}.`
	);
	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();
	await expect(page.getByRole('tab', { name: 'ideals.md', selected: true })).toBeVisible();
	await expect(page.getByRole('tab', { name: 'groups.md' })).toBeVisible();
	await expect(editor).toContainText('Ideals absorb multiplication on both sides');
	await expect(treeRow(page, 'algebra')).toHaveCount(0);
	await expect(treeRow(page, 'inbox.md')).toHaveCount(0);
	await expect(page.getByTestId('note-save-status')).toHaveText('Saved');
	expect(await readFile(resolve(collection, 'algebra', 'rings', 'ideals.md'), 'utf8')).toContain(
		'on both sides'
	);
	await page.screenshot({
		path: testInfo.outputPath('notes-tabs-after-switch.png'),
		animations: 'disabled'
	});
	const restored = await page.request.post('/api/files/notes/collection/use', {
		data: { path: collection }
	});
	expect(restored.ok()).toBe(true);

	await page.goto('/settings?section=notes');
	await expect(page.getByTestId('notes-folder-path')).toHaveText(`${collection} (default)`);
	await page.getByRole('button', { name: 'Move existing notes' }).click();
	const confirmation = page.getByTestId('notes-move-confirm');
	await expect(confirmation).toContainText('including unrelated files');
	await expect(confirmation).toContainText('The original folder will be removed');
	await expect(confirmation.locator('dd')).toHaveText([collection, projectFolder]);
	await page.screenshot({
		path: testInfo.outputPath('settings-notes-move.png'),
		animations: 'disabled'
	});
	await page.getByRole('button', { name: 'Move notes' }).click();
	await expect(page.getByTestId('notes-folder-status')).toHaveText(
		`Your notes were moved to ${projectFolder}.`
	);
	await expect(page.getByTestId('notes-folder-path')).toHaveText(projectFolder);
	expect(await readFile(resolve(projectFolder, 'algebra', 'rings', 'ideals.md'), 'utf8')).toContain(
		'Ideals absorb multiplication'
	);
	expect(await readFile(resolve(projectFolder, 'scan.pdf'), 'utf8')).toBe('%PDF-1.4\n');
	expect(await readdir(resolve(projectFolder, 'algebra', 'groups.assets'))).toEqual(['a.png']);
	await expect.poll(() => readdir(dataDirectory)).not.toContain('notes');
	await page.screenshot({
		path: testInfo.outputPath('settings-notes.png'),
		animations: 'disabled'
	});

	await page.goto(`/session/${sessionId}`);
	await openNotesTab(page);
	await expect(page.getByRole('tab', { name: 'ideals.md', selected: true })).toHaveAttribute(
		'title',
		resolve(projectFolder, 'algebra', 'rings', 'ideals.md')
	);
	await expect(page.getByTestId('note-editor')).toContainText('Ideals absorb multiplication');
	await expect(treeRow(page, 'algebra')).toBeVisible();

	await page.goto('/settings?section=notes');
	await page.getByRole('button', { name: 'Use existing folder' }).click();
	await expect(page.getByTestId('notes-folder-status')).toHaveText(
		`Notes are now kept in ${projectFolder}.`
	);
});
