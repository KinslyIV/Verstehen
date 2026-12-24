import { test, expect } from '../fixtures';
import { selectOption, startLesson } from '../questions';

test.use({ script: 'verify/scripts/assessment-correction.json' });

test('assessment-correction', async ({ page }) => {
	await startLesson(page);
	await selectOption(page, 'Zero');
	await page.getByRole('button', { name: 'Submit answer' }).click();
	const card = page.getByTestId('answered-card');
	await expect(card).toContainText('Assessment withdrawn');
	await expect(page.getByText('I marked your answer incorrectly. Zero was right.')).toBeVisible();
	await expect(
		page.getByText('The key confused a horizontal line with a diagonal.', { exact: true })
	).toHaveCount(2);
	await page.reload();
	await expect(card.getByTestId('assessment-correction')).toContainText('The slope is zero');
	await expect(card).toContainText('The key confused');
	await expect(card.getByLabel('Incorrect selection')).toHaveCount(0);
	await expect(card.getByLabel('Correct option')).toHaveCount(0);
	await expect(card.getByTestId('answered-option-tag')).toHaveText('Your answer');
	await card.getByText('Original answer key (withdrawn)').click();
	await expect(card.getByText('The original key assumed a rise of one.')).toBeVisible();
	await card.screenshot({ path: test.info().outputPath('corrected.png'), animations: 'disabled' });
});
