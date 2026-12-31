import '../../routes/layout.css';
import { expect, onTestFinished, test } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import PluginPanel from './plugin-panel.svelte';
import { plugins } from './plugins.svelte.js';
import { PluginRuntime } from './runtime.svelte.js';
import type { PanelMountContext } from './types.js';

const marimo = '../../../../backend/src/verstehen/core_plugins/marimo-visualizer/dist';
const marimoStyles = import.meta.glob<string>(
	'../../../../backend/src/verstehen/core_plugins/marimo-visualizer/dist/styles.css',
	{ query: '?inline', import: 'default' }
);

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

/** Props the test can change while the component stays mounted, as the layout does. */
function changing(extra: Partial<{ sessionId: string; itemId: string }> = {}) {
	const state = $state<ReturnType<typeof props> & { itemId?: string }>(props(extra));
	return state;
}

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
	const state = changing();
	await render(PluginPanel, state);
	await new Promise((resolve) => setTimeout(resolve, 20));
	state.itemId = 'n2';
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
	const state = changing();
	await render(PluginPanel, state);
	await new Promise((resolve) => setTimeout(resolve, 20));
	state.itemId = 'n2';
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

test('a_selection_made_before_an_async_mount_registers_its_listener_is_heard_once_it_does', async () => {
	const heard: string[] = [];
	let register!: () => void;
	install(
		(_container, context) =>
			new Promise<void>((resolve) => {
				register = () => {
					context.onSelectItem((itemId) => heard.push(itemId));
					resolve();
				};
			})
	);
	const state = changing({ itemId: 'n1' });
	await render(PluginPanel, state);
	await new Promise((resolve) => setTimeout(resolve, 20));
	state.itemId = 'n2';
	await new Promise((resolve) => setTimeout(resolve, 5));
	state.itemId = 'n3';
	await new Promise((resolve) => setTimeout(resolve, 20));
	expect(heard).toEqual([]);
	register();
	expect(heard).toEqual(['n3']);
});

test('the_item_a_panel_mounted_with_is_not_delivered_to_its_listener_again', async () => {
	const heard: string[] = [];
	install((_container, context) => {
		context.onSelectItem((itemId) => heard.push(itemId));
	});
	await render(PluginPanel, props({ itemId: 'n1' }));
	await new Promise((resolve) => setTimeout(resolve, 30));
	expect(heard).toEqual([]);
});

test('a_listener_registered_after_the_mount_ended_is_ignored_and_never_reaches_the_next_mount', async () => {
	const heard: string[] = [];
	const late: Array<() => void> = [];
	install((_container, context) => {
		late.push(() => context.onSelectItem((itemId) => heard.push(`late:${itemId}`)));
	});
	const state = changing({ sessionId: 's1' });
	await render(PluginPanel, state);
	await expect.poll(() => late.length).toBe(1);
	state.sessionId = 's2';
	await expect.poll(() => late.length).toBe(2);
	late[0]();
	state.itemId = 'n9';
	await new Promise((resolve) => setTimeout(resolve, 20));
	expect(heard).toEqual([]);
});

const inTallPanel = async () => {
	const screen = await render(PluginPanel, props());
	(screen.container as HTMLElement).style.height = '700px';
	return page.getByTestId('plugin-panel').element() as HTMLElement;
};

test('a_plugin_can_fill_the_whole_panel_height', async () => {
	install((container) => {
		container.innerHTML = '<div data-testid="filled" style="height: 100%"></div>';
	});
	const panel = await inTallPanel();
	const filled = page.getByTestId('filled').element() as HTMLElement;
	expect(filled.offsetHeight).toBe(700);
	expect(panel.scrollHeight).toBe(700);
});

test('content_taller_than_the_panel_scrolls', async () => {
	install((container) => {
		container.innerHTML = '<div style="height: 1500px"></div>';
	});
	expect((await inTallPanel()).scrollHeight).toBe(1500);
});

test('a_failed_panel_shows_its_message_without_scrolling', async () => {
	install(() => {
		throw new Error('no notebook');
	});
	const panel = await inTallPanel();
	await expect.element(page.getByTestId('plugin-panel-failure')).toBeVisible();
	expect(panel.scrollHeight).toBe(700);
});

test('the_marimo_tab_gives_the_notebook_the_rest_of_the_panel', async () => {
	const style = document.head.appendChild(document.createElement('style'));
	style.textContent = await marimoStyles[`${marimo}/styles.css`]();
	onTestFinished(() => style.remove());
	install((container) => {
		container.innerHTML =
			'<div class="lh-marimo-code"><div class="lh-marimo-code-bar"><button>Reload</button></div>' +
			'<div class="lh-marimo-code-stage"><iframe class="lh-marimo-code-frame" title="Notebook"></iframe></div></div>';
	});
	const panel = await inTallPanel();
	const notebook = page.getByTitle('Notebook').element() as HTMLElement;
	expect(notebook.offsetHeight).toBeGreaterThan(600);
	expect(panel.scrollHeight).toBe(700);
});
