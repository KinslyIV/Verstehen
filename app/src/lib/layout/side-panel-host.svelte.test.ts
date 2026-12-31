import { expect, test, vi } from 'vitest';
import { beforeRemoval } from './before-removal.js';
import { sidePanelHost, watchValue } from './side-panel-host.svelte.js';

test('the_panel_hosts_a_tab_when_it_is_open_or_the_tab_fills_the_main_pane', () => {
	sidePanelHost.open = false;
	sidePanelHost.mainTab = null;
	expect(sidePanelHost.hosts('demos')).toBe(false);
	sidePanelHost.mainTab = 'demos';
	expect(sidePanelHost.hosts('demos')).toBe(true);
	expect(sidePanelHost.hosts('plan')).toBe(false);
	sidePanelHost.mainTab = null;
	sidePanelHost.open = true;
	expect(sidePanelHost.hosts('plan')).toBe(true);
	sidePanelHost.open = false;
});

test('a_watcher_hears_changes_but_not_the_first_value_and_stops_when_told', async () => {
	const heard = vi.fn();
	const stop = watchValue(() => sidePanelHost.open, heard);
	await Promise.resolve();
	expect(heard).not.toHaveBeenCalled();
	sidePanelHost.open = true;
	await vi.waitFor(() => expect(heard).toHaveBeenCalledWith(true));
	stop();
	sidePanelHost.open = false;
	await new Promise((resolve) => setTimeout(resolve, 20));
	expect(heard).toHaveBeenCalledTimes(1);
});

test('content_hears_that_its_element_is_about_to_go_and_one_failing_listener_does_not_stop_the_rest', () => {
	const root = document.createElement('div');
	const inner = root.appendChild(document.createElement('span'));
	const heard: string[] = [];
	const fail = vi.spyOn(console, 'error').mockImplementation(() => {});
	beforeRemoval.listen(root, () => {
		throw new Error('broken');
	});
	beforeRemoval.listen(root, () => heard.push('root'));
	const stop = beforeRemoval.listen(inner, () => heard.push('inner'));
	beforeRemoval.announce(root);
	expect(heard).toEqual(['root', 'inner']);
	stop();
	beforeRemoval.announce(root);
	expect(heard).toEqual(['root', 'inner', 'root']);
	fail.mockRestore();
});

test('clearing_the_host_leaves_no_session_so_plugins_stop_listing_the_last_lesson', () => {
	sidePanelHost.open = true;
	sidePanelHost.mainTab = 'demos';
	sidePanelHost.sessionId = 'lesson';
	sidePanelHost.sessionKind = 'teaching';
	sidePanelHost.entries = [{ entry_id: 'e1' } as never];
	sidePanelHost.clear();
	expect(sidePanelHost.hosts('demos')).toBe(false);
	expect(sidePanelHost.sessionId).toBeNull();
	expect(sidePanelHost.sessionKind).toBeNull();
	expect(sidePanelHost.entries).toEqual([]);
});
