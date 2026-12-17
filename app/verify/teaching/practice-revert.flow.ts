import { test, expect } from '../fixtures';
import { confirmRevert, openRevert, revertible } from '../revert';

test.use({ script: 'verify/scripts/practice-revert.json' });

test('practice-revert', async ({ page }, testInfo) => {
	await page.goto('/session/new?mode=practice');
	await page.getByRole('textbox', { name: 'What do you want to learn?' }).fill('The power rule');
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	const dock = page.getByTestId('practice-dock');
	const field = dock.getByRole('textbox', { name: 'Your thinking' });
	await expect(dock).toContainText('Differentiate');
	await field.fill('Bring down the exponent.');
	await field.press('Enter');
	await expect(page.getByText('Nicely done.')).toBeVisible();
	await page.getByTestId('next-problem').click();
	const next = page.getByTestId('practice-next-line');
	await expect(next).toBeVisible();
	await expect(dock).toContainText('5');

	// Reverting Next would delete the work typed on the new problem; Cancel keeps it.
	await field.fill('Multiply by four.');
	const losing = await openRevert(page, revertible(next));
	await expect(losing.getByTestId('revert-losses')).toContainText(
		'Your unsent work on the problem (text)'
	);
	await page.screenshot({ path: testInfo.outputPath('confirm-next.png'), animations: 'disabled' });
	await losing.getByRole('button', { name: 'Cancel' }).click();
	await expect(losing).toHaveCount(0);
	const bar = page.getByTestId('practice-dock-bar');
	await expect(field.or(bar)).toBeVisible();
	if (await bar.isVisible()) await bar.click();
	await expect(field).toHaveValue('Multiply by four.');

	// A discarded problem reopens.
	await page.keyboard.press('Escape');
	await page
		.getByRole('dialog', { name: 'Discard this problem?' })
		.getByRole('button', { name: 'Discard' })
		.click();
	const discarded = page.getByTestId('problem-dismissed-line');
	await expect(discarded).toBeVisible();
	await expect(dock).toHaveCount(0);
	await page.screenshot({ path: testInfo.outputPath('discarded.png'), animations: 'disabled' });
	await confirmRevert(await openRevert(page, revertible(discarded)));
	await expect(dock).toBeVisible();
	await expect(discarded).toHaveCount(0);

	// Reverting Next offers the next problem again.
	await confirmRevert(await openRevert(page, revertible(next)));
	await expect(next).toHaveCount(0);
	await expect(page.getByTestId('next-problem')).toBeVisible();

	// Reverting the work reopens the first problem with it, and hides the verdict.
	const work = revertible(page.getByTestId('thinking-card'));
	const dialog = await openRevert(page, work);
	await page.screenshot({ path: testInfo.outputPath('confirm-work.png'), animations: 'disabled' });
	await confirmRevert(dialog);
	await expect(field).toHaveValue('Bring down the exponent.');
	await expect(field).toBeFocused();
	await expect(page.getByTestId('conclude-card')).toHaveCount(0);
	await page.screenshot({ path: testInfo.outputPath('work-restored.png'), animations: 'disabled' });
});
