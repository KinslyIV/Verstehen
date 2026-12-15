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
	getClaudeCode: vi.fn(),
	getCodexStatus: vi.fn(),
	startCodexSignIn: vi.fn(),
	getCodexSignInStatus: vi.fn(),
	cancelCodexSignIn: vi.fn(),
	signOutCodex: vi.fn(),
	openExternal: vi.fn()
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
const withAccounts = (...accounts: api.ModelCatalog['accounts']) => ({
	...structuredClone(testCatalog),
	accounts: [...structuredClone(testCatalog).accounts, ...accounts]
});

const codexStatus = (patch: Partial<api.CodexStatus> = {}): api.CodexStatus => ({
	state: 'tested',
	version: '0.177.3',
	minimum_version: '0.177.3',
	tested_version: '0.177.3',
	installed: true,
	signed_in: false,
	...patch
});
const codexSignIn = (patch: Partial<api.CodexSignIn> = {}): api.CodexSignIn => ({
	sign_in_id: 'login-1',
	verification_url: 'https://auth.openai.com/codex/device',
	user_code: 'ABCD-12345',
	status: 'pending',
	...patch
});
const codexSection = () => page.getByRole('region', { name: 'Codex account' });

beforeEach(() => {
	vi.clearAllMocks();
	models.reset();
	vi.mocked(api.getModels).mockResolvedValue(structuredClone(testCatalog));
	vi.mocked(api.refreshModels).mockResolvedValue(undefined);
	vi.mocked(api.getCodexStatus).mockResolvedValue(codexStatus());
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
		withAccounts(antigravity('not_installed', 'Install Google Antigravity (agy).'))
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
	vi.mocked(api.getModels).mockResolvedValue(withAccounts(antigravity('ready')));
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
		antigravity: false,
		codex: true
	});
});

test('switching_another_provider_keeps_a_disabled_codex', async () => {
	const stored = {
		...structuredClone(testSettings),
		background: { chatgpt: true, claude_code: true, antigravity: true, codex: false }
	};
	vi.mocked(api.getSettings).mockResolvedValue(stored);
	vi.mocked(api.updateSettings).mockImplementation(async (update) => update(stored));
	await render(SettingsAccounts);
	const codexSwitch = codexSection().getByRole('switch', { name: 'Allow background use' });
	await expect.element(codexSwitch).not.toBeChecked();
	await page
		.getByRole('region', { name: 'ChatGPT accounts' })
		.getByRole('switch', { name: 'Allow background use' })
		.click();
	const [update] = vi.mocked(api.updateSettings).mock.calls[0];
	expect(update(stored).background).toEqual({
		chatgpt: false,
		claude_code: true,
		antigravity: true,
		codex: false
	});
	await expect.element(codexSwitch).not.toBeChecked();
});

test.for([
	[{ state: 'not_installed', version: null, installed: false, reason: 'Install the Codex CLI.' }],
	[{ state: 'too_old', version: '0.100.0', reason: 'Update Codex to version 0.177.3 or newer.' }]
] as const)('an_unusable_codex_says_why_and_offers_the_install_guide', async ([patch]) => {
	vi.mocked(api.getCodexStatus).mockResolvedValue(codexStatus(patch));
	await render(SettingsAccounts);
	const label = patch.state === 'too_old' ? 'Too old' : 'Not installed';
	await expect.element(codexSection().getByText(label, { exact: true })).toBeVisible();
	await expect.element(codexSection().getByText(patch.reason)).toBeVisible();
	expect(codexSection().getByRole('button', { name: 'Sign in' }).all()).toHaveLength(0);
	await codexSection().getByRole('button', { name: 'Codex install guide' }).click();
	expect(api.openExternal).toHaveBeenCalledWith(api.CODEX_INSTALL_URL);
});

test('an_untested_codex_stays_usable_with_a_warning', async () => {
	const reason = "Codex 0.200.0 hasn't been tested with Verstehen.";
	vi.mocked(api.getCodexStatus).mockResolvedValue(
		codexStatus({ state: 'untested', version: '0.200.0', signed_in: true, reason })
	);
	await render(SettingsAccounts);
	await expect.element(codexSection().getByText('Connected')).toBeVisible();
	await expect.element(codexSection().getByText(reason)).toBeVisible();
	await expect.element(codexSection().getByText('Version 0.200.0')).toBeVisible();
});

test('a_signed_in_codex_that_cannot_list_models_is_unavailable', async () => {
	vi.mocked(api.getCodexStatus).mockResolvedValue(codexStatus({ signed_in: true }));
	vi.mocked(api.getModels).mockResolvedValue(
		withAccounts({
			account: { id: 'codex', kind: 'codex', label: 'Codex', state: 'unavailable' },
			models: [],
			refresh_error: 'Codex did not answer in time.'
		})
	);
	await render(SettingsAccounts);
	await expect.element(codexSection().getByText('Unavailable', { exact: true })).toBeVisible();
	await expect.element(codexSection().getByText('Codex did not answer in time.')).toBeVisible();
});

test('codex_sign_in_shows_the_code_then_connects_refreshes_models_and_signs_out', async () => {
	vi.mocked(api.startCodexSignIn).mockResolvedValue(codexSignIn());
	vi.mocked(api.getCodexSignInStatus).mockResolvedValue(codexSignIn());
	vi.mocked(api.signOutCodex).mockResolvedValue(undefined);
	await render(SettingsAccounts);
	await codexSection().getByRole('button', { name: 'Sign in', exact: true }).click();
	await expect
		.element(codexSection().getByTestId('codex-user-code'))
		.toHaveTextContent('ABCD-12345');
	await expect
		.element(codexSection().getByRole('link'))
		.toHaveAttribute('href', 'https://auth.openai.com/codex/device');
	await expect
		.poll(() => vi.mocked(api.getCodexSignInStatus).mock.calls.length, { timeout: 5000 })
		.toBeGreaterThan(0);
	expect(api.refreshModels).not.toHaveBeenCalled();

	vi.mocked(api.getCodexStatus).mockResolvedValue(codexStatus({ signed_in: true }));
	vi.mocked(api.getCodexSignInStatus).mockResolvedValue(codexSignIn({ status: 'completed' }));
	await expect.element(codexSection().getByText('Connected')).toBeVisible();
	await expect.element(codexSection().getByTestId('codex-user-code')).not.toBeInTheDocument();
	await expect.poll(() => vi.mocked(api.refreshModels).mock.calls).toEqual([[true]]);

	vi.mocked(api.getCodexStatus).mockResolvedValue(codexStatus());
	await codexSection().getByRole('button', { name: 'Sign out' }).click();
	expect(api.signOutCodex).toHaveBeenCalledOnce();
	await expect.element(codexSection().getByText('Needs sign-in')).toBeVisible();
});

test('a_pending_codex_sign_in_resumes_when_settings_reopen_and_can_be_cancelled', async () => {
	vi.mocked(api.getCodexStatus).mockResolvedValue(codexStatus({ sign_in: codexSignIn() }));
	vi.mocked(api.getCodexSignInStatus).mockResolvedValue(codexSignIn());
	vi.mocked(api.cancelCodexSignIn).mockResolvedValue(codexSignIn({ status: 'cancelled' }));
	await render(SettingsAccounts);
	await expect.element(codexSection().getByTestId('codex-user-code')).toBeVisible();
	await expect
		.poll(() => vi.mocked(api.getCodexSignInStatus).mock.calls[0], { timeout: 5000 })
		.toEqual(['login-1']);
	vi.mocked(api.getCodexStatus).mockResolvedValue(codexStatus());
	await codexSection().getByRole('button', { name: 'Cancel' }).click();
	expect(api.cancelCodexSignIn).toHaveBeenCalledWith('login-1');
	await expect.element(codexSection().getByTestId('codex-user-code')).not.toBeInTheDocument();
	await expect
		.element(codexSection().getByRole('button', { name: 'Sign in', exact: true }))
		.toBeEnabled();
	expect(api.startCodexSignIn).not.toHaveBeenCalled();
});

test('a_refused_codex_sign_in_shows_its_reason_and_can_start_again', async () => {
	vi.mocked(api.startCodexSignIn).mockResolvedValue(codexSignIn());
	vi.mocked(api.getCodexSignInStatus)
		.mockRejectedValueOnce(new api.ApiError(503, undefined, 'Temporarily unavailable'))
		.mockResolvedValue(codexSignIn({ status: 'failed', error: 'Sign-in was refused.' }));
	await render(SettingsAccounts);
	const signIn = codexSection().getByRole('button', { name: 'Sign in', exact: true });
	await signIn.click();
	await expect.element(page.getByRole('alert')).toHaveTextContent('Temporarily unavailable');
	await expect.element(codexSection().getByTestId('codex-user-code')).toBeVisible();
	await expect.element(page.getByRole('alert')).toHaveTextContent('Sign-in was refused.');
	await expect.element(signIn).toBeEnabled();
});

test('a_codex_sign_in_lost_by_the_backend_stops_waiting', async () => {
	vi.mocked(api.startCodexSignIn).mockResolvedValue(codexSignIn());
	vi.mocked(api.getCodexSignInStatus).mockRejectedValue(
		new api.ApiError(404, undefined, 'Sign-in not found')
	);
	await render(SettingsAccounts);
	const signIn = codexSection().getByRole('button', { name: 'Sign in', exact: true });
	await signIn.click();
	await expect
		.element(page.getByRole('alert'))
		.toHaveTextContent('The Codex sign-in was lost. Start again.');
	await expect.element(signIn).toBeEnabled();
});
