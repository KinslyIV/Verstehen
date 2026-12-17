import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import SettingsTools from './settings-tools.svelte';

vi.mock('#lib/api/client.js', () => ({
	getSettings: vi.fn(),
	updateSettings: vi.fn(),
	getDemoBrowser: vi.fn(),
	browserDownload: vi.fn(),
	getSearchKeys: vi.fn(),
	setSearchKey: vi.fn(),
	health: vi.fn(),
	openExternal: vi.fn(),
	onLinkRefused: vi.fn(() => () => {})
}));

let current: api.Settings;

beforeEach(() => {
	vi.resetAllMocks();
	current = { agent: { graph_tools: false, session_tools: true } } as api.Settings;
	vi.mocked(api.health).mockResolvedValue({ status: 'ok', desktop: true });
	vi.mocked(api.getSettings).mockImplementation(async () => current as api.SettingsStatus);
	vi.mocked(api.updateSettings).mockImplementation(async (update) => {
		current = update(current as api.SettingsStatus);
		return current as api.SettingsStatus;
	});
	vi.mocked(api.onLinkRefused).mockReturnValue(() => {});
	vi.mocked(api.getSearchKeys).mockResolvedValue({
		tavily: { present: false, masked: null, source: 'none' },
		brave: { present: false, masked: null, source: 'none' },
		effective_engine: null
	});
});

test('session_tools_switch_saves_agent_session_tools_and_keeps_graph_tools', async () => {
	const screen = await render(SettingsTools);
	const toggle = screen.getByRole('switch', { name: 'Session tools' });
	await expect.element(toggle).toBeChecked();
	await toggle.click();
	await expect.element(toggle).not.toBeChecked();
	expect(current.agent).toEqual({ graph_tools: false, session_tools: false });
});
