import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { createSession } from '../compaction';
import { fileTreeRow, openFilesTab, writePng } from '../files';
import { scriptExtractors } from '../graph';

test.use({
	script: 'verify/scripts/notes-edit-extract.json',
	fakeFolderPicker: 'temp',
	fakeNotePicker: 'temp',
	expectedStatuses: [409],
	viewport: { width: 1600, height: 900 }
});

async function openNotesTab(page: Page): Promise<void> {
	await openFilesTab(page);
	await page.getByRole('tab', { name: 'Notes' }).click();
	await expect(page.getByTestId('notes-panel')).toBeVisible();
}

const editorText = (page: Page) => page.getByTestId('note-editor').locator('.ProseMirror');
const mathPicker = (page: Page) => page.getByTestId('math-picker');
const activeSymbol = (page: Page) => mathPicker(page).getByRole('option', { selected: true });

async function expectSaved(page: Page): Promise<void> {
	await expect(page.getByTestId('note-save-status')).toHaveText('Saved');
}

/** Pastes a PNG into the editor the way the system clipboard would. */
async function pastePng(page: Page, path: string): Promise<void> {
	const bytes = [...(await readFile(path))];
	await editorText(page).evaluate((element, data) => {
		const transfer = new DataTransfer();
		transfer.items.add(new File([new Uint8Array(data)], 'figure.png', { type: 'image/png' }));
		element.dispatchEvent(
			new ClipboardEvent('paste', { clipboardData: transfer, bubbles: true, cancelable: true })
		);
	}, bytes);
}

test('notes-edit-extract', async ({ page, request, projectFolder, pickedNote }, testInfo) => {
	test.setTimeout(120_000);
	const conflicts: string[] = [];
	page.on('response', (response) => {
		if (response.status() === 409) conflicts.push(new URL(response.url()).pathname);
	});
	await scriptExtractors(request);
	await writePng(resolve(projectFolder, 'diagram.png'));
	await writeFile(
		resolve(projectFolder, 'rich.md'),
		[
			'# Derivatives',
			'',
			'Energy: $E = mc^2$',
			'',
			'| Rule | Result |',
			'| --- | --- |',
			'| Power | $nx^{n-1}$ |',
			'',
			'- Limits',
			'- Slopes',
			'',
			'```python',
			'def slope(a, b):',
			'    return b - a',
			'```',
			'',
			'$$',
			'f(x) = x +',
			'$$',
			'',
			'```mermaid',
			'graph LR',
			'  L[Limit] --> D[Derivative]',
			'```',
			'',
			'![Diagram](diagram.png)',
			''
		].join('\n')
	);
	const image = '20261227-222222-6bd39e-image.png';
	const histograms = resolve(projectFolder, 'Histograms, Contrast etc.md');
	await mkdir(resolve(projectFolder, 'Histograms, Contrast etc.assets'));
	await writePng(resolve(projectFolder, 'Histograms, Contrast etc.assets', image));
	await writeFile(
		histograms,
		[
			'### Helligkeit',
			`![1.00](Histograms%2C%20Contrast%20etc.assets/${image})`,
			'<br />',
			'* Belichtung',
			'<br />',
			'> [!warning] Clipping\n> See [[Kontrast]] first.',
			'> [!tip]\n> Compare the means.',
			'> A plain quote.\n'
		].join('\n\n')
	);
	const first = await createSession(request, 'Notes lesson');
	const second = await createSession(request, 'Another lesson');

	await page.goto(`/session/${first}`);
	await openNotesTab(page);
	await expect(page.getByTestId('notes-empty')).toBeVisible();
	await page.screenshot({ path: testInfo.outputPath('notes-empty.png'), animations: 'disabled' });

	await page.getByRole('button', { name: 'New', exact: true }).click();
	await expect(page.getByRole('tab', { name: 'lecture-notes.md' })).toBeVisible();
	await expect(page.getByTestId('notes-tree')).toContainText('lecture-notes.md');
	await editorText(page).click();
	await page.keyboard.type('# Lecture notes');
	await page.keyboard.press('Enter');
	await page.keyboard.type('Limits describe approach.');
	await expectSaved(page);
	expect((await page.getByTestId('notes-toolbar').boundingBox())!.height).toBe(33);
	await expect
		.poll(() => readFile(pickedNote, 'utf8'))
		.toBe('# Lecture notes\n\nLimits describe approach.\n');

	await page.keyboard.press('Enter');
	await page.keyboard.type('/');
	await expect(page.locator('.milkdown-slash-menu')).toBeVisible();
	await expect(page.locator('.milkdown-slash-menu')).toContainText('Mermaid');
	await page.screenshot({ path: testInfo.outputPath('notes-slash.png'), animations: 'disabled' });
	await page.keyboard.press('Escape');
	await page.keyboard.press('Backspace');

	await pastePng(page, resolve(projectFolder, 'diagram.png'));
	const pasted = page.getByTestId('note-editor').locator('img').first();
	await expect
		.poll(() => pasted.evaluate((element) => (element as HTMLImageElement).naturalWidth))
		.toBeGreaterThan(0);
	await expectSaved(page);
	await expect
		.poll(() => readFile(pickedNote, 'utf8'))
		.toMatch(/!\[[^\]]*\]\(lecture-notes\.assets\/[^)]*-figure\.png\)/);

	await editorText(page).getByText('Limits describe approach.').click();
	await page.keyboard.press('End');
	await page.keyboard.press('Enter');
	await page.keyboard.type('Step: ');
	await page.keyboard.press('Control+Shift+M');
	await expect(mathPicker(page).getByRole('combobox')).toBeFocused();
	await page.keyboard.type('learning rate');
	await expect(activeSymbol(page)).toContainText('\\eta');
	await page.keyboard.press('ArrowDown');
	await page.keyboard.press('ArrowUp');
	await page.keyboard.press('Enter');
	await expect(mathPicker(page)).toBeHidden();
	await page.keyboard.type(' with ');

	await page.getByRole('button', { name: 'Symbol', exact: true }).click();
	await page.keyboard.type('mean');
	await expect(activeSymbol(page)).toContainText('\\mu');
	await expect(mathPicker(page).getByRole('option')).toContainText(['mu', 'expectation', 'bar']);
	await page.keyboard.press('ArrowDown');
	await expect(activeSymbol(page)).toContainText('expectation');
	await expect(activeSymbol(page).locator('.katex')).toBeVisible();
	await page.screenshot({ path: testInfo.outputPath('notes-math.png'), animations: 'disabled' });
	await page.keyboard.press('Escape');
	await expect(mathPicker(page)).toBeHidden();
	await expect(editorText(page)).toBeFocused();
	await page.keyboard.type('mean x ');

	await page.keyboard.press('Control+Shift+M');
	await page.keyboard.type('\\in');
	await mathPicker(page)
		.getByRole('option')
		.filter({ has: page.getByText('element of', { exact: true }) })
		.click();
	await page.keyboard.press('Control+Shift+M');
	await page.keyboard.type('real numbers');
	await page.keyboard.press('Enter');
	await page.keyboard.type(' end');
	await expectSaved(page);
	await expect
		.poll(() => readFile(pickedNote, 'utf8'))
		.toContain('Step: $\\eta$ with mean x $\\in$ $\\mathbb{R}$ end');
	await expect(editorText(page).locator('p', { hasText: 'Step:' }).locator('.katex')).toHaveCount(
		3
	);
	await page.screenshot({ path: testInfo.outputPath('notes-editor.png'), animations: 'disabled' });

	await page.goto(`/session/${second}`);
	await openNotesTab(page);
	await expect(page.getByTestId('notes-empty')).toBeVisible();
	await page.getByRole('button', { name: 'Open', exact: true }).click();
	await expect(editorText(page)).toContainText('Limits describe approach.');

	await expect(editorText(page).locator('p', { hasText: 'Step:' }).locator('.katex')).toHaveCount(
		3
	);
	await page.getByRole('tab', { name: 'Files' }).click();
	await page.getByRole('button', { name: 'Attach folder', exact: true }).click();
	await page
		.getByTestId('attached-item')
		.first()
		.getByRole('button')
		.first()
		.click({ button: 'right' });
	await page.getByRole('menuitem', { name: 'New note here' }).click();
	await expect(page.getByTestId('new-entry-input')).toBeFocused();
	await page.keyboard.type('quick-note');
	await page.keyboard.press('Enter');
	await expect(page.getByTestId('notes-panel')).toBeVisible();
	await expect(page.getByRole('tab', { name: 'quick-note.md', selected: true })).toBeVisible();
	await expect.poll(() => readFile(resolve(projectFolder, 'quick-note.md'), 'utf8')).toBe('');
	await page.getByRole('tab', { name: 'Files' }).click();
	await expect(fileTreeRow(page, 'quick-note.md')).toBeVisible();
	await fileTreeRow(page, 'rich.md').click({ button: 'right' });
	await page.getByRole('menuitem', { name: 'Edit in Notes' }).click();
	await expect(page.getByTestId('notes-panel')).toBeVisible();
	await expect(page.getByRole('tab', { name: 'rich.md', selected: true })).toBeVisible();
	const editor = page.getByTestId('note-editor');
	await expect(editor.locator('.katex').first()).toBeVisible();
	await expect(editor.getByRole('table')).toBeVisible();
	await expect(editor).toContainText('def slope');
	const mermaidPreview = editor.locator('[data-testid="note-mermaid"] svg');
	await expect(mermaidPreview).toBeVisible();
	await expect(
		editor
			.locator('.milkdown-code-block', { has: page.getByTestId('note-mermaid') })
			.locator('.codemirror-host')
	).toBeHidden();
	const diagram = editor.getByRole('img', { name: 'Diagram' });
	await expect
		.poll(() => diagram.evaluate((element) => (element as HTMLImageElement).naturalWidth))
		.toBeGreaterThan(0);
	expect((await (await request.get('/api/graph')).json()).propositions).toHaveLength(0);
	await page.screenshot({ path: testInfo.outputPath('notes-rich.png'), animations: 'disabled' });
	await page.evaluate(() => document.documentElement.classList.remove('dark'));
	await editor.locator('h1').dblclick();
	await expect(editor.locator('.milkdown-toolbar[data-show="true"]')).toBeVisible();
	await page.screenshot({ path: testInfo.outputPath('notes-light.png'), animations: 'disabled' });
	await page.evaluate(() => document.documentElement.classList.add('dark'));

	const mathBlock = editor.locator('.milkdown-code-block', { hasText: 'f(x) = x +' });
	await expect(mathBlock.locator('.codemirror-host')).toBeHidden();
	await mathBlock.hover();
	await page.screenshot({
		path: testInfo.outputPath('notes-preview-block.png'),
		animations: 'disabled'
	});
	await mathBlock.getByRole('button', { name: 'Edit' }).click();
	await editor.locator('.cm-content', { hasText: 'f(x) = x +' }).click();
	await page.keyboard.press('End');
	await page.keyboard.type(' ');
	await page.keyboard.press('Control+Shift+M');
	await page.keyboard.type('gradient');
	await page.keyboard.press('Enter');
	await expectSaved(page);
	await expect
		.poll(() => readFile(resolve(projectFolder, 'rich.md'), 'utf8'))
		.toContain('$$\nf(x) = x + \\nabla\n$$');
	await editor.locator('.cm-content', { hasText: 'f(x) = x +' }).click();
	await page.keyboard.press('Home');
	await page.keyboard.press('Control+Shift+M');
	await page.keyboard.type('gradient');
	await page.keyboard.press('Enter');
	await expectSaved(page);
	expect(await readFile(resolve(projectFolder, 'rich.md'), 'utf8')).toContain('\\nabla f(x)');
	await expect(editor.getByText('No diagnostics')).toHaveCount(0);

	await page.getByRole('button', { name: 'Extract', exact: true }).click();
	await expect(page.getByTestId('note-extract-result')).toContainText(
		'Extracted 1 idea into the knowledge graph.',
		{ timeout: 30_000 }
	);
	expect((await (await request.get('/api/graph')).json()).propositions).toHaveLength(1);
	expect((await (await request.get('/api/graph/sources')).json()).organization.folders).toEqual([]);
	expect(await readFile(resolve(projectFolder, 'rich.md'), 'utf8')).toContain('$E = mc^2$');
	await page.screenshot({ path: testInfo.outputPath('notes-extract.png'), animations: 'disabled' });
	await page.getByRole('tab', { name: 'Files' }).click();
	await expect(page.getByTestId('attached-item')).toHaveCount(1);

	await fileTreeRow(page, 'Histograms, Contrast etc.md').click({ button: 'right' });
	await page.getByRole('menuitem', { name: 'Edit in Notes' }).click();
	await expect(editor.locator('.note-callout')).toHaveCount(2);
	const repaired = [
		'### Helligkeit',
		`![](Histograms,%20Contrast%20etc.assets/${image})`,
		'* Belichtung',
		'> [!warning] Clipping\n> See [[Kontrast]] first.',
		'> [!tip]\n> Compare the means.',
		'> A plain quote.\n'
	].join('\n\n');
	await expect.poll(() => readFile(histograms, 'utf8')).toBe(repaired);
	await expect
		.poll(() =>
			editor
				.locator('img')
				.first()
				.evaluate((element) => (element as HTMLImageElement).naturalWidth)
		)
		.toBeGreaterThan(0);
	await editor.getByText('first.').click();
	await page.keyboard.press('End');
	await page.keyboard.type(' Then edit.');
	await expectSaved(page);
	await expect
		.poll(() => readFile(histograms, 'utf8'))
		.toBe(repaired.replace('first.', 'first. Then edit.'));
	await expect(editor.locator('.note-callout-title')).toHaveText(['Clipping']);
	await page.screenshot({
		path: testInfo.outputPath('notes-callouts.png'),
		animations: 'disabled'
	});
	await page.evaluate(() => document.documentElement.classList.remove('dark'));
	await page.screenshot({
		path: testInfo.outputPath('notes-callouts-light.png'),
		animations: 'disabled'
	});
	await page.evaluate(() => document.documentElement.classList.add('dark'));

	await page.goto(`/session/${first}`);
	await openNotesTab(page);
	await expect(page.getByRole('tab', { name: 'lecture-notes.md', selected: true })).toBeVisible();
	await expect(editorText(page)).toContainText('Limits describe approach.');
	await page.reload();
	await openNotesTab(page);
	await expect(editorText(page)).toContainText('Limits describe approach.');
	await expect(page.getByTestId('note-editor').locator('img').first()).toBeVisible();

	await writeFile(pickedNote, '# Changed outside Verstehen');
	await editorText(page).locator('h1').click();
	await page.keyboard.press('End');
	await page.keyboard.insertText(' updated');
	await page.getByRole('link', { name: /Another lesson/ }).click();
	await expect(page.getByTestId('note-conflict')).toBeVisible();
	await expect(page).toHaveURL(new RegExp(`/session/${first}$`));
	await page.getByRole('button', { name: 'Keep mine' }).click();
	await expectSaved(page);
	expect(await readFile(pickedNote, 'utf8')).toContain('# Lecture notes updated');

	await editorText(page).locator('h1').click();
	await page.keyboard.press('End');
	await page.keyboard.insertText(' revised');
	await page.getByRole('button', { name: 'Close lecture-notes.md' }).click();
	await expect(page.getByTestId('notes-empty')).toBeVisible();
	expect(await readFile(pickedNote, 'utf8')).toContain('# Lecture notes updated revised');

	await page.getByRole('button', { name: 'Open', exact: true }).click();
	await editorText(page).locator('h1').click();
	await page.keyboard.press('End');
	const longText = '学习'.repeat(12000);
	await page.keyboard.insertText(longText);
	await expectSaved(page);
	expect(await readFile(pickedNote, 'utf8')).toContain(longText);
	expect(conflicts).toEqual(['/api/files/notes/content']);
});
