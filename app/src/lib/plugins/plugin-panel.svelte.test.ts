import { expect, onTestFinished, test } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import PluginPanel from './plugin-panel.svelte';
import { plugins } from './plugins.svelte.js';
import { PluginRuntime } from './runtime.svelte.js';
import type { PanelMountContext } from './types.js';

function install(mount: (container: HTMLElement, context: PanelMountContext) => unknown) {
	const runtime = new PluginRuntime({ id: 'nb', name: 'Notebooks' } as never);
	runtime.registerPanel({
		id: 'book',
		name: 'Notebook',
		icon: '<svg viewBox="0 0 16 16"></svg>',
		sessions: ['code'],
		mount: mount as never
	});
	plugins.runtimes.set('nb', runtime);
	onTestFinished(() => {
		runtime.retire();
		plugins.runtimes.delete('nb');
	});
	return runtime;
}

const props = (extra: Partial<{ sessionId: string; itemId: string }> = {}) => ({
	pluginId: 'nb',
	panelId: 'book',
	sessionId: 's1',
	ontaken: () => {},
	...extra
});

test('the_panel_mounts_with_its_session_and_the_item_it_was_opened_for', async () => {
	const seen: PanelMountContext[] = [];
	install((container, context) => {
		seen.push(context);
		container.textContent = `${context.sessionId}/${context.itemId}`;
	});
	await render(PluginPanel, props({ itemId: 'n1' }));
	await expect.element(page.getByText('s1/n1')).toBeVisible();
	expect(seen).toHaveLength(1);
	expect(seen[0].signal.aborted).toBe(false);
});

test('the_item_is_taken_once_the_panel_is_mounted_so_a_late_mount_still_gets_it', async () => {
	let taken = 0;
	install((container, context) => {
		container.textContent = `item ${context.itemId}`;
	});
	await render(PluginPanel, { ...props({ itemId: 'n1' }), ontaken: () => taken++ });
	await expect.element(page.getByText('item n1')).toBeVisible();
	await expect.poll(() => taken).toBe(1);
});

test('a_later_request_reaches_the_listener_of_the_mounted_panel', async () => {
	const heard: string[] = [];
	install((_container, context) => {
		context.onSelectItem((itemId) => heard.push(itemId));
	});
	const screen = await render(PluginPanel, props());
	await new Promise((resolve) => setTimeout(resolve, 20));
	await screen.rerender({ ...props({ itemId: 'n2' }) });
	await expect.poll(() => heard).toEqual(['n2']);
});

test('a_listener_that_throws_does_not_stop_the_others_or_the_panel', async () => {
	const heard: string[] = [];
	install((_container, context) => {
		context.onSelectItem(() => {
			throw new Error('bad listener');
		});
		context.onSelectItem((itemId) => heard.push(itemId));
	});
	const screen = await render(PluginPanel, props());
	await new Promise((resolve) => setTimeout(resolve, 20));
	await screen.rerender({ ...props({ itemId: 'n2' }) });
	await expect.poll(() => heard).toEqual(['n2']);
});

test('another_session_mounts_the_panel_again_after_cleaning_up_the_first', async () => {
	const log: string[] = [];
	install((container, context) => {
		log.push(`mount ${context.sessionId}`);
		container.textContent = `panel of ${context.sessionId}`;
		return () => log.push(`cleanup ${context.sessionId}`);
	});
	const screen = await render(PluginPanel, props());
	await expect.element(page.getByText('panel of s1')).toBeVisible();
	await screen.rerender(props({ sessionId: 's2' }));
	await expect.element(page.getByText('panel of s2')).toBeVisible();
	expect(log).toEqual(['mount s1', 'cleanup s1', 'mount s2']);
});

test('the_signal_aborts_and_the_cleanup_runs_when_the_plugin_stops', async () => {
	const log: string[] = [];
	let signal: AbortSignal | undefined;
	const runtime = install((container, context) => {
		signal = context.signal;
		container.textContent = 'running';
		return () => log.push('cleanup');
	});
	await render(PluginPanel, props());
	await expect.element(page.getByText('running')).toBeVisible();
	runtime.retire();
	await expect.poll(() => log).toEqual(['cleanup']);
	expect(signal?.aborted).toBe(true);
	await expect.element(page.getByText('running')).not.toBeInTheDocument();
});

test('a_mount_that_throws_shows_its_message_inside_the_panel', async () => {
	install(() => {
		throw new Error('no notebook today');
	});
	await render(PluginPanel, props());
	await expect
		.element(page.getByTestId('plugin-panel-failure'))
		.toHaveTextContent('no notebook today');
});

test('a_mount_that_rejects_shows_its_message_too', async () => {
	install(async () => {
		throw new Error('async failure');
	});
	await render(PluginPanel, props());
	await expect.element(page.getByTestId('plugin-panel-failure')).toHaveTextContent('async failure');
});
