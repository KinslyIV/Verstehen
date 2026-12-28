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
	const visibleIn = async (
		scroller: ReturnType<typeof page.locator>,
		target: ReturnType<typeof page.locator>
	) => {
		const [box, rect] = await Promise.all([scroller.boundingBox(), target.boundingBox()]);
		return !!box && !!rect && rect.y + rect.height > box.y && rect.y < box.y + box.height;
	};
	expect(await inside()).toBe(true);
	await page.screenshot({
		path: test.info().outputPath('short-window-areas-capped.png'),
		animations: 'disabled'
	});

	// Scroll into the question, then shorten the window into whole-card scroll: reading position stays.
	const questionScroller = dock.locator('[data-dock-scroll-area]').first();
	const paragraph8 = dock.getByText(/Paragraph 8\./);
	await questionScroller.evaluate((el) => {
		const p = [...el.querySelectorAll('p')].find((n) => n.textContent?.includes('Paragraph 8.'));
		if (p) el.scrollTop += p.getBoundingClientRect().top - el.getBoundingClientRect().top;
	});
	await expect.poll(() => visibleIn(questionScroller, paragraph8)).toBe(true);
	await page.setViewportSize({ width: 1000, height: 280 });
	await expect.poll(() => frame.evaluate((el) => getComputedStyle(el).overflowY)).toBe('auto');
	expect(await inside()).toBe(true);
	await expect.poll(() => visibleIn(frame, paragraph8)).toBe(true);

	// Returning to the taller height restores capped inner scrolling at the same paragraph.
	await page.setViewportSize({ width: 1000, height: 420 });
	await expect.poll(() => frame.evaluate((el) => getComputedStyle(el).overflowY)).toBe('visible');
	await expect.poll(() => visibleIn(questionScroller, paragraph8)).toBe(true);

	// Growing "Your thinking" would leave under three lines: whole-card scroll keeps the editor in view.
	const thinking = dock.getByRole('textbox', { name: 'Your thinking' });
	await thinking.fill(Array.from({ length: 12 }, (_, i) => `Thought ${i + 1}`).join('\n'));
	await expect.poll(() => frame.evaluate((el) => getComputedStyle(el).overflowY)).toBe('auto');
	expect(await inside()).toBe(true);
	await expect.poll(() => visibleIn(frame, thinking)).toBe(true);
	// A real wheel: the dock holds its position after a switch until the learner scrolls.
	await dock.getByText(/Which of these best describes/).hover();
	await page.mouse.wheel(0, -10_000);
	await expect(dock.getByText('Paragraph 1.')).toBeInViewport();
	await page.mouse.wheel(0, 10_000);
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
