import type { BrowserContext, Page } from '@playwright/test';
import { expect } from './fixtures';

/** Opens the learner's tablet from the session's Drawing Pad link and waits until it listens. */
export async function openPad(page: Page, context: BrowserContext): Promise<Page> {
	await page.getByTestId('plugin-action-drawing-pad:session-drawing-pad').click();
	const dialog = page.getByRole('dialog', { name: 'Drawing Pad' });
	await expect(dialog.locator('[data-url]')).toHaveValue(/token=.+/);
	const url = await dialog.locator('[data-url]').inputValue();
	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();
	const tablet = await context.newPage();
	await tablet.setViewportSize({ width: 1180, height: 820 });
	const stream = tablet.waitForResponse((response) => response.url().includes('/api/events'));
	await tablet.goto(url);
	expect((await stream).ok()).toBe(true);
	return tablet;
}
