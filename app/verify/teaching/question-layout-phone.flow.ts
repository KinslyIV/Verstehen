import { test, expect } from '../fixtures';
import { expectSubmitInsideDock, startLesson } from '../questions';

test.use({
	script: 'verify/scripts/question-columns.json',
	viewport: { width: 360, height: 780 },
	isMobile: true,
	hasTouch: true
});

test('question-layout-phone', async ({ page }) => {
	await startLesson(page);
	const dock = page.getByTestId('question-dock');
	await expect(dock).toHaveAttribute('data-question-layout', 'stacked');
	const option = dock.getByRole('radio', { name: /arbitrarily worse/ });
	await option.tap();
	await expect(option).toHaveAttribute('aria-checked', 'true');
	const thinking = 'A late stop can be much farther away.';
	await dock.getByRole('textbox', { name: 'Your thinking' }).fill(thinking);
	await expectSubmitInsideDock(dock);
	const attachBox = (await dock.getByTestId('dock-attach').boundingBox())!;
	const submitBox = (await dock.getByRole('button', { name: 'Submit answer' }).boundingBox())!;
	expect(Math.abs(attachBox.y - submitBox.y)).toBeLessThanOrEqual(4);
	await page.screenshot({ path: test.info().outputPath('phone-dock.png'), animations: 'disabled' });
	await dock.getByRole('button', { name: 'Collapse question' }).tap();
	await expect(dock).toBeHidden();
	const bar = page.getByTestId('question-dock-bar');
	await expect(bar).toBeVisible();
	await expect(
		page.getByRole('region', { name: 'Conversation' }).getByText('Teach me about derivatives')
	).toBeInViewport();
	await page.screenshot({
		path: test.info().outputPath('phone-collapsed.png'),
		animations: 'disabled'
	});
	await bar.tap();
	await expect(dock).toBeVisible();
	await expect(option).toHaveAttribute('aria-checked', 'true');
	await expect(dock.getByRole('textbox', { name: 'Your thinking' })).toHaveText(thinking);
	await dock.getByRole('button', { name: 'Submit answer' }).tap();
	const answered = page.getByTestId('answered-card');
	await expect(answered).toHaveAttribute('data-question-layout', 'stacked');
	await expect(answered).toContainText(thinking);
	await expect(answered.getByTestId('answered-confidence')).toBeVisible();
	await answered.scrollIntoViewIfNeeded();
	expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
	await page.screenshot({
		path: test.info().outputPath('phone-answer.png'),
		animations: 'disabled'
	});
});
