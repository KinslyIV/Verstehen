import type { Locator, Page } from '@playwright/test';
import { expect } from './fixtures';

/** Hover a learner action, press its Revert, and wait until the dialog lists what is lost. */
export async function openRevert(page: Page, action: Locator): Promise<Locator> {
	await action.hover();
	await action.getByTestId('revert-button').click();
	const dialog = page.getByTestId('revert-dialog');
	await expect(dialog.getByTestId('revert-losses')).toBeVisible();
	return dialog;
}

export async function confirmRevert(dialog: Locator) {
	await dialog.getByRole('button', { name: 'Revert', exact: true }).click();
	await expect(dialog).toHaveCount(0);
}

/** The `group/revert` wrapper around a card, line, or message. */
export function revertible(content: Locator): Locator {
	return content.locator('xpath=ancestor-or-self::*[contains(@class,"group/revert")][1]');
}
