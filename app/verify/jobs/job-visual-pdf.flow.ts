import { execFile } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import { promisify } from 'node:util';
import { test, expect } from '../fixtures';
import { seedTeaching } from '../jobs';
import { sendLessonMessage } from '../teaching';

const sourceDirectory = await mkdtemp(resolve(tmpdir(), 'verstehen-visual-pdf-'));
const pdf = resolve(sourceDirectory, 'lecture-slides.pdf');
const script = resolve(sourceDirectory, 'job-visual-pdf.json');
// An 800×450 pt slide: a title, a plot with two points, and a footer. The crop box in the
// script covers the plot, so the maker annotates the 1600×900 px crop.
await promisify(execFile)(resolve('../backend/.venv/bin/python'), [
	'-I',
	'-c',
	`
import sys, pymupdf
with pymupdf.open() as document:
    page = document.new_page(width=800, height=450)
    page.insert_text((50, 60), "Secant lines", fontsize=30, color=(0.1, 0.1, 0.1))
    page.draw_rect(pymupdf.Rect(200, 112.5, 600, 337.5), color=(0.8, 0.8, 0.8), width=1)
    page.draw_line((240, 310), (580, 310), color=(0.3, 0.3, 0.3), width=1.5)
    page.draw_line((240, 310), (240, 130), color=(0.3, 0.3, 0.3), width=1.5)
    page.draw_bezier((250, 300), (330, 250), (450, 170), (570, 140), color=(0.1, 0.4, 0.8), width=3)
    for center in ((320, 250), (480, 170)):
        page.draw_circle(center, 6, color=(0.1, 0.1, 0.1), fill=(0.1, 0.4, 0.8))
    page.insert_text((545, 160), "f(x)", fontsize=16, color=(0.1, 0.4, 0.8))
    page.insert_text((50, 420), "Lecture 4 - limits and slopes", fontsize=12, color=(0.5, 0.5, 0.5))
    document.save(sys.argv[1])
`,
	pdf
]);
const annotation =
	'<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900" viewBox="0 0 1600 900"><image href="learner-image" x="0" y="0" width="1600" height="900"/><circle cx="480" cy="550" r="48" fill="none" stroke="#ef4444" stroke-width="10"/><circle cx="1120" cy="230" r="48" fill="none" stroke="#ef4444" stroke-width="10"/><path d="M520 520L1080 260" stroke="#ef4444" stroke-width="8" stroke-dasharray="24 14"/><text x="620" y="560" font-family="sans-serif" font-size="64" font-weight="bold" fill="#ef4444" stroke="#ffffff" stroke-width="10" paint-order="stroke">secant</text></svg>';
await writeFile(
	script,
	(await readFile('verify/scripts/job-visual-pdf.json', 'utf8'))
		.replaceAll('PLACEHOLDER', pdf)
		.replace('"ANNOTATION"', JSON.stringify(annotation))
);

test.use({ script });
test.afterAll(() => rm(sourceDirectory, { recursive: true, force: true }));

test('job-visual-pdf', async ({ page, request, appendEntries }, testInfo) => {
	const id = await seedTeaching(request, appendEntries, 'Secant slopes');
	await page.goto(`/session/${id}`);
	await sendLessonMessage(page, 'Mark the secant on my lecture slide');
	const figure = page.getByTestId('visual-card');
	await expect(figure).toHaveCount(1, { timeout: 30_000 });
	await expect(figure.getByRole('img', { name: 'Figure' })).toBeVisible();
	await expect(figure.getByRole('switch')).toHaveCount(0);
	await expect
		.poll(() =>
			figure.getByRole('img').evaluate((image) => (image as HTMLImageElement).naturalWidth)
		)
		.toBe(1600);
	await expect(page.getByText("The slide's secant is marked.")).toBeVisible({ timeout: 30_000 });
	await figure.scrollIntoViewIfNeeded();
	await page.screenshot({ path: testInfo.outputPath('figure.png'), animations: 'disabled' });
	await figure.getByTestId('visual-zoom').click();
	const zoomed = page.getByRole('img', { name: 'Enlarged figure' });
	await expect(zoomed).toBeVisible();
	await expect
		.poll(() => zoomed.evaluate((image) => (image as HTMLImageElement).naturalWidth))
		.toBe(1600);
	await page.screenshot({ path: testInfo.outputPath('figure-zoomed.png'), animations: 'disabled' });
	await page.getByTestId('zoom-close').click();
	await expect(zoomed).toHaveCount(0);
});
