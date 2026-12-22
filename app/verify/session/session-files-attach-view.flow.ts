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
	appendEntries,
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

	const sessionId = await createSession(request, 'From secant lines to the derivative at a point');
	await appendEntries(sessionId, [
		{
			kind: 'user',
			entry_id: 'question',
			text: 'How can the slope at a single point be defined if slope needs two points?'
		},
		{
			kind: 'assistant',
			entry_id: 'reply',
			stop_reason: 'stop',
			parts: [
				{
					type: 'text',
					text: 'Start with two points on a curve and draw the **secant line** through them. Now slide the second point toward the first.\n\nFor $f(x) = x^2$, take the points at $x = 2$ and $x = 2 + h$. Their slope is\n\n$$\n\\frac{(2+h)^2 - 4}{h} = 4 + h.\n$$\n\nWhat happens to that slope as $h$ approaches zero from either side?'
				}
			]
		}
	]);
	const folder = async (name: string, parent_id: string | null) => {
		const response = await request.post('/api/graph/sources', {
			data: { action: 'create-folder', name, parent_id }
		});
		expect(response.ok()).toBe(true);
		return (await response.json()).created_folder_id as string;
	};
	const course = await folder('Calculus I', null);
	const unit = await folder('Limits and continuity', course);
	const revision = await createSession(request, 'Midterm review and practice problems');
	for (const title of [
		'Matrices and linear maps',
		'Integration by substitution',
		'Probability distributions',
		'Energy and momentum',
		'Taylor series',
		'Complex numbers',
		'Eigenvalues and eigenvectors',
		'The chain rule'
	])
		await createSession(request, title);
	for (const id of [sessionId, revision]) {
		const move = await request.post('/api/graph/sources', {
			data: { action: 'move', kind: 'source', id, parent_id: unit }
		});
		expect(move.ok()).toBe(true);
	}
	await page.goto(`/session/${sessionId}`);
	await expect(page.getByRole('button', { name: 'Toggle right panel' })).toBeVisible();
	await page.getByTestId(`sidebar-folder-${course}`).click();
	await page.getByTestId(`sidebar-folder-${unit}`).click();
	const reviewRow = page.getByTestId(`sidebar-row-tree:${revision}`);
	await reviewRow.hover();
	await reviewRow.getByTestId('session-row-menu').click();
	await page.getByRole('menuitem', { name: 'Pin', exact: true }).click();
	await expect(page.getByTestId('sidebar-pinned')).toContainText('Midterm review');
	await openFilesTab(page);
	await expect(page.getByTestId('files-empty')).toBeVisible();

	await page.getByRole('button', { name: 'Attach folder', exact: true }).click();
	await expect(page.getByTestId('attached-item')).toHaveCount(1);
	await page.getByRole('button', { name: 'Attach to Files' }).click();
	await page.getByRole('menuitem', { name: 'Attach file…' }).click();
	await expect(page.getByTestId('attached-item')).toHaveCount(2);
	const tree = page.getByTestId('file-tree');
	for (const name of ['lecture.pdf', 'notes.md', 'demo.py', 'sub', 'standalone.md'])
		await expect(fileTreeRow(page, name)).toBeVisible();
	await expect(tree).not.toContainText('.env');
	await expect(tree).not.toContainText('.git');

	await expect(fileTreeRow(page, 'extra.txt')).toHaveCount(0);
	await fileTreeRow(page, 'sub').click();
	await expect(fileTreeRow(page, 'extra.txt')).toBeVisible();

	await fileTreeRow(page, 'sub').hover();
	await page.getByRole('button', { name: 'More actions for sub' }).click();
	await page.screenshot({
		path: testInfo.outputPath('folder-actions.png'),
		animations: 'disabled'
	});
	await page.getByRole('menuitem', { name: 'Copy path' }).click();
	await expect(page.getByTestId('copy-path-feedback').first()).toHaveText('Copied');
	expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
		resolve(projectFolder, 'sub')
	);
	await fileTreeRow(page, 'extra.txt').hover();
	await page.getByRole('button', { name: 'More actions for extra.txt' }).click();
	await page.getByRole('menuitem', { name: 'Copy path' }).click();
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
	await expect(page.getByTestId('copy-path-feedback')).toHaveCount(0);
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

	await page.getByTestId('pdf-zoom').click();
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

	await fileTreeRow(page, 'standalone.md').hover();
	await page.getByRole('button', { name: 'More actions for standalone.md' }).click();
	await page.getByRole('menuitem', { name: 'Detach' }).click();
	await expect(page.getByTestId('attached-item')).toHaveCount(1);
	await expect(fileTreeRow(page, 'standalone.md')).toHaveCount(0);
	await access(pickedFile);

	// Reading and browsing share the panel width when the tree would crowd the document.
	const handle = page.getByRole('separator', { name: 'Resize right panel' });
	const box = (await handle.boundingBox())!;
	await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
	await page.mouse.down();
	await page.mouse.move(1260, box.y + box.height / 2, { steps: 8 });
	await page.mouse.up();
	await expect(tree).toHaveCount(0);
	const width = (await page.getByTestId('files-panel').boundingBox())!.width;
	expect(width).toBeLessThan(560);
	await expect(page.getByTestId('pdf-page-input')).toHaveValue('2');
	expect((await page.getByTestId('pdf-scroller').boundingBox())!.width).toBeGreaterThan(width - 10);
	await expect(page.getByRole('tab', { name: 'lecture.pdf' })).toBeInViewport({ ratio: 1 });
	await page.screenshot({ path: testInfo.outputPath('narrow-reader.png'), animations: 'disabled' });
	await page.getByRole('button', { name: 'Toggle file tree' }).click();
	await expect(tree).toBeVisible();
	await page.getByRole('tab', { name: 'Jobs', exact: true }).click();
	await page.getByRole('tab', { name: 'Files', exact: true }).click();
	await expect(tree).toBeVisible();
	await fileTreeRow(page, 'project').click();
	await fileTreeRow(page, 'notes.md').press('Enter');
	await expect(tree).toHaveCount(0);
	await expect(page.getByRole('tab', { name: 'notes.md' })).toBeFocused();
	await expect(markdown).toContainText('Updated on disk.');
	await page.getByRole('button', { name: 'Edit in Notes' }).click();
	await expect(page.getByTestId('note-editor')).toContainText('Updated on disk.');
	await expect(page.getByTestId('notes-tree')).toHaveCount(0);
	await expect(page.getByTestId('note-save-status')).toBeInViewport({ ratio: 1 });
	await page.screenshot({ path: testInfo.outputPath('narrow-note.png'), animations: 'disabled' });
	const browse = page.getByRole('button', { name: 'Toggle notes folders' });
	await browse.click();
	const folders = page.getByTestId('notes-tree');
	const collection = folders.getByRole('button', { name: 'My notes', exact: true });
	await expect(collection).toHaveAttribute('aria-expanded', 'true');
	await collection.click();
	await folders.getByRole('button', { name: 'notes.md', exact: true }).press('Enter');
	await expect(page.getByRole('tab', { name: 'notes.md' })).toBeFocused();
	await browse.click();
	await expect(collection).toHaveAttribute('aria-expanded', 'false');
});
