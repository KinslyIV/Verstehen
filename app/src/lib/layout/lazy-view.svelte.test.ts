import { createRawSnippet } from 'svelte';
import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import LazyView from './lazy-view.svelte';

const { settleOpenNotes } = vi.hoisted(() => ({ settleOpenNotes: vi.fn(async () => true) }));
vi.mock('#lib/files/notes.svelte.js', () => ({ settleOpenNotes }));

const children = createRawSnippet((view: () => string) => ({
	render: () => `<p>${view()}</p>`
}));

test('a view that fails to load says so, offers a reload and is asked for again', async () => {
	const logged = vi.spyOn(console, 'error').mockImplementation(() => {});
	const load = vi
		.fn<() => Promise<{ default: string }>>()
		.mockRejectedValueOnce(new Error('offline'))
		.mockResolvedValue({ default: 'The panel' });

	const failed = await render(LazyView<string>, { load, children });
	await expect.element(page.getByText("This view couldn't be loaded.")).toBeVisible();
	await expect.element(page.getByRole('button', { name: 'Reload' })).toBeVisible();
	await failed.unmount();

	await render(LazyView<string>, { load, children });
	await expect.element(page.getByText('The panel')).toBeVisible();
	expect(page.getByRole('alert').query()).toBeNull();
	logged.mockRestore();
});

test('a loaded view renders at once on the next mount', async () => {
	const load = vi.fn(async () => ({ default: 'Loaded once' }));

	const first = await render(LazyView<string>, { load, children });
	await expect.element(page.getByText('Loaded once')).toBeVisible();
	await first.unmount();

	await render(LazyView<string>, { load, children });
	expect(page.getByText('Loaded once').query()).not.toBeNull();
	expect(load).toHaveBeenCalledTimes(1);
});

test('reload stays on the page while a note could not be saved', async () => {
	const logged = vi.spyOn(console, 'error').mockImplementation(() => {});
	settleOpenNotes.mockResolvedValueOnce(false);
	const load = vi.fn(() => Promise.reject(new Error('offline')));

	await render(LazyView<string>, { load, children });
	await page.getByRole('button', { name: 'Reload' }).click();
	await expect.element(page.getByRole('alert')).toMatchTextContent(/A note couldn't be saved/);
	logged.mockRestore();
});
