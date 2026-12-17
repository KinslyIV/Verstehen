import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/markdown-composer.json' });

test('markdown-composer', async ({ page }) => {
	await page.goto('/');
	const composer = page.getByRole('textbox', { name: 'What do you want to learn?' });
	await composer.click();
	await page.keyboard.type('Teach me the **chain rule** with `f(g(x))`');
	await page.keyboard.press('Shift+Enter');
	await page.keyboard.type('- outer derivative');
	await page.keyboard.press('Enter');
	await page.keyboard.type('times the inner one');
	await expect(composer.locator('strong')).toHaveText('chain rule');
	await expect(composer.locator('code')).toHaveText('f(g(x))');
	await expect(composer.locator('li')).toHaveCount(2);
	await expect(page).toHaveURL(/\/$/);
	await page.screenshot({
		path: test.info().outputPath('composer-live-markdown.png'),
		animations: 'disabled'
	});

	await page.keyboard.press('Control+Enter');
	await expect(page).toHaveURL(/\/session\/[^/]+$/);
	await expect(page.getByText('Which part of the chain rule', { exact: false })).toBeVisible();
	const bubble = page.locator('[data-slot="bubble"]').first();
	await expect(bubble.locator('strong')).toHaveText('chain rule');
	await expect(bubble.locator('code')).toHaveText('f(g(x))');
	await expect(bubble.locator('li')).toHaveText(['outer derivative', 'times the inner one']);
	await expect(page.getByRole('textbox', { name: 'What do you want to learn?' })).toHaveText('');
	await page.screenshot({
		path: test.info().outputPath('learner-markdown-bubble.png'),
		animations: 'disabled'
	});
});
