import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import type { ModelCatalog } from '#lib/api/client.js';
import { testCatalog, testCodexAccount } from '#lib/models/test-fixtures.js';
import ModelMenu from './model-menu.svelte';

const catalog: ModelCatalog = {
	...testCatalog,
	accounts: [
		...testCatalog.accounts,
		{
			account: {
				id: 'antigravity',
				kind: 'antigravity',
				label: 'Google Antigravity',
				state: 'ready',
				session_kinds: ['chat', 'teach', 'practice']
			},
			models: [
				{
					id: 'gemini-4-neon',
					name: 'Gemini 4 Neon',
					thinking_levels: ['low', 'high'],
					default_thinking_level: 'low',
					priced: false,
					accepts_images: true
				}
			]
		}
	]
};
const accountButton = (name: string) => page.getByRole('button', { name, exact: true });

test('a_chat_session_menu_lists_antigravity_and_picking_its_model_reports_the_pick', async () => {
	const onpick = vi.fn();
	await render(ModelMenu, { catalog, kind: 'chat', ontab: vi.fn(), onpick });
	await accountButton('Google Antigravity').click();
	await page.getByRole('button', { name: 'Gemini 4 Neon', exact: true }).click();
	expect(onpick).toHaveBeenCalledWith({
		account: 'antigravity',
		model: 'gemini-4-neon',
		thinking_level: 'low'
	});
});

test('lessons_and_the_settings_menu_list_antigravity', async () => {
	for (const kind of ['teach', 'practice', undefined] as const) {
		const screen = await render(ModelMenu, { catalog, kind, ontab: vi.fn(), onpick: vi.fn() });
		await expect.element(accountButton('Scripted model')).toBeVisible();
		await expect.element(accountButton('Google Antigravity')).toBeVisible();
		screen.unmount();
	}
});

test('the_cheap_and_vision_tabs_never_list_antigravity', async () => {
	for (const tab of ['cheap', 'vision'] as const) {
		const screen = await render(ModelMenu, {
			catalog,
			kind: 'chat',
			tab,
			ontab: vi.fn(),
			onpick: vi.fn()
		});
		await expect.element(accountButton('Google Antigravity')).not.toBeInTheDocument();
		screen.unmount();
	}
});

test('an_antigravity_pick_has_no_empty_footer_but_keeps_refresh_status', async () => {
	const props = {
		catalog,
		kind: 'chat' as const,
		pick: { account: 'antigravity', model: 'gemini-4-neon', thinking_level: 'low' as const },
		ontab: vi.fn(),
		onpick: vi.fn()
	};
	const screen = await render(ModelMenu, props);
	await expect.element(page.getByRole('status')).not.toBeInTheDocument();
	await expect
		.element(page.getByRole('button', { name: 'Set as default' }))
		.not.toBeInTheDocument();
	await screen.rerender({ ...props, refreshing: true });
	await expect.element(page.getByRole('status')).toHaveTextContent('Refreshing models…');
});

test('antigravity_main_selection_can_be_saved_as_default', async () => {
	const ondefault = vi.fn();
	await render(ModelMenu, {
		catalog,
		pick: { account: 'antigravity', model: 'gemini-4-neon', thinking_level: 'low' },
		ontab: vi.fn(),
		onpick: vi.fn(),
		ondefault
	});
	await page.getByRole('button', { name: 'Set as default' }).click();
	expect(ondefault).toHaveBeenCalledOnce();
	await expect.element(page.getByRole('status')).toHaveTextContent('');
});

test('codex_is_listed_in_every_slot_and_vision_hides_its_text_models', async () => {
	const withCodex: ModelCatalog = { ...catalog, accounts: [...catalog.accounts, testCodexAccount] };
	for (const tab of ['strong', 'cheap', 'vision'] as const) {
		const onpick = vi.fn();
		const screen = await render(ModelMenu, { catalog: withCodex, tab, ontab: vi.fn(), onpick });
		await accountButton('Codex').click();
		expect(accountButton('GPT Fake Text').all()).toHaveLength(tab === 'vision' ? 0 : 1);
		await accountButton('GPT Fake').click();
		expect(onpick).toHaveBeenCalledWith({
			account: 'codex',
			model: 'gpt-fake',
			thinking_level: 'medium'
		});
		screen.unmount();
	}
});
