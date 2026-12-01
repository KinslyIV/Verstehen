import { expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import { getSettings, listTerminalFonts, saveSettings, type Settings } from '#lib/api/client.js';
import SettingsTerminal from './settings-terminal.svelte';

vi.mock('#lib/api/client.js', () => ({
	getSettings: vi.fn(),
	saveSettings: vi.fn(),
	listTerminalFonts: vi.fn()
}));

async function renderTerminal() {
	const current: Settings = {
		quizzing: 'free',
		terminal: { font_family: null, font_size: 13, ligatures: false }
	};
	vi.mocked(getSettings).mockReset().mockResolvedValue(current);
	vi.mocked(saveSettings)
		.mockReset()
		.mockImplementation(async (settings) => settings);
	vi.mocked(listTerminalFonts).mockReset().mockResolvedValue(['DejaVu Sans Mono', 'Fira Code']);
	const screen = await render(SettingsTerminal);
	await expect.element(screen.getByRole('spinbutton', { name: 'Font size' })).toBeEnabled();
	return { screen, current };
}

test('terminal_font_picker_saves_the_family_and_keeps_the_other_settings', async () => {
	const { screen, current } = await renderTerminal();
	await screen.getByRole('combobox', { name: 'Font' }).selectOptions('Fira Code');
	await vi.waitFor(() =>
		expect(saveSettings).toHaveBeenCalledWith({
			...current,
			terminal: { font_family: 'Fira Code', font_size: 13, ligatures: false }
		})
	);
});

test('terminal_font_size_is_clamped_and_saved_on_enter_and_ligatures_switch_saves', async () => {
	const { screen, current } = await renderTerminal();
	const field = screen.getByRole('spinbutton', { name: 'Font size' });
	await field.fill('99');
	await userEvent.keyboard('{Enter}');
	await vi.waitFor(() =>
		expect(saveSettings).toHaveBeenCalledWith({
			...current,
			terminal: { font_family: null, font_size: 32, ligatures: false }
		})
	);
	await screen.getByRole('switch', { name: 'Ligatures' }).click();
	await vi.waitFor(() =>
		expect(saveSettings).toHaveBeenLastCalledWith({
			...current,
			terminal: { font_family: null, font_size: 13, ligatures: true }
		})
	);
});

test('a_font_size_edit_made_during_another_save_is_saved_after_it', async () => {
	const { screen } = await renderTerminal();
	let stored: Settings = await getSettings();
	vi.mocked(getSettings).mockImplementation(async () => stored);
	let release: () => void = () => undefined;
	vi.mocked(saveSettings).mockImplementationOnce(async (settings) => {
		await new Promise<void>((resolve) => (release = resolve));
		stored = settings;
		return settings;
	});
	vi.mocked(saveSettings).mockImplementation(async (settings) => (stored = settings));
	await screen.getByRole('switch', { name: 'Ligatures' }).click();
	await screen.getByRole('spinbutton', { name: 'Font size' }).fill('20');
	await userEvent.keyboard('{Enter}');
	expect(saveSettings).toHaveBeenCalledTimes(1);
	release();
	await vi.waitFor(() => expect(saveSettings).toHaveBeenCalledTimes(2));
	expect(saveSettings).toHaveBeenLastCalledWith(
		expect.objectContaining({
			terminal: { font_family: null, font_size: 20, ligatures: true }
		})
	);
});

test('a_size_changed_back_while_the_first_save_is_pending_is_saved_and_wins', async () => {
	const { screen } = await renderTerminal();
	let stored: Settings = await getSettings();
	vi.mocked(getSettings).mockImplementation(async () => stored);
	let release: () => void = () => undefined;
	vi.mocked(saveSettings).mockImplementationOnce(async (settings) => {
		await new Promise<void>((resolve) => (release = resolve));
		stored = settings;
		return settings;
	});
	vi.mocked(saveSettings).mockImplementation(async (settings) => (stored = settings));
	const field = screen.getByRole('spinbutton', { name: 'Font size' });
	await field.fill('20');
	await userEvent.keyboard('{Enter}');
	await field.fill('13');
	await userEvent.keyboard('{Enter}');
	release();
	await vi.waitFor(() => expect(saveSettings).toHaveBeenCalledTimes(2));
	expect(saveSettings).toHaveBeenLastCalledWith(
		expect.objectContaining({ terminal: { font_family: null, font_size: 13, ligatures: false } })
	);
	await vi.waitFor(() => expect(stored.terminal?.font_size).toBe(13));
	await expect.element(field).toHaveValue(13);
});

test('text_typed_after_a_size_save_started_is_kept_when_it_finishes', async () => {
	const { screen } = await renderTerminal();
	let release: () => void = () => undefined;
	vi.mocked(saveSettings).mockImplementationOnce(async (settings) => {
		await new Promise<void>((resolve) => (release = resolve));
		return settings;
	});
	const field = screen.getByRole('spinbutton', { name: 'Font size' });
	await field.fill('20');
	await userEvent.keyboard('{Enter}');
	await field.fill('15');
	release();
	await vi.waitFor(() => expect(saveSettings).toHaveBeenCalledTimes(1));
	await expect.element(screen.getByRole('switch', { name: 'Ligatures' })).toBeEnabled();
	await expect.element(field).toHaveValue(15);
});
