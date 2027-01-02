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
	listCustomEndpoints: vi.fn(),
	saveCustomEndpoint: vi.fn(),
	setCustomEndpointEnabledModels: vi.fn(),
	updateCustomModel: vi.fn(),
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
		session_kinds: null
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
	vi.mocked(api.listCustomEndpoints).mockResolvedValue([]);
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
	await expect.element(section.getByText('Main, Cheap, and Vision')).toBeVisible();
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
		codex: true,
		custom: true
	});
});

test('switching_another_provider_keeps_a_disabled_codex', async () => {
	const stored = {
		...structuredClone(testSettings),
		background: { chatgpt: true, claude_code: true, antigravity: true, codex: false, custom: true }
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
		codex: false,
		custom: true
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

test('adding_a_custom_endpoint_submits_the_form_and_shows_context_sources', async () => {
	const endpoint: api.CustomEndpoint = {
		id: 'custom:local',
		name: 'Local',
		base_url: 'http://localhost:8000/v1',
		has_key: true,
		model_ids: ['typed'],
		models: [
			{
				id: 'typed',
				enabled: true,
				context_limit: 8192,
				context_source: 'default',
				context_override: null,
				thinking: false,
				thinking_override: null,
				reported_thinking: false
			},
			{
				id: 'reported',
				enabled: true,
				context_limit: 32768,
				context_source: 'reported',
				context_override: null,
				thinking: true,
				thinking_override: null,
				reported_thinking: true
			}
		]
	};
	let submitted: { input: api.EndpointInput; id?: string } | undefined;
	vi.mocked(api.saveCustomEndpoint).mockImplementation(async (input, id) => {
		submitted = { input: { ...input }, id };
		return endpoint;
	});
	await render(SettingsAccounts);
	const section = page.getByRole('region', { name: 'Custom endpoints' });
	await section.getByRole('button', { name: 'Add endpoint' }).click();
	const form = section.getByRole('form', { name: 'Add endpoint' });
	await form.getByLabelText('Name', { exact: true }).fill('Local');
	await form.getByLabelText('Address').fill(endpoint.base_url);
	const key = form.getByLabelText('API key (optional)');
	await expect.element(key).toHaveAttribute('type', 'password');
	await key.fill('fake-key');
	await form.getByLabelText('Model IDs (optional)').fill('typed');
	await form.getByRole('button', { name: 'Save endpoint' }).click();
	expect(submitted).toEqual({
		input: {
			name: 'Local',
			base_url: endpoint.base_url,
			api_key: 'fake-key',
			remove_key: false,
			model_ids: 'typed'
		},
		id: undefined
	});
	await expect.element(section.getByText('Ready · All 2 models enabled')).toBeVisible();
	const typed = section.getByRole('button', { name: 'typed', exact: true });
	const reported = section.getByRole('button', { name: 'reported', exact: true });
	const correction = section.getByRole('spinbutton', { name: 'Context correction' });
	await expect.element(typed).toHaveAttribute('aria-expanded', 'false');
	await expect.element(typed.getByText('8k default', { exact: true })).toBeVisible();
	await expect.element(reported.getByText('32k', { exact: true })).toBeVisible();
	await expect.element(reported.getByText('Thinking', { exact: true })).toBeVisible();
	await expect.element(correction).not.toBeInTheDocument();
	await typed.click();
	await expect.element(section.getByText('Context size unknown, using 8,192')).toBeVisible();
	await expect.element(section.getByText(/instructions alone need more than 8,192/)).toBeVisible();
	await expect.element(typed).toHaveAttribute('aria-expanded', 'true');
	await reported.click();
	await expect.element(typed).toHaveAttribute('aria-expanded', 'false');
	await expect.element(section.getByText('Context size 32,768 (reported)')).toBeVisible();
	const thinking = section.getByRole('switch', { name: 'Supports thinking for reported' });
	await expect.element(thinking).toBeChecked();
	vi.mocked(api.updateCustomModel).mockResolvedValue({
		...endpoint,
		models: endpoint.models.map((model) =>
			model.id === 'reported' ? { ...model, thinking: false, thinking_override: false } : model
		)
	});
	await thinking.click();
	expect(api.updateCustomModel).toHaveBeenCalledWith(endpoint.id, {
		model: 'reported',
		context_limit: null,
		thinking: false
	});
	await expect.element(thinking).not.toBeChecked();
});

test('a_blank_context_correction_restores_the_reported_size_and_keeps_thinking', async () => {
	const model: api.CustomEndpoint['models'][number] = {
		id: 'local-model',
		enabled: true,
		context_limit: 64000,
		context_source: 'set',
		context_override: 64000,
		thinking: true,
		thinking_override: true,
		reported_thinking: false
	};
	const endpoint: api.CustomEndpoint = {
		id: 'custom:local',
		name: 'Local',
		base_url: 'http://localhost:8000/v1',
		has_key: false,
		model_ids: [],
		models: [model]
	};
	vi.mocked(api.listCustomEndpoints).mockResolvedValue([endpoint]);
	vi.mocked(api.updateCustomModel).mockResolvedValue({
		...endpoint,
		models: [{ ...model, context_limit: 32768, context_source: 'reported', context_override: null }]
	});
	await render(SettingsAccounts);
	const section = page.getByRole('region', { name: 'Custom endpoints' });
	await section.getByRole('button', { name: 'local-model', exact: true }).click();
	await expect.element(section.getByText('Context size 64,000 (set by you)')).toBeVisible();
	await section.getByRole('spinbutton', { name: 'Context correction' }).fill('');
	await section.getByRole('button', { name: 'Save context' }).click();
	expect(api.updateCustomModel).toHaveBeenCalledWith(endpoint.id, {
		model: model.id,
		context_limit: null,
		thinking: true
	});
	await expect.element(section.getByText('Context size 32,768 (reported)')).toBeVisible();
});

function endpointWithModels(count: number, name = 'Local'): api.CustomEndpoint {
	return {
		id: `custom:${name}`,
		name,
		base_url: 'http://localhost:8000/v1',
		has_key: false,
		model_ids: [],
		models: Array.from({ length: count }, (_, i) => ({
			id: `model-${i}`,
			enabled: true,
			context_source: 'reported',
			context_limit: 32768,
			context_override: null,
			thinking: false,
			reported_thinking: false,
			thinking_override: null
		}))
	};
}

test('filtering_and_collapsing_preserve_an_unsaved_context_correction', async () => {
	vi.mocked(api.listCustomEndpoints).mockResolvedValue([endpointWithModels(11)]);
	await render(SettingsAccounts);
	const section = page.getByRole('article', { name: 'Local' });
	const filter = section.getByRole('textbox', { name: 'Filter models' });
	const row = section.getByRole('button', { name: 'model-10', exact: true });
	const correction = section.getByRole('spinbutton', { name: 'Context correction' });
	await filter.fill('model-10');
	await row.click();
	await correction.fill('64000');
	await row.click();
	await expect.element(correction).not.toBeInTheDocument();
	await row.click();
	await expect.element(correction).toHaveValue(64000);
	await filter.fill('model-9');
	await expect.element(correction).not.toBeInTheDocument();
	await filter.fill('model-10');
	await expect.element(correction).toHaveValue(64000);
});

test('the_enabled_filter_and_disable_all_follow_checkbox_changes_and_keep_drafts', async () => {
	const endpoint = endpointWithModels(2);
	vi.mocked(api.listCustomEndpoints).mockResolvedValue([endpoint]);
	vi.mocked(api.setCustomEndpointEnabledModels).mockImplementation(async (_id, ids) => ({
		...endpoint,
		models: endpoint.models.map((model) => ({ ...model, enabled: ids.includes(model.id) }))
	}));
	await render(SettingsAccounts);
	const item = page.getByRole('article', { name: 'Local' });
	const row = item.getByRole('button', { name: 'model-0', exact: true });
	const checkbox = item.getByRole('checkbox', { name: 'Enable model-0' });
	const correction = item.getByRole('spinbutton', { name: 'Context correction' });
	await row.click();
	await correction.fill('64000');
	await expect.element(checkbox).toBeChecked();
	await checkbox.click();
	await expect.element(checkbox).not.toBeChecked();
	expect(api.setCustomEndpointEnabledModels).toHaveBeenLastCalledWith(endpoint.id, ['model-1']);
	expect(api.refreshModels).toHaveBeenCalledWith(false);
	await expect.element(correction).toHaveValue(64000);

	await item.getByRole('button', { name: 'Enabled (1)' }).click();
	await expect.element(row).not.toBeInTheDocument();
	await expect.element(item.getByText('1 model shown.')).toBeVisible();
	await item.getByRole('button', { name: 'Disable all' }).click();
	await expect.element(item.getByText('0 models shown.')).toBeVisible();
	expect(api.setCustomEndpointEnabledModels).toHaveBeenLastCalledWith(endpoint.id, []);
	await item.getByRole('button', { name: 'All (2)' }).click();
	await expect.element(correction).toHaveValue(64000);
	await checkbox.click();
	await expect.element(checkbox).toBeChecked();
	await expect.element(item.getByText('Ready · 1 of 2 models enabled')).toBeVisible();
	expect(api.setCustomEndpointEnabledModels).toHaveBeenLastCalledWith(endpoint.id, ['model-0']);
});

test('rapid_model_changes_are_saved_in_order_while_the_catalog_refreshes', async () => {
	const endpoint = endpointWithModels(4);
	const firstRefresh = Promise.withResolvers<void>();
	const secondWrite = Promise.withResolvers<api.CustomEndpoint>();
	const withEnabled = (ids: string[]) => ({
		...endpoint,
		models: endpoint.models.map((model) => ({ ...model, enabled: ids.includes(model.id) }))
	});
	vi.mocked(api.listCustomEndpoints).mockResolvedValue([endpoint]);
	vi.mocked(api.refreshModels).mockReturnValueOnce(firstRefresh.promise);
	vi.mocked(api.setCustomEndpointEnabledModels)
		.mockResolvedValueOnce(withEnabled(['model-1', 'model-2', 'model-3']))
		.mockReturnValueOnce(secondWrite.promise)
		.mockImplementation(async (_id, ids) => withEnabled(ids));
	await render(SettingsAccounts);
	const item = page.getByRole('article', { name: 'Local' });
	const checkbox = (i: number) => item.getByRole('checkbox', { name: `Enable model-${i}` });

	await checkbox(0).click();
	await expect.poll(() => vi.mocked(api.refreshModels).mock.calls).toEqual([[false]]);

	await checkbox(1).click();
	await checkbox(2).click();
	await checkbox(3).click();
	for (const i of [1, 2, 3]) await expect.element(checkbox(i)).not.toBeChecked();
	await expect.element(item.getByRole('button', { name: 'Edit', exact: true })).toBeDisabled();
	await expect.element(item.getByRole('button', { name: 'Remove', exact: true })).toBeDisabled();
	expect(vi.mocked(api.setCustomEndpointEnabledModels).mock.calls).toEqual([
		[endpoint.id, ['model-1', 'model-2', 'model-3']],
		[endpoint.id, ['model-2', 'model-3']]
	]);

	secondWrite.resolve(withEnabled(['model-2', 'model-3']));
	await expect.element(item.getByRole('button', { name: 'Edit', exact: true })).toBeEnabled();
	expect(api.setCustomEndpointEnabledModels).toHaveBeenCalledTimes(3);
	expect(api.setCustomEndpointEnabledModels).toHaveBeenLastCalledWith(endpoint.id, []);
	expect(api.refreshModels).toHaveBeenCalledOnce();
	firstRefresh.resolve();
	await expect.poll(() => vi.mocked(api.refreshModels).mock.calls).toEqual([[false], [false]]);
});

test('queued_model_changes_and_catalog_refreshes_finish_after_leaving_accounts', async () => {
	const endpoint = endpointWithModels(2);
	const firstWrite = Promise.withResolvers<api.CustomEndpoint>();
	const secondWrite = Promise.withResolvers<api.CustomEndpoint>();
	const firstRefresh = Promise.withResolvers<void>();
	const saved = {
		...endpoint,
		models: endpoint.models.map((model) => ({ ...model, enabled: false }))
	};
	vi.mocked(api.listCustomEndpoints).mockResolvedValueOnce([endpoint]).mockResolvedValue([saved]);
	vi.mocked(api.setCustomEndpointEnabledModels)
		.mockReturnValueOnce(firstWrite.promise)
		.mockReturnValueOnce(secondWrite.promise);
	vi.mocked(api.refreshModels).mockReturnValueOnce(firstRefresh.promise);
	const accounts = await render(SettingsAccounts);
	await page.getByRole('checkbox', { name: 'Enable model-0' }).click();
	await page.getByRole('checkbox', { name: 'Enable model-1' }).click();
	expect(api.setCustomEndpointEnabledModels).toHaveBeenCalledExactlyOnceWith(endpoint.id, [
		'model-1'
	]);
	await accounts.unmount();

	firstWrite.resolve({ ...endpoint, models: [saved.models[0], endpoint.models[1]] });
	await expect
		.poll(() => vi.mocked(api.setCustomEndpointEnabledModels).mock.calls)
		.toEqual([
			[endpoint.id, ['model-1']],
			[endpoint.id, []]
		]);
	expect(api.refreshModels).toHaveBeenCalledExactlyOnceWith(false);

	await render(SettingsAccounts);
	expect(api.listCustomEndpoints).toHaveBeenCalledOnce();
	secondWrite.resolve(saved);
	await expect.element(page.getByRole('checkbox', { name: 'Enable model-1' })).not.toBeChecked();
	expect(api.refreshModels).toHaveBeenCalledOnce();
	firstRefresh.resolve();
	await expect.poll(() => vi.mocked(api.refreshModels).mock.calls).toEqual([[false], [false]]);
});

test('a_failed_model_change_restores_the_confirmed_selection_and_shows_the_error', async () => {
	const endpoint = endpointWithModels(2);
	const failedWrite = Promise.withResolvers<api.CustomEndpoint>();
	vi.mocked(api.listCustomEndpoints).mockResolvedValue([endpoint]);
	vi.mocked(api.setCustomEndpointEnabledModels)
		.mockResolvedValueOnce({
			...endpoint,
			models: [{ ...endpoint.models[0], enabled: false }, endpoint.models[1]]
		})
		.mockReturnValueOnce(failedWrite.promise);
	await render(SettingsAccounts);
	const first = page.getByRole('checkbox', { name: 'Enable model-0' });
	const second = page.getByRole('checkbox', { name: 'Enable model-1' });
	await first.click();
	await second.click();
	await expect.element(second).not.toBeChecked();
	failedWrite.reject(new Error('Could not save model selection'));
	await expect.element(page.getByRole('alert')).toHaveTextContent('Could not save model selection');
	await expect.element(first).not.toBeChecked();
	await expect.element(second).toBeChecked();
	expect(api.refreshModels).toHaveBeenCalledOnce();
});

test('a_filter_stays_clearable_when_an_edit_shrinks_the_model_list', async () => {
	const endpoint = endpointWithModels(11);
	vi.mocked(api.listCustomEndpoints).mockResolvedValue([endpoint]);
	vi.mocked(api.saveCustomEndpoint).mockResolvedValue(endpointWithModels(2));
	await render(SettingsAccounts);
	const item = page.getByRole('article', { name: 'Local' });
	const filter = item.getByRole('textbox', { name: 'Filter models' });
	await filter.fill('model-10');
	await item.getByRole('button', { name: 'Edit', exact: true }).click();
	await page.getByRole('button', { name: 'Save endpoint' }).click();
	await expect.element(item.getByText('model-10', { exact: true })).not.toBeInTheDocument();
	await expect.element(filter).toHaveValue('model-10');
	await filter.fill('');
	await expect.element(filter).toHaveValue('');
	await expect.element(item.getByText('model-1', { exact: true })).toBeVisible();
});

test('long_model_lists_render_at_most_one_hundred_matching_rows', async () => {
	vi.mocked(api.listCustomEndpoints).mockResolvedValue([endpointWithModels(111)]);
	await render(SettingsAccounts);
	const item = page.getByRole('article', { name: 'Local' });
	await expect
		.element(item.getByText('Showing first 100 of 111 matches — search to narrow.'))
		.toBeVisible();
	expect(item.getByRole('checkbox').all()).toHaveLength(100);
	const filter = item.getByRole('textbox', { name: 'Filter models' });
	await expect.element(filter).toHaveAttribute('placeholder', 'Search 111 models…');
	await filter.fill('MODEL-110');
	await expect.element(item.getByRole('checkbox', { name: 'Enable model-110' })).toBeVisible();
	expect(item.getByRole('checkbox').all()).toHaveLength(1);
});

test('an_open_endpoint_form_disables_account_actions_until_cancelled', async () => {
	vi.mocked(api.listCustomEndpoints).mockResolvedValue([
		endpointWithModels(1),
		endpointWithModels(1, 'Other')
	]);
	await render(SettingsAccounts);
	const section = page.getByRole('region', { name: 'Custom endpoints' });
	const add = section.getByRole('button', { name: 'Add endpoint' });
	const other = section.getByRole('article', { name: 'Other' });
	const edit = other.getByRole('button', { name: 'Edit', exact: true });
	const remove = other.getByRole('button', { name: 'Remove', exact: true });
	await section
		.getByRole('article', { name: 'Local' })
		.getByRole('button', { name: 'Edit', exact: true })
		.click();
	await expect.element(add).toBeDisabled();
	await expect.element(edit).toBeDisabled();
	await expect.element(remove).toBeDisabled();
	await section.getByRole('button', { name: 'Cancel' }).click();
	await expect.element(add).toBeEnabled();
	await expect.element(edit).toBeEnabled();
	await expect.element(remove).toBeEnabled();
});

test('changing_the_address_drops_unsaved_context_corrections', async () => {
	const endpoint = endpointWithModels(1);
	vi.mocked(api.listCustomEndpoints).mockResolvedValue([endpoint]);
	vi.mocked(api.saveCustomEndpoint).mockResolvedValue({
		...endpoint,
		base_url: 'http://localhost:9000/v1'
	});
	await render(SettingsAccounts);
	const item = page.getByRole('article', { name: 'Local' });
	const correction = item.getByRole('spinbutton', { name: 'Context correction' });
	const row = item.getByRole('button', { name: 'model-0', exact: true });
	await row.click();
	await correction.fill('64000');
	await item.getByRole('button', { name: 'Edit', exact: true }).click();
	await page.getByRole('button', { name: 'Save endpoint' }).click();
	await expect.element(item.getByText('http://localhost:9000/v1')).toBeVisible();
	await row.click();
	await expect.element(correction).toHaveValue(null);
});
