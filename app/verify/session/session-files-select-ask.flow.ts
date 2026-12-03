import { writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { test, expect } from '../fixtures';
import { dragSelect, fileTreeRow, openFilesTab, pdfTextSpan, writePdf } from '../files';
import { sideThread, startTaughtLesson } from '../side-chat';
import { sendLessonMessage } from '../teaching';

test.use({
	script: 'verify/scripts/session-files-select-ask.json',
	fakeFolderPicker: 'temp',
	viewport: { width: 1600, height: 900 }
});

test('session-files-select-ask', async ({ page, projectFolder }, testInfo) => {
	test.setTimeout(90_000);
	await writePdf(resolve(projectFolder, 'paper.pdf'), [
		'Intro passage about slopes.',
		'Definition passage about limits.'
	]);
	await writeFile(
		resolve(projectFolder, 'notes.md'),
		'# Notes\n\nThe slope of a line is rise over run.\n'
	);

	await startTaughtLesson(page, 'First step: read the attached paper');
	await openFilesTab(page);
	await page.getByRole('button', { name: 'Attach folder' }).click();
	await fileTreeRow(page, 'paper.pdf').click();
	await expect(page.getByTestId('pdf-page')).toHaveCount(2);
	await page.getByTestId('pdf-page-input').fill('2');
	await page.getByTestId('pdf-page-input').press('Enter');
	await expect(page.getByTestId('pdf-page-input')).toHaveValue('2');

	await page.getByRole('button', { name: 'Zoom in' }).click();
	await expect(pdfTextSpan(page, 2, 'Definition passage')).toBeVisible();
	const canvas = page.getByTestId('pdf-page').nth(1).locator('canvas');
	await canvas.scrollIntoViewIfNeeded();
	const box = (await canvas.boundingBox())!;
	const scale = box.width / 400;
	const lineY = box.y + 75 * scale;
	await page.mouse.move(box.x + 42 * scale, lineY);
	await page.mouse.down();
	await page.mouse.move(box.x + 200 * scale, lineY, { steps: 6 });
	await page.mouse.up();
	const toolbar = page.getByTestId('file-selection-toolbar');
	await expect(toolbar).toBeVisible();
	await expect(page.getByTestId('file-selection-ask')).toBeEnabled();
	await expect(page.getByTestId('file-selection-side-chat')).toBeEnabled();
	await page.getByTestId('file-selection-ask').click();
	const chips = page.getByTestId('composer-references').getByRole('listitem');
	await expect(chips).toHaveCount(1);
	await expect(chips.first()).toContainText('paper.pdf');
	await expect(chips.first()).toContainText('p. 2');
	await expect(chips.first()).toContainText('Definition');
	await expect(page.getByTestId('pdf-viewer')).toBeVisible();

	await page.getByTestId('pdf-ask-page').click();
	await expect(chips).toHaveCount(2);
	await page.screenshot({
		path: testInfo.outputPath('files-selection-ask.png'),
		animations: 'disabled'
	});

	await sendLessonMessage(page, 'What does this definition mean?');
	await expect(page.getByText('Second step: that passage', { exact: false })).toBeVisible();
	await expect(page.getByTestId('composer-references')).toHaveCount(0);
	const citations = page.getByTestId('message-reference');
	await expect(citations).toHaveCount(2);
	await expect(citations.first()).toContainText('paper.pdf');
	await expect(citations.first()).toContainText('p. 2');

	await page.getByTestId('pdf-page-input').fill('1');
	await page.getByTestId('pdf-page-input').press('Enter');
	await expect(page.getByTestId('pdf-page-input')).toHaveValue('1');
	await fileTreeRow(page, 'notes.md').click();
	await expect(page.getByTestId('markdown-viewer')).toBeVisible();
	await expect(page.getByTestId('pdf-viewer')).toHaveCount(0);
	await expect(citations.first().evaluate((element) => element.tagName)).resolves.toBe('DIV');
	await expect(page.locator('button[data-testid="message-reference"]')).toHaveCount(0);
	await citations.first().click();
	await expect(page.getByRole('tab', { name: 'notes.md' })).toHaveAttribute(
		'aria-selected',
		'true'
	);
	await expect(page.getByTestId('markdown-viewer')).toBeVisible();
	await expect(page.getByTestId('pdf-viewer')).toHaveCount(0);
	await page.screenshot({
		path: testInfo.outputPath('files-citation-read-only.png'),
		animations: 'disabled'
	});
	await page.getByRole('tab', { name: 'paper.pdf' }).click();
	await expect(page.getByTestId('pdf-page-input')).toHaveValue('1');

	const intro = pdfTextSpan(page, 1, 'Intro passage');
	await intro.scrollIntoViewIfNeeded();
	await intro.click({ clickCount: 3 });
	await expect(page.getByTestId('file-selection-toolbar')).toBeVisible();
	await page.getByTestId('file-selection-ask').click();
	await expect(chips).toHaveCount(1);
	await expect(chips.first()).toContainText('p. 1');
	await expect(chips.first()).toContainText('Intro');

	await fileTreeRow(page, 'notes.md').click();
	const markdown = page.getByTestId('markdown-viewer');
	await dragSelect(page, markdown.getByText('The slope of a line is rise over run.'));
	await expect(page.getByTestId('file-selection-toolbar')).toBeVisible();
	await page.getByTestId('file-selection-side-chat').click();
	await expect(page.getByRole('tab', { name: 'Side chat' })).toHaveAttribute(
		'aria-selected',
		'true'
	);
	await expect(sideThread(page)).toBeVisible();
	await expect(page.getByTestId('side-pending-quote')).toContainText('notes.md');
	await expect(page.getByTestId('side-pending-quote')).toContainText('slope of a line');
	await page.screenshot({
		path: testInfo.outputPath('files-side-chat-quote.png'),
		animations: 'disabled'
	});
});
