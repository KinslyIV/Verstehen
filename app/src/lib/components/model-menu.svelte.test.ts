import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page, userEvent } from 'vitest/browser';
import type { ModelCatalog } from '#lib/api/client.js';
import { favoriteModels } from '#lib/models/favorites.svelte.js';
import { testCatalog, testCodexAccount } from '#lib/models/test-fixtures.js';
import ModelMenu from './model-menu.svelte';

beforeEach(() => {
	favoriteModels.clear();
});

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
const account = (name: string) => page.getByRole('group', { name, exact: true });
const modelButton = (name: string) => page.getByRole('button', { name, exact: true });

test('a_chat_session_menu_lists_antigravity_and_picking_its_model_reports_the_pick', async () => {
	const onpick = vi.fn();
	await render(ModelMenu, { catalog, kind: 'chat', ontab: vi.fn(), onpick });
	await account('Google Antigravity').getByRole('button', { name: 'Gemini 4 Neon' }).click();
	expect(onpick).toHaveBeenCalledWith({
		account: 'antigravity',
		model: 'gemini-4-neon',
		thinking_level: 'low'
	});
});

test('lessons_and_the_settings_menu_list_antigravity', async () => {
	for (const kind of ['teach', 'practice', undefined] as const) {
		const screen = await render(ModelMenu, { catalog, kind, ontab: vi.fn(), onpick: vi.fn() });
		await expect.element(account('Scripted model')).toBeVisible();
		await expect.element(account('Google Antigravity')).toBeVisible();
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
		await expect.element(account('Google Antigravity')).not.toBeInTheDocument();
		screen.unmount();
	}
});

test('the_menu_has_no_use_for_new_sessions_button_and_keeps_scope_and_refresh_status', async () => {
	const props = {
		catalog,
		pick: { account: 'antigravity', model: 'gemini-4-neon', thinking_level: 'low' as const },
		ontab: vi.fn(),
		onpick: vi.fn(),
		scope: 'This session only'
	};
	const screen = await render(ModelMenu, props);
	await expect.element(page.getByTestId('model-scope')).toHaveTextContent('This session only');
	await expect.element(page.getByRole('status')).not.toBeInTheDocument();
	await expect
		.element(page.getByRole('button', { name: /for new sessions/ }))
		.not.toBeInTheDocument();
	await screen.rerender({ ...props, refreshing: true });
	await expect.element(page.getByRole('status')).toHaveTextContent('Refreshing models…');
});

test('starring_models_pins_them_first_in_favorites_persists_locally_and_unstars_back', async () => {
	const onpick = vi.fn();
	const screen = await render(ModelMenu, { catalog, kind: 'chat', ontab: vi.fn(), onpick });
	await expect.element(account('Favorites')).not.toBeInTheDocument();

	await page
		.getByRole('button', { name: 'Add Gemini 4 Neon (Google Antigravity) to favorites' })
		.click();
	const favs = account('Favorites');
	await expect.element(favs).toBeVisible();
	await expect.element(favs.getByRole('button', { name: /^Gemini 4 Neon/ })).toBeVisible();
	await expect
		.element(
			page.getByRole('button', { name: 'Remove Gemini 4 Neon (Google Antigravity) from favorites' })
		)
		.toHaveFocus();
	await expect.element(account('Google Antigravity')).not.toBeInTheDocument();

	// Keyboard walk starts at the favorite model first.
	const search = page.getByRole('searchbox', { name: 'Search models' });
	await search.click();
	await userEvent.keyboard('{ArrowDown}');
	await expect.element(favs.getByRole('button', { name: /^Gemini 4 Neon/ })).toHaveFocus();

	// Favorites persist in localStorage across reload.
	screen.unmount();
	favoriteModels.reload();
	await render(ModelMenu, { catalog, kind: 'chat', ontab: vi.fn(), onpick });
	await expect
		.element(account('Favorites').getByRole('button', { name: /^Gemini 4 Neon/ }))
		.toBeVisible();

	// Unstarring returns the model to its account group and keeps focus on the toggle.
	await page
		.getByRole('button', { name: 'Remove Gemini 4 Neon (Google Antigravity) from favorites' })
		.click();
	await expect.element(account('Favorites')).not.toBeInTheDocument();
	await expect
		.element(account('Google Antigravity').getByRole('button', { name: 'Gemini 4 Neon' }))
		.toBeVisible();
	await expect
		.element(
			page.getByRole('button', { name: 'Add Gemini 4 Neon (Google Antigravity) to favorites' })
		)
		.toHaveFocus();
});

test('codex_is_listed_in_every_slot_and_vision_hides_its_text_models', async () => {
	const withCodex: ModelCatalog = { ...catalog, accounts: [...catalog.accounts, testCodexAccount] };
	for (const tab of ['strong', 'cheap', 'vision'] as const) {
		const onpick = vi.fn();
		const screen = await render(ModelMenu, { catalog: withCodex, tab, ontab: vi.fn(), onpick });
		const codex = account('Codex');
		expect(codex.getByRole('button', { name: 'GPT Fake Text', exact: true }).all()).toHaveLength(
			tab === 'vision' ? 0 : 1
		);
		await codex.getByRole('button', { name: 'GPT Fake', exact: true }).click();
		expect(onpick).toHaveBeenCalledWith({
			account: 'codex',
			model: 'gpt-fake',
			thinking_level: 'medium'
		});
		screen.unmount();
	}
});

test('search_matches_models_across_accounts_by_model_or_account_name', async () => {
	const withCodex: ModelCatalog = { ...catalog, accounts: [...catalog.accounts, testCodexAccount] };
	await render(ModelMenu, { catalog: withCodex, ontab: vi.fn(), onpick: vi.fn() });
	const search = page.getByRole('searchbox', { name: 'Search models' });
	await search.fill('fake text');
	await expect.element(modelButton('GPT Fake Text')).toBeVisible();
	expect(page.getByRole('button', { name: 'GPT Fake', exact: true }).all()).toHaveLength(0);
	await expect.element(account('Scripted model')).not.toBeInTheDocument();
	await search.fill('antigravity');
	await expect.element(modelButton('Gemini 4 Neon')).toBeVisible();
	await expect.element(account('Codex')).not.toBeInTheDocument();
	await search.fill('nothing like this');
	await expect.element(page.getByText('No models match.')).toBeVisible();
});

test('the_same_model_name_in_two_accounts_picks_the_right_account', async () => {
	const twin: ModelCatalog['accounts'][number] = {
		...testCodexAccount,
		account: { ...testCodexAccount.account, id: 'codex-2', label: 'Codex work' }
	};
	const onpick = vi.fn();
	const twins: ModelCatalog = { ...catalog, accounts: [testCodexAccount, twin] };
	await render(ModelMenu, {
		catalog: twins,
		pick: { account: 'codex', model: 'gpt-fake', thinking_level: 'medium' },
		ontab: vi.fn(),
		onpick
	});
	await expect
		.element(account('Codex').getByRole('button', { name: 'GPT Fake', exact: true }))
		.toHaveAttribute('aria-pressed', 'true');
	const other = account('Codex work').getByRole('button', { name: 'GPT Fake', exact: true });
	await expect.element(other).toHaveAttribute('aria-pressed', 'false');
	await other.click();
	expect(onpick).toHaveBeenCalledWith({
		account: 'codex-2',
		model: 'gpt-fake',
		thinking_level: 'medium'
	});
});

test('thinking_levels_are_buttons_for_the_model_and_hidden_without_levels', async () => {
	const onpick = vi.fn();
	const pick = { account: 'fake', model: 'fake', thinking_level: 'medium' as const };
	const screen = await render(ModelMenu, { catalog, pick, ontab: vi.fn(), onpick });
	const levels = page.getByRole('group', { name: 'Thinking levels' });
	await expect
		.element(levels.getByRole('button', { name: 'Medium' }))
		.toHaveAttribute('aria-pressed', 'true');
	await levels.getByRole('button', { name: 'High' }).click();
	expect(onpick).toHaveBeenCalledWith({ ...pick, thinking_level: 'high' });
	const noLevels: ModelCatalog = {
		...catalog,
		accounts: [
			{
				...catalog.accounts[0],
				models: [{ ...catalog.accounts[0].models[0], thinking_levels: [] }]
			}
		]
	};
	await screen.rerender({ catalog: noLevels, pick: { ...pick, thinking_level: null } });
	await expect.element(levels).not.toBeInTheDocument();
});

test('arrow_keys_walk_from_search_to_models_and_enter_picks_the_first_match', async () => {
	const onpick = vi.fn();
	await render(ModelMenu, { catalog, ontab: vi.fn(), onpick });
	const search = page.getByRole('searchbox', { name: 'Search models' });
	await search.fill('title');
	await userEvent.keyboard('{Enter}');
	expect(onpick).toHaveBeenCalledWith({
		account: 'fake',
		model: 'fake-title',
		thinking_level: 'low'
	});
	await search.fill('');
	await search.click();
	await userEvent.keyboard('{ArrowDown}');
	await expect.element(modelButton('Scripted teacher')).toHaveFocus();
	await userEvent.keyboard('{ArrowUp}');
	await expect.element(search).toHaveFocus();
});
