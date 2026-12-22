import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page, userEvent } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import { models } from '#lib/models/catalog.svelte.js';
import { mainPick, testCatalog } from '#lib/models/test-fixtures.js';
import ModelControls from './model-controls.svelte';
import SettingsModels from './settings-models.svelte';
vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getModels: vi.fn(),
	refreshModels: vi.fn(),
	setModelSlot: vi.fn(),
	setDefaultModel: vi.fn(),
	setSessionModel: vi.fn()
}));
let saved = structuredClone(testCatalog);
beforeEach(() => {
	vi.clearAllMocks();
	models.reset();
	saved = structuredClone(testCatalog);
	vi.mocked(api.refreshModels).mockResolvedValue(undefined);
	vi.mocked(api.getModels).mockImplementation(async () => structuredClone(saved));
	vi.mocked(api.setModelSlot).mockImplementation(async (slot, pick) => {
		saved.slots[slot] = pick;
		return pick;
	});
	vi.mocked(api.setDefaultModel).mockImplementation(async (pick) => {
		saved.slots.strong = pick;
		return pick;
	});
	vi.mocked(api.setSessionModel).mockResolvedValue(undefined);
});
const menu = () => page.getByRole('group', { name: 'Model menu' });
const scope = () => page.getByTestId('model-scope');

test('main_in_a_session_changes_only_that_session_until_used_for_new_sessions', async () => {
	const onpick = vi.fn();
	await render(ModelControls, { pick: mainPick, sessionId: 's1', onpick });
	await page.getByRole('button', { name: 'Choose model' }).click();
	await expect.element(scope()).toHaveTextContent('This session only');
	await expect
		.element(menu().getByRole('button', { name: 'Used for new sessions' }))
		.toBeDisabled();
	await menu().getByRole('button', { name: 'High', exact: true }).click();
	const high = { ...mainPick, thinking_level: 'high' as const };
	expect(api.setSessionModel).toHaveBeenCalledWith('s1', high);
	expect(onpick).toHaveBeenCalledWith(high);
	expect(api.setDefaultModel).not.toHaveBeenCalled();
});

test('use_for_new_sessions_saves_the_main_pick_as_the_default', async () => {
	const pick = { ...mainPick, thinking_level: 'high' as const };
	await render(ModelControls, { pick, onpick: vi.fn() });
	await page.getByRole('button', { name: 'Choose model' }).click();
	await expect.element(scope()).toHaveTextContent('This new session only');
	await menu().getByRole('button', { name: 'Use for new sessions' }).click();
	expect(api.setDefaultModel).toHaveBeenCalledWith(pick);
	await expect
		.element(menu().getByRole('button', { name: 'Used for new sessions' }))
		.toBeDisabled();
});

test('cheap_and_vision_in_the_composer_save_for_every_session', async () => {
	await render(ModelControls, { pick: mainPick, sessionId: 's1', onpick: vi.fn() });
	await page.getByRole('button', { name: 'Choose model' }).click();
	await menu().getByRole('tab', { name: 'Cheap' }).click();
	await expect.element(scope()).toHaveTextContent('Saved for every session');
	await expect
		.element(menu().getByRole('button', { name: /for new sessions/ }))
		.not.toBeInTheDocument();
	await menu().getByRole('button', { name: 'Scripted teacher', exact: true }).click();
	expect(api.setModelSlot).toHaveBeenCalledWith('cheap', { ...mainPick, thinking_level: 'low' });
	expect(api.setSessionModel).not.toHaveBeenCalled();
});

test('settings_saves_every_slot_and_thinking_level_at_once', async () => {
	await render(SettingsModels);
	await page.getByRole('button', { name: 'Choose Main model' }).click();
	await expect.element(scope()).toHaveTextContent('Saved for new sessions');
	await expect
		.element(menu().getByRole('button', { name: /for new sessions/ }))
		.not.toBeInTheDocument();
	await menu().getByRole('button', { name: 'Low', exact: true }).click();
	expect(api.setModelSlot).toHaveBeenCalledWith('strong', { ...mainPick, thinking_level: 'low' });
	await expect
		.element(page.getByRole('button', { name: 'Choose Main model' }))
		.toHaveTextContent('Scripted teacher · Low');
});

test('a_failed_settings_save_is_shown_and_keeps_the_last_saved_model', async () => {
	vi.mocked(api.setModelSlot).mockRejectedValueOnce(new Error('Account unavailable'));
	await render(SettingsModels);
	await page.getByRole('button', { name: 'Choose Cheap model' }).click();
	await menu().getByRole('button', { name: 'Scripted teacher', exact: true }).click();
	await expect.element(menu().getByRole('status')).toHaveTextContent('Account unavailable');
	await userEvent.keyboard('{Escape}');
	await expect.element(page.getByRole('alert')).toHaveTextContent('Not saved: Account unavailable');
	await expect
		.element(page.getByRole('button', { name: 'Choose Cheap model' }))
		.toHaveTextContent('Scripted title · Low');
});

test('shift_tab_only_changes_thinking_while_writing_in_the_lesson', async () => {
	const onpick = vi.fn();
	await render(ModelControls, { pick: mainPick, sessionId: 's1', onpick });
	const trigger = page.getByRole('button', { name: 'Choose model' });
	await expect.element(trigger).toHaveTextContent('Scripted teacher · Medium');
	trigger.element().focus();
	await userEvent.keyboard('{Shift>}{Tab}{/Shift}');
	const editor = document.createElement('div');
	editor.contentEditable = 'true';
	document.body.append(editor);
	try {
		editor.focus();
		await userEvent.keyboard('{Shift>}{Tab}{/Shift}');
		expect(api.setSessionModel).not.toHaveBeenCalled();
		editor.dataset.modelShortcuts = '';
		editor.focus();
		await userEvent.keyboard('{Shift>}{Tab}{/Shift}');
		expect(api.setSessionModel).toHaveBeenCalledWith('s1', { ...mainPick, thinking_level: 'high' });
	} finally {
		editor.remove();
	}
});
