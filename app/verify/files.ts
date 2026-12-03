import { execFile } from 'node:child_process';
import { resolve } from 'node:path';
import { promisify } from 'node:util';
import type { Locator, Page } from '@playwright/test';
import { expect } from './fixtures';

const runFile = promisify(execFile);

/** Writes a real 64x64 PNG, so `naturalWidth` proves the browser decoded the file. */
export async function writePng(path: string): Promise<void> {
	await runFile(resolve('../backend/.venv/bin/python'), [
		'-I',
		'-c',
		`
import sys, pymupdf
pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 64, 64), False)
pixmap.set_rect(pixmap.irect, (40, 120, 200))
pixmap.save(sys.argv[1])
`,
		path
	]);
}

/** Writes a PDF with selectable text, one page per entry, and an outline pointing at each page. */
export async function writePdf(path: string, pages: string[]): Promise<void> {
	await runFile(resolve('../backend/.venv/bin/python'), [
		'-I',
		'-c',
		`
import json, sys, pymupdf
pages = json.loads(sys.argv[2])
with pymupdf.open() as document:
    for text in pages:
        page = document.new_page(width=400, height=300)
        page.insert_text((40, 80), text, fontsize=16)
    document.set_toc([[1, f"Section {i + 1}", i + 1] for i in range(len(pages))])
    document.save(sys.argv[1])
`,
		path,
		JSON.stringify(pages)
	]);
}

/** Opens the Files tab and drags the right panel wide enough to read a document. */
export async function openFilesTab(page: Page): Promise<void> {
	const toggle = page.getByRole('button', { name: 'Toggle right panel' });
	if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
	await page.getByRole('tab', { name: 'Files' }).click();
	await expect(page.getByTestId('files-panel')).toBeVisible();
	const handle = page.getByRole('separator', { name: 'Resize right panel' });
	const box = (await handle.boundingBox())!;
	await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
	await page.mouse.down();
	await page.mouse.move(box.x - 600, box.y + box.height / 2, { steps: 8 });
	await page.mouse.up();
}

export function fileTreeRow(page: Page, name: string) {
	return page.getByTestId('file-tree').getByRole('button', { name, exact: true });
}

/** Drags a mouse selection across the first 60% of a text element. */
export async function dragSelect(page: Page, target: Locator): Promise<void> {
	await expect(target).toBeVisible();
	await target.scrollIntoViewIfNeeded();
	const box = (await target.boundingBox())!;
	const y = box.y + box.height / 2;
	await page.mouse.move(box.x + 2, y);
	await page.mouse.down();
	await page.mouse.move(box.x + box.width * 0.6, y, { steps: 6 });
	await page.mouse.up();
}

export const pdfTextSpan = (page: Page, pageNumber: number, text: string) =>
	page
		.getByTestId('pdf-page')
		.nth(pageNumber - 1)
		.locator('.textLayer span', { hasText: text })
		.first();
