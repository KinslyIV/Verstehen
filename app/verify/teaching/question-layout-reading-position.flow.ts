import type { Locator } from '@playwright/test';
import { test, expect } from '../fixtures';
import { startLesson } from '../questions';

test.use({
	script: 'verify/scripts/question-reading-position.json',
	viewport: { width: 1400, height: 760 }
});

/** The element's offsets from the top and bottom of the dock scroll area holding it. */
function offsets(element: Locator) {
	return element.evaluate((el) => {
		const scroller = el.closest('[data-dock-scroll-area]')!.getBoundingClientRect();
		const box = el.getBoundingClientRect();
		return { top: box.top - scroller.top, bottom: scroller.bottom - box.bottom };
	});
}

test('question-layout-reading-position', async ({ page }) => {
	await startLesson(page);
	const dock = page.getByTestId('question-dock');
	await expect(dock).toHaveAttribute('data-question-layout', 'columns');
	const paragraph = dock.locator('p', { hasText: /^Paragraph 9\./ });
	await paragraph.evaluate((el) => {
		const scroller = el.closest('[data-dock-scroll-area]')!;
		scroller.scrollTop +=
			el.getBoundingClientRect().top - scroller.getBoundingClientRect().top - 12;
	});
	const settle = () =>
		page.evaluate(
			() =>
				new Promise((resolve) =>
					requestAnimationFrame(() => requestAnimationFrame(() => resolve(undefined)))
				)
		);
	await settle();
	const before = await offsets(paragraph);
	expect(before.top).toBeGreaterThanOrEqual(0);
	expect(before.top).toBeLessThan(60);
	await page.screenshot({
		path: test.info().outputPath('columns-scrolled.png'),
		animations: 'disabled'
	});

	// Narrowing the window switches to stacked: the same paragraph stays on screen.
	await page.setViewportSize({ width: 780, height: 760 });
	await expect(dock).toHaveAttribute('data-question-layout', 'stacked');
	await expect.poll(async () => (await offsets(paragraph)).top).toBeGreaterThanOrEqual(0);
	await expect.poll(async () => (await offsets(paragraph)).top).toBeLessThan(120);
	await page.screenshot({
		path: test.info().outputPath('stacked-after-narrowing.png'),
		animations: 'disabled'
	});

	// And back to columns.
	await page.setViewportSize({ width: 1400, height: 760 });
	await expect(dock).toHaveAttribute('data-question-layout', 'columns');
	await expect.poll(async () => (await offsets(paragraph)).top).toBeGreaterThanOrEqual(0);
	await expect.poll(async () => (await offsets(paragraph)).top).toBeLessThan(120);
	await page.screenshot({
		path: test.info().outputPath('columns-after-widening.png'),
		animations: 'disabled'
	});

	// Scrolling on the phone replaces the paragraph remembered at desktop width.
	await page.setViewportSize({ width: 360, height: 760 });
	await expect(page.getByTestId('phone-heading')).toBeVisible();
	await expect(dock).toHaveAttribute('data-question-layout', 'stacked');
	const next = dock.locator('p', { hasText: /^Paragraph 5\./ });
	await next.evaluate((el) => {
		const scroller = el.closest('[data-dock-scroll-area]')!;
		scroller.dispatchEvent(new Event('touchstart', { bubbles: true }));
		scroller.scrollTop += el.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
	});
	await settle();
	await page.setViewportSize({ width: 1400, height: 760 });
	await expect(dock).toHaveAttribute('data-question-layout', 'columns');
	await expect.poll(async () => Math.abs((await offsets(next)).top)).toBeLessThan(120);

	// A focused option stays focused and visible across the switch.
	await page.keyboard.press('Tab');
	const focused = page.locator(':focus');
	await expect(focused).toHaveAttribute('data-question-row', '0');
	await page.setViewportSize({ width: 780, height: 760 });
	await expect(dock).toHaveAttribute('data-question-layout', 'stacked');
	await expect(focused).toHaveAttribute('data-question-row', '0');
	await expect.poll(async () => (await offsets(focused)).top).toBeGreaterThanOrEqual(0);
	await expect.poll(async () => (await offsets(focused)).bottom).toBeGreaterThanOrEqual(0);
	await page.screenshot({
		path: test.info().outputPath('stacked-focus-kept.png'),
		animations: 'disabled'
	});
});
