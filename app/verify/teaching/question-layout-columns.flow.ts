import type { Locator } from '@playwright/test';
import { test, expect } from '../fixtures';
import { startLesson } from '../questions';

test.use({
	script: 'verify/scripts/question-columns.json',
	viewport: { width: 1280, height: 900 }
});

/** The width once the dock's 120 ms widening has finished. */
async function settledWidth(element: Locator) {
	let last = -1;
	await expect
		.poll(async () => {
			const width = (await element.boundingBox())!.width;
			const same = width === last;
			last = width;
			return same;
		})
		.toBe(true);
	return last;
}

test('question-layout-columns', async ({ page }) => {
	await startLesson(page);
	const dock = page.getByTestId('question-dock');
	await expect(dock).toHaveAttribute('data-question-layout', 'columns');
	const grid = dock.getByTestId('question-columns');
	const [left, right] = [grid.locator('> *').nth(0), grid.locator('> *').nth(1)];
	await expect(left).toContainText('delivery company');
	await expect(left.getByRole('radio')).toHaveCount(0);
	await expect(right.getByRole('radio')).toHaveCount(4);
	// Confidence scrolls with the options, in the answer column's one scroller.
	await expect(right.getByTestId('confidence-slider')).toBeVisible();
	await expect(
		right.locator('[data-dock-scroll-area]').getByTestId('confidence-slider')
	).toHaveCount(1);
	// "Your thinking" is full width below the columns.
	await expect(grid.getByRole('textbox', { name: 'Your thinking' })).toHaveCount(0);
	const thinking = dock.getByRole('textbox', { name: 'Your thinking' });
	await expect(thinking).toBeVisible();
	await settledWidth(dock);
	const card = (await dock.boundingBox())!;
	const field = (await thinking.boundingBox())!;
	expect(field.width).toBeGreaterThan(card.width * 0.9);
	expect(card.width).toBeGreaterThan(900);
	const answerBox = (await right.boundingBox())!;
	expect(answerBox.x).toBeGreaterThan(card.x + card.width / 2);
	await page.screenshot({
		path: test.info().outputPath('dock-columns.png'),
		animations: 'disabled'
	});

	// Typing and selecting never change the arrangement or the width.
	await right.getByRole('radio', { name: /arbitrarily worse/ }).click();
	await thinking.fill('One bad late choice forces a long last leg.');
	await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(resolve)));
	await expect(dock).toHaveAttribute('data-question-layout', 'columns');
	expect((await dock.boundingBox())!.width).toBe(card.width);
	await dock.getByRole('button', { name: 'Submit answer' }).click();

	// The answered card in the transcript uses the same rule at the transcript width.
	const answered = page.getByTestId('answered-card');
	await expect(answered).toBeVisible();
	await expect(answered).toHaveAttribute('data-question-layout', 'columns');
	await expect(answered.getByTestId('answered-confidence')).toBeVisible();
	await answered.scrollIntoViewIfNeeded();
	await answered.screenshot({
		path: test.info().outputPath('answered-columns.png'),
		animations: 'disabled'
	});
	await page.screenshot({
		path: test.info().outputPath('after-answer.png'),
		animations: 'disabled'
	});
});
