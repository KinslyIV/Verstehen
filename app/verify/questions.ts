import type { Page } from '@playwright/test';
import { expect } from './fixtures';

export async function startLesson(page: Page, prompt = 'Teach me about derivatives') {
	await page.goto('/');
	await page.getByRole('textbox', { name: 'What do you want to learn?' }).fill(prompt);
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page).toHaveURL(/\/session\/[^/]+$/);
}

/** A dock option's accessible name: its label, after the letter on single-select questions. */
export function optionName(label: string): RegExp {
	return new RegExp(`^(?:[A-Z]\\. )?${label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`);
}

export async function selectOption(page: Page, label: string) {
	await page.getByRole('radio', { name: optionName(label) }).click();
	await expect(page.getByRole('radio', { name: optionName(label) })).toHaveAttribute(
		'aria-checked',
		'true'
	);
}
