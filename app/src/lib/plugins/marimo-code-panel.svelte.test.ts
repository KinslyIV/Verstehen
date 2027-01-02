import { afterEach, expect, test, vi } from 'vitest';
import type { PanelMountContext, PanelRegistration } from './types.js';

const codePanelModule = import.meta.glob<{
	registerCodePanel: (ctx: unknown, store: unknown) => void;
}>('../../../../backend/src/verstehen/core_plugins/marimo-visualizer/dist/assets/ui-code.js');
const { registerCodePanel } = await Object.values(codePanelModule)[0]();

type Notebook = Record<string, unknown>;
type Settings = { trustLocalPython: boolean };

const notebook = (id: string, title: string, extra: Notebook = {}): Notebook => ({
	id,
	title,
	path: `${id}.py`,
	revision: 1,
	warnings: [],
	error: null,
	...extra
});

afterEach(() => {
	vi.restoreAllMocks();
	document.body.replaceChildren();
});

/** A plugin context and store with just what the Marimo tab uses. */
function setup(initial: { notebooks?: Notebook[]; trusted?: boolean } = {}) {
	const handlers = new Map<string, Set<(data: unknown) => void>>();
	const listeners = new Set<(state: unknown) => void>();
	const store = {
		state: {
			loaded: true,
			loading: false,
			error: null,
			settings: { trustLocalPython: initial.trusted ?? true } as Settings
		},
		subscribe(signal: AbortSignal, listener: (state: unknown) => void) {
			listeners.add(listener);
			signal.addEventListener('abort', () => listeners.delete(listener));
			listener(store.state);
		},
		updateSettings: vi.fn()
	};
	const world = {
		notebooks: initial.notebooks ?? [],
		reload: { ok: true } as Notebook,
		serving: true,
		instance: 'run1'
	};
	const requests: { op: string; input: Record<string, unknown> }[] = [];
	const backend = {
		request: vi.fn(async ({ op, input }: { op: string; input: Record<string, unknown> }) => {
			requests.push({ op, input });
			if (op === 'code-state')
				return {
					trusted: store.state.settings.trustLocalPython,
					serving: world.serving,
					instance: world.serving ? world.instance : null,
					notebooks: world.notebooks,
					note: null
				};
			if (op === 'code-open')
				return {
					url: `http://127.0.0.2:9/n/${input.id}/`,
					instance: world.instance,
					note: 'Running in the project venv.'
				};
			if (op === 'code-reload') return world.reload;
			throw new Error(`unexpected ${op}`);
		})
	};
	let panel: PanelRegistration | undefined;
	const announced: unknown[] = [];
	const ctx = {
		backend,
		app: { openSettings: vi.fn() },
		announceItem: (item: unknown) => announced.push(item),
		registerPanel: (registration: PanelRegistration) => (panel = registration),
		onNotification(topic: string, handler: (data: unknown) => void) {
			const set = handlers.get(topic) ?? new Set();
			handlers.set(topic, set);
			set.add(handler);
			return () => set.delete(handler);
		}
	};
	registerCodePanel(ctx, store);
	const abort = new AbortController();
	const selectors = new Set<(id: string) => void>();
	const container = document.body.appendChild(document.createElement('div'));
	/** Opens the tab on a notebook the learner asked for; `null` only opens the tab. */
	const mount = (asked: string | null = (initial.notebooks?.[0]?.id as string) ?? null) =>
		panel!.mount(container, {
			sessionId: 's1',
			itemId: asked ?? undefined,
			signal: abort.signal,
			onSelectItem: (listener) => {
				selectors.add(listener);
				return () => selectors.delete(listener);
			}
		} as PanelMountContext);
	return {
		ctx,
		store,
		world,
		requests,
		announced,
		container,
		mount,
		abort,
		panel: () => panel!,
		select: (id: string) => selectors.forEach((listener) => listener(id)),
		notify: (topic: string, data: unknown) => handlers.get(topic)?.forEach((fn) => fn(data)),
		setTrust(trusted: boolean) {
			store.state = { ...store.state, settings: { trustLocalPython: trusted } };
			listeners.forEach((listener) => listener(store.state));
		}
	};
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 20));
const frame = (container: HTMLElement) => container.querySelector('iframe');
const shown = (container: HTMLElement) =>
	[...container.querySelectorAll('button')].filter((button) => button.getClientRects().length);
const buttons = (container: HTMLElement) => shown(container).map((button) => button.textContent);
const press = (container: HTMLElement, label: string) =>
	shown(container)
		.find((button) => button.textContent === label)
		?.click();

test('the_marimo_tab_is_for_code_sessions_only', () => {
	const { panel } = setup();
	expect(panel()).toMatchObject({ id: 'code-notebooks', name: 'Marimo', sessions: ['code'] });
});

test('a_new_notebook_announces_itself_through_the_shared_notices', () => {
	const { notify, announced } = setup();
	notify('code-notebook-new', { sessionId: 's1', id: 'n1', title: 'Orbits' });
	expect(announced).toEqual([
		{ panelId: 'code-notebooks', sessionId: 's1', itemId: 'n1', label: 'New notebook: Orbits' }
	]);
});

test('the_tab_lists_the_notebooks_and_shows_the_newest_in_a_frame', async () => {
	const { mount, container } = setup({
		notebooks: [notebook('n2', 'Newer'), notebook('n1', 'Older')]
	});
	mount();
	await settle();
	expect(buttons(container).slice(0, 2)).toEqual(['Newer', 'Older']);
	expect(frame(container)?.src).toBe('http://127.0.0.2:9/n/n2/');
	expect(frame(container)?.getAttribute('sandbox')).toContain('allow-scripts');
	expect(container.textContent).toContain('Running in the project venv.');
});

test('the_notebook_the_learner_asked_for_is_the_one_shown_and_a_later_choice_replaces_it', async () => {
	const { mount, container, select } = setup({
		notebooks: [notebook('n2', 'Newer'), notebook('n1', 'Older')]
	});
	mount('n1');
	await settle();
	expect(frame(container)?.src).toContain('/n/n1/');
	select('n2');
	await settle();
	expect(frame(container)?.src).toContain('/n/n2/');
});

test('the_tab_has_no_remove_action', async () => {
	const { mount, container } = setup({ notebooks: [notebook('n1', 'Orbits')] });
	mount();
	await settle();
	expect(buttons(container).filter((text) => /remove|delete/i.test(text ?? ''))).toEqual([]);
	expect(buttons(container)).toContain('Reload');
	expect(buttons(container)).toContain('Open in browser');
});

test('with_trust_off_nothing_runs_and_the_tab_says_how_to_turn_it_on', async () => {
	const { mount, container, requests, ctx } = setup({
		notebooks: [notebook('n1', 'Orbits')],
		trusted: false
	});
	mount();
	await settle();
	expect(requests.map((request) => request.op)).toEqual(['code-state']);
	expect(frame(container)).toBeNull();
	expect(container.textContent).toContain('Trust local Python execution is off');
	expect(container.textContent).toContain('Settings → Plugins');
	expect(shown(container).find((b) => b.textContent === 'Reload')?.disabled).toBe(true);
	press(container, 'Open Settings');
	expect(ctx.app.openSettings).toHaveBeenCalled();
});

test('turning_trust_off_removes_the_running_notebook_and_turning_it_on_shows_it_again', async () => {
	const { mount, container, setTrust } = setup({ notebooks: [notebook('n1', 'Orbits')] });
	mount();
	await settle();
	expect(frame(container)).not.toBeNull();
	setTrust(false);
	await settle();
	expect(frame(container)).toBeNull();
	setTrust(true);
	await settle();
	expect(frame(container)).not.toBeNull();
});

test('reload_rereads_the_file_and_shows_the_new_revision', async () => {
	const { mount, container, world, requests, notify } = setup({
		notebooks: [notebook('n1', 'Orbits')]
	});
	mount();
	await settle();
	world.notebooks = [notebook('n1', 'Orbits', { revision: 2 })];
	press(container, 'Reload');
	await settle();
	expect(requests.map((request) => request.op)).toContain('code-reload');
	expect(requests.filter((request) => request.op === 'code-open')).toHaveLength(2);
	notify('code-notebooks-changed', { sessionId: 'other' });
	await settle();
	expect(requests.filter((request) => request.op === 'code-state')).toHaveLength(2);
});

test('a_failed_reload_keeps_the_last_version_in_the_frame_and_shows_the_error', async () => {
	const { mount, container, world } = setup({ notebooks: [notebook('n1', 'Orbits')] });
	mount();
	await settle();
	const before = frame(container);
	world.reload = { ok: false };
	world.notebooks = [notebook('n1', 'Orbits', { error: 'ZeroDivisionError: division by zero' })];
	press(container, 'Reload');
	await settle();
	expect(container.textContent).toContain('Reload failed, showing the last working version.');
	expect(container.textContent).toContain('ZeroDivisionError');
	expect(frame(container)?.src).toBe(before?.src);
});

test('open_in_browser_asks_for_a_fresh_private_link_and_sends_no_referrer', async () => {
	// Without an opener, `window.open` answers null even when it worked.
	const open = vi.spyOn(window, 'open').mockReturnValue(null);
	const { mount, container, requests } = setup({ notebooks: [notebook('n1', 'Orbits')] });
	mount();
	await settle();
	press(container, 'Open in browser');
	await settle();
	expect(requests.filter((request) => request.op === 'code-open')).toHaveLength(2);
	expect(open).toHaveBeenCalledWith('http://127.0.0.2:9/n/n1/', '_blank', 'noopener,noreferrer');
	expect(container.textContent).not.toContain('could not open');
});

test('a_link_the_desktop_shell_refuses_is_reported_but_other_refused_links_are_not', async () => {
	vi.spyOn(window, 'open').mockReturnValue({} as Window);
	const { mount, container } = setup({ notebooks: [notebook('n1', 'Orbits')] });
	mount();
	await settle();
	press(container, 'Open in browser');
	await settle();
	const refuse = (url: string) =>
		window.dispatchEvent(new CustomEvent('verstehen:link-refused', { detail: url }));
	refuse('https://example.com/');
	expect(container.textContent).not.toContain('could not open');
	refuse('http://127.0.0.2:9/n/n1/');
	expect(container.textContent).toContain('Verstehen could not open the notebook in your browser.');
});

test('a_server_that_exited_removes_the_frame_and_link_and_is_started_again_only_when_asked', async () => {
	const { mount, container, world, requests, notify } = setup({
		notebooks: [notebook('n1', 'Orbits')]
	});
	mount();
	await settle();
	expect(frame(container)).not.toBeNull();
	world.serving = false;
	notify('servers-changed', {});
	await settle();
	expect(frame(container)).toBeNull();
	expect(container.textContent).toContain('The notebook server stopped.');
	notify('servers-changed', {});
	await settle();
	expect(requests.filter((request) => request.op === 'code-open')).toHaveLength(1);
	expect(frame(container)).toBeNull();
	world.serving = true;
	press(container, 'Start again');
	await settle();
	expect(requests.filter((request) => request.op === 'code-open')).toHaveLength(2);
	expect(frame(container)?.src).toContain('/n/n1/');
	expect(container.textContent).not.toContain('The notebook server stopped.');
});

test('a_frame_from_an_earlier_server_run_is_replaced_when_another_run_already_serves', async () => {
	const { mount, container, world, requests, notify } = setup({
		notebooks: [notebook('n1', 'Orbits')]
	});
	mount();
	await settle();
	const dead = frame(container);
	notify('servers-changed', {});
	await settle();
	expect(frame(container)).toBe(dead);
	world.instance = 'run2';
	notify('servers-changed', {});
	await settle();
	expect(frame(container)).not.toBeNull();
	expect(frame(container)).not.toBe(dead);
	expect(requests.filter((request) => request.op === 'code-open')).toHaveLength(2);
});

test('open_in_browser_after_the_server_exited_asks_for_a_new_link', async () => {
	const open = vi.spyOn(window, 'open').mockReturnValue({} as Window);
	const { mount, container, world, requests, notify } = setup({
		notebooks: [notebook('n1', 'Orbits')]
	});
	mount();
	await settle();
	world.serving = false;
	notify('servers-changed', {});
	await settle();
	world.serving = true;
	press(container, 'Open in browser');
	await settle();
	expect(requests.filter((request) => request.op === 'code-open')).toHaveLength(2);
	expect(open).toHaveBeenCalledTimes(1);
});

test('a_session_without_notebooks_says_how_one_arrives', async () => {
	const { mount, container } = setup();
	mount();
	await settle();
	expect(container.textContent).toContain('No notebook yet');
	expect(frame(container)).toBeNull();
});

test('a_failing_server_start_shows_its_error_in_the_tab', async () => {
	const { mount, container, ctx } = setup({ notebooks: [notebook('n1', 'Orbits')] });
	ctx.backend.request.mockImplementation(async ({ op }: { op: string }) => {
		if (op === 'code-state')
			return { trusted: true, notebooks: [notebook('n1', 'Orbits')], note: null };
		throw new Error('The notebook server failed to start: uv could not download marimo');
	});
	mount();
	await settle();
	expect(container.textContent).toContain('uv could not download marimo');
	expect(frame(container)).toBeNull();
});

test('opening_the_tab_starts_nothing_until_load_notebook_and_coming_back_shows_it_again', async () => {
	const { mount, container, requests, ctx } = setup({ notebooks: [notebook('n7', 'Orbits')] });
	const close = mount(null) as () => void;
	await settle();
	expect(requests.map((request) => request.op)).toEqual(['code-state']);
	expect(frame(container)).toBeNull();
	press(container, 'Load notebook');
	await settle();
	expect(frame(container)?.src).toContain('/n/n7/');
	close();
	mount(null);
	await settle();
	expect(frame(container)?.src).toContain('/n/n7/');
	expect(ctx.backend.request).toHaveBeenCalled();
});
