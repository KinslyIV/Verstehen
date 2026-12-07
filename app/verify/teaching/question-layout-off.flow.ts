import { test, expect } from '../fixtures';
import { startLesson } from '../questions';

test.use({
	script: 'verify/scripts/question-columns.json',
	viewport: { width: 1280, height: 900 }
});

test('question-layout-off', async ({ page }) => {
	await page.goto('/settings');
	const adapt = page.getByRole('switch', { name: 'Adapt question layout' });
	await expect(adapt).toBeChecked();
	await adapt.click();
	await expect(adapt).not.toBeChecked();
	await page.reload();
	await expect(adapt).not.toBeChecked();
	await page.screenshot({
		path: test.info().outputPath('settings-off.png'),
		animations: 'disabled'
	});

	await startLesson(page);
	const dock = page.getByTestId('question-dock');
	await expect(dock).toContainText('delivery company');
	await expect(dock).toHaveAttribute('data-question-layout', 'stacked');
	await expect(dock.getByTestId('question-columns')).toHaveCount(0);
	await expect(dock.getByRole('radio')).toHaveCount(4);
	// The card keeps today's width: the 48rem dock less its padding.
	await expect.poll(async () => (await dock.boundingBox())!.width).toBe(720);
	await page.screenshot({
		path: test.info().outputPath('dock-adaptation-off.png'),
		animations: 'disabled'
	});
	await dock.getByRole('radio', { name: /arbitrarily worse/ }).click();
	await dock.getByRole('button', { name: 'Submit answer' }).click();
	const answered = page.getByTestId('answered-card');
	await expect(answered).toBeVisible();
	await expect(answered).toHaveAttribute('data-question-layout', 'stacked');
	await answered.screenshot({
		path: test.info().outputPath('answered-stacked.png'),
		animations: 'disabled'
	});
});
