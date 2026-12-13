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
	// A short question keeps the default card width: the 48rem dock less its padding.
	const width = async () => (await dock.boundingBox())!.width;
	await expect.poll(width).toBe(720);
	// A long code line scrolls inside its block instead of widening the card.
	const code = dock.getByTestId('md-code').locator('pre');
	await expect
		.poll(async () => await code.evaluate((pre) => pre.scrollWidth > pre.clientWidth))
		.toBe(true);
	await dock.getByRole('radio', { name: /The transformed items/ }).click();
	await dock.getByRole('textbox', { name: 'Your thinking' }).fill('Both conditions filter.');
	await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(resolve)));
	expect(await width()).toBe(720);
	await expect(dock).toHaveAttribute('data-question-layout', 'stacked');
	await page.screenshot({
		path: test.info().outputPath('stacked-default.png'),
		animations: 'disabled'
	});
});
