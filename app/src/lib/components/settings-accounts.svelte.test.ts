import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import { models } from '#lib/models/catalog.svelte.js';
import { testCatalog, testSettings } from '#lib/models/test-fixtures.js';
import SettingsAccounts from './settings-accounts.svelte';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getModels: vi.fn(),
	refreshModels: vi.fn(),
	getSettings: vi.fn(),
	updateSettings: vi.fn(),
	listChatGPTAccounts: vi.fn(),
	getClaudeCode: vi.fn()
}));
const antigravity = (state: string, reason?: string): api.ModelCatalog['accounts'][number] => ({
	account: {
		id: 'antigravity',
		kind: 'antigravity',
		label: 'Google Antigravity',
		state,
		reason,
		session_kinds: ['chat', 'teach', 'practice']
	},
	models: []
});
const withAntigravity = (...accounts: api.ModelCatalog['accounts']) => ({
	...structuredClone(testCatalog),
	accounts: [...structuredClone(testCatalog).accounts, ...accounts]
});

beforeEach(() => {
	vi.clearAllMocks();
	models.reset();
	vi.mocked(api.refreshModels).mockResolvedValue(undefined);
	vi.mocked(api.listChatGPTAccounts).mockResolvedValue([]);
	vi.mocked(api.getClaudeCode).mockResolvedValue({
		state: 'tested',
		minimum_version: '2.1.259',
		tested_version: '2.1.327'
	});
	vi.mocked(api.getSettings).mockResolvedValue(structuredClone(testSettings));
	vi.mocked(api.updateSettings).mockImplementation(async (update) =>
		update(structuredClone(testSettings))
	);
});

test('the_antigravity_account_shows_its_state_and_why_it_cannot_be_used', async () => {
	vi.mocked(api.getModels).mockResolvedValue(
		withAntigravity(antigravity('not_installed', 'Install Google Antigravity (agy).'))
	);
	await render(SettingsAccounts);
	const section = page.getByRole('region', { name: 'Antigravity account' });
	await expect.element(section.getByText('Not installed')).toBeVisible();
	await expect.element(section.getByText('Teaching, Practice, and Chat sessions')).toBeVisible();
	await expect.element(section.getByText('Install Google Antigravity (agy).')).toBeVisible();
});

test('there_is_no_antigravity_section_when_the_account_is_not_offered', async () => {
	vi.mocked(api.getModels).mockResolvedValue(structuredClone(testCatalog));
	await render(SettingsAccounts);
	await expect.element(page.getByRole('region', { name: 'Claude Code account' })).toBeVisible();
	await expect
		.element(page.getByRole('region', { name: 'Antigravity account' }))
		.not.toBeInTheDocument();
});

test('the_antigravity_background_switch_saves_only_its_own_flag', async () => {
	vi.mocked(api.getModels).mockResolvedValue(withAntigravity(antigravity('ready')));
	await render(SettingsAccounts);
	await page
		.getByRole('region', { name: 'Antigravity account' })
		.getByRole('switch', { name: 'Allow background use' })
		.click();
	expect(api.updateSettings).toHaveBeenCalledOnce();
	const [update] = vi.mocked(api.updateSettings).mock.calls[0];
	expect(update(structuredClone(testSettings)).background).toEqual({
		chatgpt: true,
		claude_code: true,
		antigravity: false
	});
});
