import { test, expect } from '../fixtures';
import { startLesson } from '../questions';

test.use({
	script: 'verify/scripts/question-reading-position.json',
	viewport: { width: 1000, height: 420 }
});

test('question-dock-height', async ({ page }) => {
	await startLesson(page);
	const dock = page.getByTestId('question-dock');
	const frame = page.locator('[data-dock-viewport]');
	const conversation = page.getByRole('region', { name: 'Conversation' });
	await expect(dock).toContainText('Paragraph 1.');

	// The question and options scroll inside the space the transcript leaves.
	await expect.poll(() => frame.evaluate((el) => getComputedStyle(el).overflowY)).toBe('visible');
	const inside = async () => {
		const top = (await conversation.boundingBox())!.y;
		return (await frame.boundingBox())!.y >= top - 1;
	};
	expect(await inside()).toBe(true);
	await page.screenshot({
		path: test.info().outputPath('short-window-areas-capped.png'),
		animations: 'disabled'
	});

	// Growing "Your thinking" would leave under three lines: the whole card scrolls instead.
	const thinking = dock.getByRole('textbox', { name: 'Your thinking' });
	await thinking.fill(Array.from({ length: 12 }, (_, i) => `Thought ${i + 1}`).join('\n'));
	await expect.poll(() => frame.evaluate((el) => getComputedStyle(el).overflowY)).toBe('auto');
	expect(await inside()).toBe(true);
	await frame.evaluate((el) => (el.scrollTop = 0));
	await expect(dock.getByText('Paragraph 1.')).toBeInViewport();
	await frame.evaluate((el) => (el.scrollTop = el.scrollHeight));
	await expect(dock.getByRole('button', { name: 'Submit answer' })).toBeInViewport();
	await page.screenshot({
		path: test.info().outputPath('thinking-grown-card-scrolls.png'),
		animations: 'disabled'
	});

	// A tall window: the card stops scrolling as a whole and its areas are capped again.
	await page.setViewportSize({ width: 1000, height: 900 });
	await expect.poll(() => frame.evaluate((el) => getComputedStyle(el).overflowY)).toBe('visible');
	await page.screenshot({
		path: test.info().outputPath('tall-window-areas-capped.png'),
		animations: 'disabled'
	});
});
