import type { Locator, Page } from '@playwright/test';
import { expect } from './fixtures';

export async function startLesson(page: Page, prompt = 'Teach me about derivatives') {
	await page.goto('/');
	await page.getByRole('textbox', { name: 'What do you want to learn?' }).fill(prompt);
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page).toHaveURL(/\/session\/[^/]+$/);
}

export async function expectSubmitInsideDock(dock: Locator) {
	const submit = dock.getByRole('button', { name: /^Submit / });
	await expect(submit).toBeInViewport({ ratio: 1 });
	const card = (await dock.boundingBox())!;
	const button = (await submit.boundingBox())!;
	expect(button.x).toBeGreaterThanOrEqual(card.x);
	expect(button.x + button.width).toBeLessThanOrEqual(card.x + card.width);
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

/** Pastes a freshly drawn PNG into a dock field, as a clipboard screenshot arrives. */
export async function pasteImage(field: Locator, color = '#2563eb') {
	await field.evaluate(async (element, fill) => {
		const canvas = document.createElement('canvas');
		canvas.width = 160;
		canvas.height = 100;
		const context = canvas.getContext('2d')!;
		context.fillStyle = fill;
		context.fillRect(0, 0, 160, 100);
		const blob = await new Promise<Blob>((done) => canvas.toBlob((made) => done(made!)));
		const transfer = new DataTransfer();
		transfer.items.add(new File([blob], 'screenshot.png', { type: 'image/png' }));
		element.dispatchEvent(
			new ClipboardEvent('paste', { clipboardData: transfer, bubbles: true, cancelable: true })
		);
	}, color);
}
