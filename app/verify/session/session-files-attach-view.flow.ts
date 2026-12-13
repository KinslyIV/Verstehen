import { access, mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { test, expect } from '../fixtures';
import { createSession } from '../compaction';
import { fileTreeRow, openFilesTab, writePdf, writePng } from '../files';

test.use({
	script: 'verify/scripts/health.json',
	fakeFolderPicker: 'temp',
	fakeFilePicker: 'temp',
	viewport: { width: 1600, height: 900 }
});

test('session-files-attach-view', async ({
	page,
	context,
	request,
	projectFolder,
	pickedFile
}, testInfo) => {
	test.setTimeout(90_000);
	await context.grantPermissions(['clipboard-read', 'clipboard-write']);
	await writePdf(resolve(projectFolder, 'lecture.pdf'), [
		'Limits describe approach.',
		'Derivatives measure change.'
	]);
	await writePng(resolve(projectFolder, 'diagram.png'));
	await writeFile(
		resolve(projectFolder, 'notes.md'),
		'# Notes\n\nEnergy: $E = mc^2$\n\n![Diagram](./diagram.png)\n'
	);
	await writeFile(resolve(projectFolder, 'demo.py'), 'def slope(a, b):\n    return b - a\n');
	await mkdir(resolve(projectFolder, 'sub'));
	await writeFile(resolve(projectFolder, 'sub', 'extra.txt'), 'extra notes\n');
	await writeFile(resolve(projectFolder, '.env'), 'SECRET=123\n');
	await mkdir(resolve(projectFolder, '.git'));
	await writeFile(resolve(projectFolder, '.git', 'HEAD'), 'ref: refs/heads/main\n');
	await writeFile(pickedFile, '# Standalone\n\nA single attached file.\n');

	const sessionId = await createSession(request, 'Session files');
	await page.goto(`/session/${sessionId}`);
	await expect(page.getByRole('button', { name: 'Toggle right panel' })).toBeVisible();
	await openFilesTab(page);
	await expect(page.getByTestId('files-empty')).toBeVisible();

	await page.getByRole('button', { name: 'Folder', exact: true }).click();
	await expect(page.getByTestId('attached-item')).toHaveCount(1);
	await page.getByRole('button', { name: 'File', exact: true }).click();
	await expect(page.getByTestId('attached-item')).toHaveCount(2);
	const tree = page.getByTestId('file-tree');
	for (const name of ['lecture.pdf', 'notes.md', 'demo.py', 'sub', 'standalone.md'])
		await expect(fileTreeRow(page, name)).toBeVisible();
	await expect(tree).not.toContainText('.env');
	await expect(tree).not.toContainText('.git');

	await expect(fileTreeRow(page, 'extra.txt')).toHaveCount(0);
	await fileTreeRow(page, 'sub').click();
	await expect(fileTreeRow(page, 'extra.txt')).toBeVisible();

	await page.getByRole('button', { name: 'Copy path of sub' }).click({ force: true });
	expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
		resolve(projectFolder, 'sub')
	);
	await page.getByRole('button', { name: 'Copy path of extra.txt' }).click({ force: true });
	expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
		resolve(projectFolder, 'sub', 'extra.txt')
	);

	await fileTreeRow(page, 'notes.md').click();
	const markdown = page.getByTestId('markdown-viewer');
	await expect(markdown.locator('.katex')).toBeVisible();
	const image = markdown.getByRole('img');
	await expect(image).toBeVisible();
	await expect
		.poll(() => image.evaluate((element) => (element as HTMLImageElement).naturalWidth))
		.toBeGreaterThan(0);
	await writeFile(resolve(projectFolder, 'sub', 'new.txt'), 'Added on disk.\n');
	await writeFile(
		resolve(projectFolder, 'notes.md'),
		'# Notes\n\nUpdated on disk.\n\nEnergy: $E = mc^2$\n\n![Diagram](./diagram.png)\n'
	);
	await expect(fileTreeRow(page, 'new.txt')).toHaveCount(0);
	await expect(markdown).not.toContainText('Updated on disk.');
	await page.getByRole('button', { name: 'Refresh files' }).click();
	await expect(fileTreeRow(page, 'new.txt')).toBeVisible();
	await expect(markdown).toContainText('Updated on disk.');
	await expect(markdown.locator('.katex')).toBeVisible();
	await expect
		.poll(() => image.evaluate((element) => (element as HTMLImageElement).naturalWidth))
		.toBeGreaterThan(0);
	await expect(page.getByRole('button', { name: /^Copied path of / })).toHaveCount(0);
	await page.mouse.move(700, 450);
	await page.screenshot({
		path: testInfo.outputPath('files-markdown.png'),
		animations: 'disabled'
	});

	await fileTreeRow(page, 'demo.py').click();
	const code = page.getByTestId('code-viewer');
	await expect(code).toContainText('def slope');
	await expect
		.poll(() =>
			code.locator('code span[style*="--shiki-dark"]').evaluateAll((spans) => spans.length)
		)
		.toBeGreaterThan(2);

	await fileTreeRow(page, 'lecture.pdf').click();
	const pdf = page.getByTestId('pdf-viewer');
	await expect(pdf).toBeVisible();
	await expect(page.getByTestId('pdf-page')).toHaveCount(2);
	await expect(pdf.locator('canvas').first()).toBeVisible();
	await expect(pdf.locator('.textLayer').first()).toContainText('Limits describe approach.');
	await page.getByTestId('pdf-outline-toggle').click();
	await expect(page.getByTestId('pdf-outline')).toBeVisible();
	await page.getByTestId('pdf-outline').getByRole('button', { name: 'Section 2' }).click();
	await expect(page.getByTestId('pdf-page-input')).toHaveValue('2');
	await expect(page.getByTestId('pdf-ask-page')).toContainText('Ask p. 2');

	await page.getByTestId('pdf-viewer').focus();
	await page.keyboard.press('Control+f');
	const search = page.getByTestId('pdf-search-input');
	await expect(search).toBeVisible();
	await search.fill('Derivatives');
	await expect(page.getByTestId('pdf-search-count')).toContainText('1');
	await page.screenshot({ path: testInfo.outputPath('files-pdf.png'), animations: 'disabled' });

	const invert = page.getByTestId('pdf-invert');
	await expect(invert).toHaveAttribute('aria-pressed', 'false');
	await invert.click();
	await expect(invert).toHaveAttribute('aria-pressed', 'true');
	await page.screenshot({
		path: testInfo.outputPath('files-pdf-invert.png'),
		animations: 'disabled'
	});

	await expect
		.poll(async () => {
			const state = await (await page.request.get(`/api/files/sessions/${sessionId}`)).json();
			const saved = state.viewer_state.tabs.find((tab: { path: string }) =>
				tab.path.endsWith('lecture.pdf')
			);
			return saved?.page;
		})
		.toBe(2);

	await page.reload();
	await openFilesTab(page);
	await expect(page.getByTestId('attached-item')).toHaveCount(2);
	await expect(page.getByTestId('file-tabs').getByRole('tab')).toHaveText([
		'notes.md',
		'demo.py',
		'lecture.pdf'
	]);
	await expect(page.getByRole('tab', { name: 'lecture.pdf' })).toHaveAttribute(
		'aria-selected',
		'true'
	);
	await expect(page.getByTestId('pdf-page-input')).toHaveValue('2');

	await page.getByRole('button', { name: 'Toggle file tree' }).click();
	await expect(page.getByTestId('file-tree')).toHaveCount(0);
	await page.getByRole('button', { name: 'Toggle file tree' }).click();
	await expect(page.getByTestId('file-tree')).toBeVisible();

	await page.getByRole('button', { name: 'Detach standalone.md' }).click({ force: true });
	await expect(page.getByTestId('attached-item')).toHaveCount(1);
	await expect(fileTreeRow(page, 'standalone.md')).toHaveCount(0);
	await access(pickedFile);
});
