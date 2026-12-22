import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { createSession } from '../compaction';
import { fileTreeRow, openFilesTab } from '../files';
import type { NoteEditInput } from '../../src/lib/api/client';

test.use({
	script: 'verify/scripts/notes-ai-edit.json',
	fakeFolderPicker: 'temp',
	viewport: { width: 1600, height: 900 }
});

const NOTE = [
	'# Derivatives',
	'',
	'A derivative is how fast things go.',
	'',
	'## Exercises',
	'',
	'```python',
	'def slope(a, b):',
	'    return b - a',
	'```',
	''
].join('\n');

const editorText = (page: Page) => page.getByTestId('note-editor').locator('.ProseMirror');
const popover = (page: Page) => page.getByTestId('note-ai-popover');
const result = (page: Page) => page.getByTestId('note-ai-result');
const button = (page: Page, name: string) =>
	popover(page).getByRole('button', { name, exact: true });

async function ask(page: Page, instruction: string): Promise<NoteEditInput> {
	const sent = page.waitForRequest('**/api/files/notes/edit');
	await popover(page).getByRole('textbox', { name: 'Instruction' }).fill(instruction);
	await page.keyboard.press('Enter');
	return (await sent).postDataJSON();
}

test('notes-ai-edit', async ({ page, request, projectFolder }, testInfo) => {
	test.setTimeout(90_000);
	const shot = (name: string) =>
		page.screenshot({ path: testInfo.outputPath(`${name}.png`), animations: 'disabled' });
	const path = resolve(projectFolder, 'derivatives.md');
	const saved = () => readFile(path, 'utf8');
	await writeFile(path, NOTE);
	const session = await createSession(request, 'Notes lesson');

	await page.goto(`/session/${session}`);
	await openFilesTab(page);
	await page.getByRole('button', { name: 'Attach folder', exact: true }).click();
	await fileTreeRow(page, 'derivatives.md').click({ button: 'right' });
	await page.getByRole('menuitem', { name: 'Edit in Notes' }).click();
	await expect(editorText(page)).toContainText('how fast things go');

	await editorText(page).getByText('A derivative is').click({ clickCount: 3 });
	const toolbar = page.locator('.milkdown-toolbar[data-show="true"]');
	await expect(toolbar).toBeVisible();
	await shot('toolbar');
	await toolbar.getByRole('button', { name: 'Edit with AI' }).click();
	await expect(page.getByTestId('note-ai-target')).toContainText('A derivative is how fast');
	await expect(toolbar).toBeHidden();
	await expect(button(page, 'Cheap')).toHaveAttribute('aria-pressed', 'true');
	await expect(button(page, 'Include lesson')).toHaveAttribute('aria-pressed', 'false');
	await shot('prompt');

	const rewrite = await ask(page, 'Make this precise');
	expect(rewrite).toMatchObject({
		selection: 'A derivative is how fast things go.',
		slot: 'cheap',
		include_lesson: false
	});
	await expect(button(page, 'Stop')).toBeVisible();
	await expect(result(page)).toContainText('slope of');
	await shot('streaming');
	await expect(button(page, 'Accept')).toBeVisible({ timeout: 15_000 });
	await expect(result(page).locator('.katex-display')).toBeVisible();
	await shot('preview');
	await button(page, 'Raw').click();
	await expect(page.getByTestId('note-ai-raw')).toContainText('**slope of the tangent line**');
	await shot('raw');
	expect(await saved()).toBe(NOTE);

	await button(page, 'Accept').click();
	await expect(popover(page)).toBeHidden();
	await expect.poll(saved).toContain('\\lim_{h \\to 0}');
	expect(await saved()).not.toContain('how fast things go');
	expect(await saved()).toContain('## Exercises');
	await shot('applied');
	await page.keyboard.press('Control+z');
	await expect(editorText(page)).toContainText('how fast things go');
	await expect.poll(saved).toBe(NOTE);

	await editorText(page).getByText('A derivative is').click();
	await page.keyboard.press('End');
	await page.keyboard.press('Control+Shift+K');
	await expect(page.getByTestId('note-ai-target')).toHaveText('Insert at the cursor');
	await page.getByRole('button', { name: 'Symbol', exact: true }).click();
	await expect(page.getByTestId('math-picker')).toBeVisible();
	await expect(popover(page)).toBeHidden();
	await page.getByRole('button', { name: 'AI', exact: true }).click();
	await expect(page.getByTestId('math-picker')).toBeHidden();
	const insert = await ask(page, 'Say it in one sentence');
	expect(insert.selection).toBe('');
	expect(insert.before).toBe('# Derivatives\n\nA derivative is how fast things go.');
	await expect(result(page)).toContainText('slope of the tangent');

	await button(page, 'Main').click();
	await button(page, 'Include lesson').click();
	const refinement = await ask(page, 'Explain more');
	expect(refinement).toMatchObject({ slot: 'main', include_lesson: true });
	expect(refinement.turns).toHaveLength(1);
	await expect(result(page).locator('.katex-display')).toBeVisible({ timeout: 15_000 });
	await expect(button(page, 'Refine')).toBeVisible();
	const handle = (await page.getByRole('separator', { name: 'Resize right panel' }).boundingBox())!;
	await page.mouse.move(handle.x - 1, 450);
	await page.mouse.down();
	await page.mouse.move(1250, 450, { steps: 8 });
	await page.mouse.up();
	await expect.poll(async () => (await popover(page).boundingBox())!.width).toBeLessThan(400);
	const bar = (await page.getByTestId('notes-panel').boundingBox())!;
	const extract = (await page.getByRole('button', { name: 'Extract', exact: true }).boundingBox())!;
	expect(extract.x + extract.width).toBeLessThanOrEqual(bar.x + bar.width);
	await shot('refined-narrow');
	await button(page, 'Discard').click();
	await expect(popover(page)).toBeHidden();

	await page.keyboard.press('Control+Shift+K');
	await ask(page, 'Write a long note');
	await expect(result(page)).toContainText('This text is', { timeout: 15_000 });
	await page.keyboard.press('Escape');
	await expect(button(page, 'Stop')).toBeHidden();
	await expect(button(page, 'Accept')).toBeVisible();
	await shot('stopped');
	await page.keyboard.press('Escape');
	await expect(popover(page)).toBeHidden();
	await expect(editorText(page)).toBeFocused();
	expect(await saved()).toBe(NOTE);

	const stats = await (await request.get(`/api/sessions/${session}/stats`)).json();
	expect(stats.turns).toEqual([]);
	expect(stats.totals.runs).toBe(3);
});
