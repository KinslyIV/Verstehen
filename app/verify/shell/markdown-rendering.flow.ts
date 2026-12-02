import { test, expect } from '../fixtures';
test.use({ script: 'verify/scripts/markdown.json' });
test(`markdown-rendering`, async ({ page }, testInfo) => {
	await page.setViewportSize({ width: 1280, height: 1280 });
	await page.goto('/');
	await page
		.getByRole('textbox', { name: 'What do you want to learn?' })
		.fill('Show **plain learner text**');
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page).toHaveURL(/\/session\/[^/]+$/);
	await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeVisible();
	await expect(page.locator('.katex').first()).toBeVisible();
	await expect(page.locator('pre code')).toContainText('const rate');
	const diagram = page.getByTestId('md-mermaid');
	await expect(diagram.locator('svg.pele-flowchart')).toBeVisible();
	await diagram.getByRole('button', { name: 'Expand diagram' }).click();
	await expect(diagram).toHaveAttribute('data-mermaid-focus', '');
	await page.keyboard.press('Escape');
	await expect(diagram).not.toHaveAttribute('data-mermaid-focus');
	await diagram.screenshot({ path: testInfo.outputPath('diagram.png') });
	await page.getByRole('heading', { name: 'Understanding change' }).scrollIntoViewIfNeeded();
});
