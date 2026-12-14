import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/session-stats.json' });

test('session-stats', async ({ page }) => {
	await page.goto('/');
	await page
		.getByRole('textbox', { name: 'What do you want to learn?' })
		.fill('How does prompt caching work?');
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page).toHaveURL(/\/session\/[^/]+$/);
	await expect(page.getByText('Let us explore cache warming.', { exact: false })).toBeVisible();
	await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeVisible();

	await page
		.getByRole('textbox', { name: 'What do you want to learn?' })
		.fill('It reuses matching prompt prefixes.');
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page.getByText('Keeping the prompt prefix stable', { exact: false })).toBeVisible();
	await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeVisible();

	const summary = page.getByTestId('stats-summary');
	await expect(summary).toContainText('2.9k');
	await summary.click();

	const detail = page.getByTestId('stats-detail');
	await expect(detail).toBeVisible();
	await expect(detail.getByTestId('stats-cache-hit-rate')).toContainText('51.1%');

	const turnRates = detail.getByTestId('stats-turn-cache-hit');
	await expect(turnRates).toHaveCount(2);
	await expect(turnRates.nth(0)).toHaveText('0.0%');
	await expect(turnRates.nth(1)).toHaveText('92.0%');

	await page.screenshot({
		path: test.info().outputPath('stats-popover-per-turn-cache.png'),
		animations: 'disabled'
	});
});
