import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { getSettings, listTerminalFonts, saveSettings } from '#lib/api/client.js';
import { TERMINAL_SCHEMES } from '#lib/code/terminal-schemes.js';
import SettingsTerminal from './settings-terminal.svelte';

vi.mock('#lib/api/client.js', async (importOriginal) => ({
	...(await importOriginal<typeof import('#lib/api/client.js')>()),
	getSettings: vi.fn(),
	listTerminalFonts: vi.fn(),
	saveSettings: vi.fn()
}));

const custom = { ...TERMINAL_SCHEMES[0]!.colors, foreground: '#123456' };
let saved: Record<string, unknown>;

beforeEach(() => {
	saved = { terminal: { colors: custom } };
	vi.mocked(listTerminalFonts).mockResolvedValue([]);
	vi.mocked(getSettings).mockImplementation(async () => saved as never);
	vi.mocked(saveSettings).mockImplementation(async (patch) => {
		saved = { ...saved, ...patch };
		return saved as never;
	});
});

test('custom_colors_can_be_picked_again_after_trying_a_scheme', async () => {
	const screen = await render(SettingsTerminal);
	const colors = screen.getByTestId('terminal-colors-select');
	await expect.element(colors).toHaveValue('custom');
	await colors.selectOptions('Dracula');
	await expect.element(colors).toHaveValue('Dracula');
	await expect.element(colors).toBeEnabled();
	await colors.selectOptions('Custom');
	await expect.element(colors).toHaveValue('custom');
	expect(saved.terminal).toMatchObject({ colors: custom });
});

test('a_failed_save_shows_the_saved_choice_again', async () => {
	const screen = await render(SettingsTerminal);
	const colors = screen.getByTestId('terminal-colors-select');
	const weight = screen.getByTestId('terminal-bold-weight-select');
	await expect.element(colors).toHaveValue('custom');
	vi.mocked(saveSettings).mockRejectedValueOnce(new Error('No connection'));
	await colors.selectOptions('Dracula');
	await expect.element(screen.getByRole('alert')).toHaveTextContent('No connection');
	await expect.element(colors).toHaveValue('custom');
	vi.mocked(saveSettings).mockRejectedValueOnce(new Error('No connection'));
	await weight.selectOptions('SemiBold');
	await expect.element(screen.getByRole('alert')).toHaveTextContent('No connection');
	await expect.element(weight).toHaveValue('700');
	await weight.selectOptions('SemiBold');
	await expect.element(weight).toBeEnabled();
	await expect.element(weight).toHaveValue('600');
});

test('a_background_that_is_not_a_color_is_refused_and_not_saved', async () => {
	const screen = await render(SettingsTerminal);
	const background = screen.getByTestId('terminal-background-input');
	await background.fill('dark');
	background.element().dispatchEvent(new FocusEvent('blur'));
	await expect
		.element(screen.getByRole('alert'))
		.toHaveTextContent('The background must be a color like #222222.');
	expect(saveSettings).not.toHaveBeenCalled();
	await expect.element(background).toHaveValue('#000000');
});
