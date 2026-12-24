import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/composer-drafts.json' });

test('composer-drafts', async ({ page }) => {
	await page.goto('/');
	const composer = page.getByRole('textbox', { name: 'What do you want to learn?' });
	await composer.fill('Teach me derivatives');

	// Reloading the new-session screen preserves the unsent draft.
	await page.reload();
	await expect(composer).toContainText('Teach me derivatives');

	// Starting the session sends the prompt and clears the new-session draft.
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page).toHaveURL(/\/session\/[^/]+$/);
	const firstUrl = page.url();
	await expect(page.getByText('Let us begin with derivatives.')).toBeVisible();

	// Type an unsent draft in lesson 1.
	await composer.fill('Wait, how does the **chain rule** work here?');

	// Navigate to New session: the new-session composer starts empty.
	await page.getByRole('link', { name: 'New session' }).click();
	await expect(page).toHaveURL(/\/session\/new/);
	await expect(composer).toHaveText('');

	// Start lesson 2 and type a different draft there.
	await composer.fill('Teach me integrals');
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page).toHaveURL(/\/session\/(?!new(?:$|\?))[^/?]+$/);
	await expect(page).not.toHaveURL(firstUrl);
	const secondUrl = page.url();
	await expect(page.getByText('Let us explore integrals next.')).toBeVisible();
	await composer.fill('Draft for integrals');

	// Switch back to lesson 1: its draft is restored.
	await page.goto(firstUrl);
	await expect(composer).toContainText('Wait, how does the chain rule work here?');
	await expect(composer.locator('strong')).toHaveText('chain rule');

	// Reloading (simulating closing and reopening the app) preserves lesson 1's draft.
	await page.reload();
	await expect(composer).toContainText('Wait, how does the chain rule work here?');
	await page.screenshot({
		path: test.info().outputPath('restored-draft-after-reload.png'),
		animations: 'disabled'
	});

	// Switching to lesson 2 still has lesson 2's draft.
	await page.goto(secondUrl);
	await expect(composer).toContainText('Draft for integrals');

	// Return to lesson 1, send the draft, and confirm it clears across reload.
	await page.goto(firstUrl);
	await expect(composer).toContainText('Wait, how does the chain rule work here?');
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page.getByText('Great follow-up question about the chain rule.')).toBeVisible();
	await expect(composer).toHaveText('');
	await page.reload();
	await expect(composer).toHaveText('');
});
