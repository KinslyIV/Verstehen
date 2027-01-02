import { beforeEach, expect, test } from 'vitest';
import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';
import { PluginRuntime } from './runtime.svelte.js';
import type { PanelRegistration } from './types.js';

const panel = (extra: Partial<PanelRegistration> = {}): PanelRegistration => ({
	id: 'book',
	name: 'Notebook',
	icon: '<svg></svg>',
	sessions: ['code'],
	mount: () => {},
	...extra
});
const runtime = () => new PluginRuntime({ id: 'nb', name: 'Notebooks' } as never);

beforeEach(() => {
	sidePanelNotices.messages = [];
	sidePanelNotices.arrivals = [];
	sidePanelNotices.request = null;
});

test('a_panel_needs_an_id_a_name_an_icon_known_session_kinds_and_a_mount_function', () => {
	const nb = runtime();
	for (const bad of [
		{ id: 'bad id' },
		{ name: '  ' },
		{ icon: undefined as never },
		{ sessions: [] },
		{ sessions: ['code', 'lesson'] as never },
		{ mount: undefined as never }
	])
		expect(() => nb.registerPanel(panel(bad))).toThrow();
	expect(nb.panels).toEqual([]);
});

test('a_panel_is_registered_once_and_its_returned_function_takes_it_back', () => {
	const nb = runtime();
	const remove = nb.registerPanel(panel());
	expect(() => nb.registerPanel(panel())).toThrow('Duplicate panel: book');
	expect(nb.panels.map((item) => item.id)).toEqual(['book']);
	remove();
	expect(nb.panels).toEqual([]);
});

test('a_stopped_plugin_can_register_no_panel_and_announce_nothing', () => {
	const nb = runtime();
	nb.registerPanel(panel());
	nb.retire();
	expect(nb.panels).toEqual([]);
	expect(() => nb.registerPanel(panel())).toThrow('no longer active');
	expect(() =>
		nb.announceItem({ panelId: 'book', sessionId: 's1', itemId: 'n1', label: 'New' })
	).toThrow('no longer active');
});

test('an_item_can_only_be_announced_for_a_registered_panel_with_a_session_item_and_label', () => {
	const nb = runtime();
	nb.registerPanel(panel());
	const item = { panelId: 'book', sessionId: 's1', itemId: 'n1', label: 'New' };
	expect(() => nb.announceItem({ ...item, panelId: 'other' })).toThrow('Register the panel');
	for (const key of ['sessionId', 'itemId', 'label'] as const)
		expect(() => nb.announceItem({ ...item, [key]: ' ' })).toThrow(`Invalid ${key}`);
	expect(sidePanelNotices.arrivals).toEqual([]);
	expect(sidePanelNotices.messages).toEqual([]);
});

test('an_announced_item_in_a_session_off_screen_shows_a_message_on_the_plugins_own_tab', () => {
	const nb = runtime();
	nb.registerPanel(panel());
	nb.announceItem({ panelId: 'book', sessionId: 's9', itemId: 'n1', label: 'New notebook: A' });
	expect(sidePanelNotices.messages).toEqual([
		{
			sessionId: 's9',
			tab: 'plugin:nb:book',
			itemId: 'n1',
			label: 'New notebook: A',
			opens: true
		}
	]);
	expect(sidePanelNotices.unseenLabel('s9', 'plugin:nb:book')).toBe('New in Notebook');
	sidePanelNotices.forget('s9');
});

test('an_announced_item_in_the_session_on_screen_waits_for_its_layout_instead', () => {
	const nb = runtime();
	nb.registerPanel(panel());
	const leave = sidePanelNotices.watch('s1');
	nb.announceItem({ panelId: 'book', sessionId: 's1', itemId: 'n1', label: 'New' });
	expect(sidePanelNotices.messages).toEqual([]);
	expect(sidePanelNotices.hasUnseen('s1')).toBe(false);
	expect(sidePanelNotices.arrivals).toMatchObject([{ tab: 'plugin:nb:book', itemId: 'n1' }]);
	sidePanelNotices.arrivals = [];
	leave();
});

test('stopping_the_plugin_forgets_its_messages_requests_dots_and_arrivals_but_not_the_others', () => {
	const nb = runtime();
	nb.registerPanel(panel());
	nb.announceItem({ panelId: 'book', sessionId: 's9', itemId: 'n1', label: 'New' });
	sidePanelNotices.arrivedOffScreen({ sessionId: 's9', tab: 'demos', itemId: 'd', label: 'Demo' });
	sidePanelNotices.request = { sessionId: 's9', tab: 'plugin:nb:book', itemId: 'n1', label: '' };
	nb.retire();
	expect(sidePanelNotices.messages.map((item) => item.tab)).toEqual(['demos']);
	expect(sidePanelNotices.hasUnseen('s9', 'plugin:nb:book')).toBe(false);
	expect(sidePanelNotices.hasUnseen('s9', 'demos')).toBe(true);
	expect(sidePanelNotices.request).toBeNull();
	sidePanelNotices.forget('s9');
});

test('unregistering_a_panel_clears_that_tabs_dot_message_and_open_but_keeps_its_sibling_and_the_plugin', () => {
	const nb = runtime();
	const unregister = nb.registerPanel(panel());
	nb.registerPanel(panel({ id: 'book2' }));
	for (const panelId of ['book', 'book2'])
		nb.announceItem({ panelId, sessionId: 's9', itemId: 'n1', label: panelId });
	sidePanelNotices.request = { sessionId: 's9', tab: 'plugin:nb:book', itemId: 'n1', label: '' };
	unregister();
	expect(nb.panels.map((item) => item.id)).toEqual(['book2']);
	expect(sidePanelNotices.hasUnseen('s9', 'plugin:nb:book')).toBe(false);
	expect(sidePanelNotices.hasUnseen('s9', 'plugin:nb:book2')).toBe(true);
	expect(sidePanelNotices.messages.map((item) => item.tab)).toEqual(['plugin:nb:book2']);
	expect(sidePanelNotices.request).toBeNull();
	sidePanelNotices.forget('s9');
});
