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
	const exponent = diagram.locator('math msup');
	const fraction = diagram.locator('math mfrac');
	await expect(exponent).toBeVisible();
	await expect(fraction).toBeVisible();
	await diagram.getByRole('button', { name: 'Expand diagram' }).click();
	await expect(diagram).toHaveAttribute('data-mermaid-focus', '');
	await page.keyboard.press('Escape');
	await expect(diagram).not.toHaveAttribute('data-mermaid-focus');
	await expect(page.locator('html')).toHaveClass(/dark/);
	await diagram.screenshot({ path: testInfo.outputPath('diagram-dark.png') });

	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	const settings = page.getByTestId('settings-dialog');
	await settings.getByRole('button', { name: 'Appearance', exact: true }).click();
	await settings.getByRole('button', { name: 'Light', exact: true }).click();
	await page.keyboard.press('Escape');
	await expect(settings).toBeHidden();
	await expect(page.locator('html')).not.toHaveClass(/dark/);
	await expect(exponent).toBeVisible();
	await expect(fraction).toBeVisible();
	await diagram.screenshot({ path: testInfo.outputPath('diagram-light.png') });
	await page.getByRole('heading', { name: 'Understanding change' }).scrollIntoViewIfNeeded();
});
