import { test, expect } from '../fixtures';
import { startLesson } from '../questions';

test.use({
	script: 'verify/scripts/question-wide-content.json',
	viewport: { width: 1280, height: 800 }
});

test('question-layout-stacked', async ({ page }) => {
	await startLesson(page);
	const dock = page.getByTestId('question-dock');
	await expect(dock).toContainText('What does this comprehension compute?');
	await expect(dock).toHaveAttribute('data-question-layout', 'stacked');
	const code = dock.getByTestId('md-code').locator('pre');
	const width = async () => (await dock.boundingBox())!.width;
	const container = async () =>
		(await page.getByTestId('question-dock').locator('xpath=..').boundingBox())!.width;
	// The card widens past the 720 px default until the code line fits, and no further.
	await expect.poll(width).toBeGreaterThan(780);
	await expect
		.poll(async () => await code.evaluate((pre) => pre.scrollWidth <= pre.clientWidth))
		.toBe(true);
	const widened = await width();
	const transcript = (await page.getByRole('region', { name: 'Conversation' }).boundingBox())!
		.width;
	expect(widened).toBeLessThan(transcript);
	expect(await container()).toBeGreaterThan(768);
	// Selecting and typing keep the width: nothing measures again.
	await dock.getByRole('radio', { name: /The transformed items/ }).click();
	await dock.getByRole('textbox', { name: 'Your thinking' }).fill('Both conditions filter.');
	await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(resolve)));
	expect(await width()).toBe(widened);
	await page.screenshot({
		path: test.info().outputPath('stacked-widened.png'),
		animations: 'disabled'
	});
});
