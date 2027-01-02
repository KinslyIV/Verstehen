import { afterEach, expect, test, vi } from 'vitest';
import { page as browserPage } from 'vitest/browser';
import { ABORTED } from '#lib/abort.js';
import pluginStyles from '../../../../backend/src/verstehen/core_plugins/marimo-visualizer/dist/styles.css?raw';
import type { PanelMountContext, PanelRegistration } from './types.js';
import { createPluginUi } from './ui/widgets.svelte.js';

type Activate = (ctx: unknown) => void;
const mainModule = import.meta.glob<{ activate: Activate }>(
	'../../../../backend/src/verstehen/core_plugins/marimo-visualizer/dist/main.js'
);
const contractModule = import.meta.glob<{ TOPICS: Record<string, string> }>(
	'../../../../backend/src/verstehen/core_plugins/marimo-visualizer/dist/assets/contract.js'
);
const { TOPICS } = await Object.values(contractModule)[0]();
const { activate } = await Object.values(mainModule)[0]();

const SESSION = 's1';
const SETTINGS = {
	version: 1,
	revision: 1,
	trustLocalPython: true,
	allowedExtraPackages: [],
	preferOverDemo: true,
	includeCode: true,
	themeMode: 'auto',
	sessionTtlSeconds: 300
};
/** Frames the browser has painted, so scrolling has been observed even while timers are faked. */
const painted = async (frames = 4) => {
	for (let n = 0; n < frames; n++) await new Promise((resolve) => requestAnimationFrame(resolve));
};
const tick = (ms = 30) => new Promise((resolve) => setTimeout(resolve, ms));
const chooser = () => browserPage.getByRole('combobox', { name: 'Choose notebook' });
const notebookOptions = () => browserPage.getByRole('option');

interface Tool {
	signal: AbortSignal;
	input: unknown;
	result: unknown;
	stopped: boolean;
	sessionId: string;
	toolCallId: string;
	arrived: boolean;
}
type Renderer = { toolName: string; mount(container: HTMLElement, tool: Tool): void };

const details = (id: string) => ({
	visualizerId: id,
	revision: 1,
	title: `Notebook ${id}`,
	routeSlug: `${id}-slug`
});

const started: AbortController[] = [];

afterEach(() => {
	vi.useRealTimers();
	started.forEach((abort) => abort.abort(ABORTED));
	started.length = 0;
	document.head.querySelectorAll('style[data-test]').forEach((style) => style.remove());
	document.body.replaceChildren();
});

/** A plugin context with the app controls the lesson notebooks use, and the plugin activated on it. */
async function setup(
	options: { placement?: 'conversation' | 'panel'; trusted?: boolean; canMove?: boolean } = {}
) {
	const style = document.head.appendChild(document.createElement('style'));
	style.dataset.test = 'plugin-styles';
	style.textContent = pluginStyles;
	const abort = new AbortController();
	started.push(abort);
	let placement = options.placement ?? 'conversation';
	let canMove = options.canMove ?? true;
	const placementListeners = new Set<() => void>();
	const savedListeners = new Set<(sessionId: string | null, calls: unknown[]) => void>();
	let savedIds: string[] = [];
	const savedCalls = () =>
		savedIds.map((id) => ({
			toolCallId: id,
			toolName: 'marimo_visualize',
			input: { title: `Notebook ${id}` },
			result: { text: '', isError: false, details: details(id) }
		}));
	const hostListeners = new Set<(hosted: boolean) => void>();
	const removals = new Map<Element, () => void>();
	const renderers: Renderer[] = [];
	const panels: PanelRegistration[] = [];
	const announced: Record<string, unknown>[] = [];
	const available: [string, string, boolean][] = [];
	const requests: string[] = [];
	const ended: string[] = [];
	const notifications = new Map<string, Set<(data: unknown) => void>>();
	const appEvents = new Map<string, Set<() => void>>();
	const snapshot = {
		settings: { ...SETTINGS, trustLocalPython: options.trusted ?? true },
		visualizers: [1, 2, 3].map((n) => ({
			id: `nb-${n}`,
			...details(`nb-${n}`),
			file: `nb-${n}.py`
		})),
		runtime: {
			phase: 'ready',
			port: 9,
			baseUrl: 'http://127.0.0.2:9',
			venvReady: true,
			marimoVersion: '0.25.2',
			installedPackages: [],
			progressMessage: null,
			error: null
		}
	};
	const app = {
		openSettings: vi.fn(),
		openPanel: vi.fn(),
		panelHosted: vi.fn(() => true),
		showConversation: vi.fn(),
		onPanelHostChange(_panel: string, listener: (hosted: boolean) => void) {
			hostListeners.add(listener);
			return () => hostListeners.delete(listener);
		},
		onBeforeRemoval(element: Element, listener: () => void) {
			removals.set(element, listener);
			return () => removals.delete(element);
		},
		lessonItems: {
			placement: () => (canMove ? placement : 'conversation'),
			canMove: () => canMove,
			onChange(listener: () => void) {
				placementListeners.add(listener);
				return () => placementListeners.delete(listener);
			},
			watchSaved(_names: string[], listener: (sessionId: string | null, calls: unknown[]) => void) {
				savedListeners.add(listener);
				listener(SESSION, savedCalls());
				return () => savedListeners.delete(listener);
			}
		}
	};
	const ctx = {
		signal: abort.signal,
		app,
		ui: { ...createPluginUi(abort.signal), highlightCode: async () => [] },
		backend: {
			request: vi.fn(async ({ op, input }: { op: string; input?: { session: string } }) => {
				requests.push(op);
				if (op === 'get-state') return snapshot;
				if (op === 'end-session') return void ended.push(input!.session);
				throw new Error(`unexpected ${op}`);
			})
		},
		onNotification(topic: string, handler: (data: unknown) => void) {
			const set = notifications.get(topic) ?? new Set();
			notifications.set(topic, set);
			set.add(handler);
			return () => set.delete(handler);
		},
		onResync: () => () => {},
		onAppEvent(name: string, handler: () => void) {
			const set = appEvents.get(name) ?? new Set();
			appEvents.set(name, set);
			set.add(handler);
			return () => set.delete(handler);
		},
		announceItem: (item: Record<string, unknown>) => announced.push(item),
		setPanelAvailable: (panel: string, session: string, on: boolean) =>
			available.push([panel, session, on]),
		registerToolRenderer: (renderer: Renderer) => renderers.push(renderer),
		registerPanel: (registration: PanelRegistration) => panels.push(registration),
		registerSettings: () => {}
	};
	activate(ctx);
	await tick();
	const renderer = renderers[0];
	const lessonPanel = panels.find((panel) => panel.id === 'lesson-notebooks')!;
	const calls = new Map<string, AbortController>();
	abort.signal.addEventListener('abort', () => calls.forEach((stop) => stop.abort(ABORTED)));

	function card(container: HTMLElement, id: string, arrived = false) {
		const stop = new AbortController();
		calls.set(id, stop);
		renderer.mount(container, {
			signal: stop.signal,
			input: { title: `Notebook ${id}` },
			result: { text: '', isError: false, details: details(id) },
			stopped: false,
			sessionId: SESSION,
			toolCallId: id,
			arrived
		});
	}
	function mountPanel(container: HTMLElement, itemId?: string) {
		const stop = new AbortController();
		const selectors = new Set<(id: string) => void>();
		lessonPanel.mount(container, {
			sessionId: SESSION,
			itemId,
			signal: stop.signal,
			onSelectItem: (listener: (id: string) => void) => {
				selectors.add(listener);
				return () => selectors.delete(listener);
			}
		} as PanelMountContext);
		return {
			unmount() {
				removals.get(container.firstElementChild!)?.();
				for (const listener of removals.values()) listener();
				stop.abort(ABORTED);
			},
			select: (id: string) => selectors.forEach((listener) => listener(id))
		};
	}
	return {
		ctx,
		app,
		abort,
		card,
		mountPanel,
		stopCard: (id: string) => calls.get(id)?.abort(ABORTED),
		announced,
		ended,
		available,
		requests,
		lessonPanel,
		setPlacement(next: 'conversation' | 'panel') {
			placement = next;
			placementListeners.forEach((listener) => listener());
		},
		/** The lesson's saved notebooks, which exist whether or not their messages are on screen. */
		setSaved(ids: string[]) {
			savedIds = ids;
			savedListeners.forEach((listener) => listener(SESSION, savedCalls()));
		},
		setCanMove(next: boolean) {
			canMove = next;
			placementListeners.forEach((listener) => listener());
		},
		notify: (topic: string, data: unknown) =>
			notifications.get(topic)?.forEach((handler) => handler(data)),
		emit: (name: string) => appEvents.get(name)?.forEach((handler) => handler()),
		host: (hosted: boolean) => hostListeners.forEach((listener) => listener(hosted)),
		beforeRemoval: () => removals.forEach((listener) => listener())
	};
}

/** A conversation column that scrolls, with room for cards, and a side panel next to it. */
function page(height = 400) {
	const scroller = document.body.appendChild(document.createElement('div'));
	scroller.style.cssText = `height:${height}px;overflow-y:auto;width:420px`;
	const panel = document.body.appendChild(document.createElement('div'));
	panel.style.cssText = `height:${height}px;overflow-y:auto;width:420px`;
	const content = panel.appendChild(document.createElement('div'));
	content.style.minHeight = '100%';
	const slot = (parent: HTMLElement) => parent.appendChild(document.createElement('div'));
	const cards = (n: number) =>
		Array.from({ length: n }, () => {
			const item = slot(scroller);
			const spacer = scroller.appendChild(document.createElement('div'));
			spacer.style.height = '1200px';
			return item;
		});
	return { scroller, panel, content, cards, slot };
}

/** The notebook's page tells its card it has finished, as the real bridge does. */
async function finish(frame = iframes()[0], session = 's_page') {
	for (const data of [
		{ type: 'lh-marimo-ready' },
		{ type: 'lh-marimo-session', id: session },
		{ type: 'lh-marimo-settled' }
	])
		window.dispatchEvent(
			new MessageEvent('message', {
				data,
				origin: 'http://127.0.0.2:9',
				source: frame.contentWindow
			})
		);
	await tick(50);
}
const dockShown = (card: HTMLElement) =>
	Boolean(card.querySelector('.lh-marimo-dock')?.getClientRects().length);
const iframes = () => [...document.querySelectorAll('iframe')];
const visible = (root: ParentNode, label: string) =>
	[...root.querySelectorAll('button')]
		.filter((button) => button.getClientRects().length)
		.find((button) => button.textContent === label || button.getAttribute('aria-label') === label);
const press = (root: ParentNode, label: string) => visible(root, label)?.click();

test('a_notebook_card_does_not_start_when_scrolled_into_view_but_waits_for_load_notebook', async () => {
	const { card, requests } = await setup();
	const { cards, scroller } = page();
	const [first] = cards(1);
	card(first, 'nb-1');
	await tick(200);
	expect(iframes()).toHaveLength(0);
	expect(visible(first, 'Load notebook')).toBeTruthy();
	expect(requests).toEqual(['get-state']);
	scroller.scrollTop = 300;
	await tick(100);
	expect(iframes()).toHaveLength(0);
	press(first, 'Load notebook');
	await tick(100);
	expect(iframes()).toHaveLength(1);
	expect(iframes()[0].src).toContain('/nb/nb-1-slug/');
});

test('a_notebook_that_arrives_while_the_learner_watches_starts_by_itself', async () => {
	const { card } = await setup();
	const { cards } = page();
	card(cards(1)[0], 'nb-1', true);
	await tick(300);
	expect(iframes()).toHaveLength(1);
});

test('with_trust_off_the_card_keeps_the_consent_and_runs_nothing', async () => {
	const { card } = await setup({ trusted: false });
	const { cards } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	expect(iframes()).toHaveLength(0);
	expect(first.textContent).toContain('Live Python is off');
	expect(visible(first, 'Load notebook')).toBeFalsy();
});

test('a_card_that_was_never_loaded_is_compact', async () => {
	const { card } = await setup();
	const { cards } = page();
	const [first] = cards(1);
	card(first, 'nb-1');
	await tick(200);
	expect(first.getBoundingClientRect().height).toBeLessThan(200);
	expect(first.textContent).toContain('This notebook runs when you load it.');
});

test('moving_a_notebook_to_the_panel_keeps_one_frame_and_the_same_element', async () => {
	const { card, mountPanel } = await setup();
	const { cards, content } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	await finish();
	const before = iframes()[0];
	expect(first.querySelector('.lh-marimo-dot')?.getAttribute('data-state')).toBe('ready');
	press(first, 'Move to panel');
	mountPanel(content);
	await tick(200);
	expect(iframes()).toHaveLength(1);
	expect(iframes()[0]).toBe(before);
	expect(content.contains(before)).toBe(true);
	expect(dockShown(first)).toBe(true);
	expect(visible(first, 'Show')).toBeTruthy();
	expect(visible(first, 'Move back')).toBeTruthy();
});

test('moving_back_returns_the_notebook_to_its_card_and_keeps_it_running', async () => {
	const { card, mountPanel } = await setup();
	const { cards, content } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	await finish();
	const before = iframes()[0];
	press(first, 'Move to panel');
	mountPanel(content);
	await tick(200);
	press(content, 'Move back to conversation');
	await tick(200);
	expect(iframes()).toHaveLength(1);
	expect(first.contains(iframes()[0])).toBe(true);
	expect(iframes()[0]).toBe(before);
	expect(dockShown(first)).toBe(false);
});

test('closing_the_panel_returns_the_docked_notebook_to_its_card', async () => {
	const { card, mountPanel, host } = await setup();
	const { cards, content } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	await finish();
	press(first, 'Move to panel');
	const panel = mountPanel(content);
	await tick(200);
	host(false);
	panel.unmount();
	await tick(200);
	expect(iframes()).toHaveLength(1);
	expect(first.contains(iframes()[0])).toBe(true);
});

test('choosing_another_notebook_in_the_tab_returns_the_previous_one_to_its_card', async () => {
	const { card, mountPanel } = await setup();
	const { cards, content } = page();
	const [first, second] = cards(2);
	card(first, 'nb-1', true);
	card(second, 'nb-2', true);
	await tick(300);
	press(first, 'Move to panel');
	mountPanel(content);
	await tick(200);
	await chooser().click();
	await browserPage.getByRole('option', { name: 'Notebook nb-2' }).click();
	await tick(250);
	expect(iframes().length).toBeLessThanOrEqual(2);
	expect(content.querySelectorAll('iframe')).toHaveLength(1);
	expect(content.querySelector('iframe')?.src).toContain('/nb-2-slug/');
	expect(dockShown(first)).toBe(false);
	expect(dockShown(second)).toBe(true);
});

test('another_tab_taking_the_stage_parks_the_notebook_and_returning_resumes_the_same_frame', async () => {
	const { card, mountPanel, beforeRemoval } = await setup();
	const { cards, content } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	await finish();
	press(first, 'Move to panel');
	const panel = mountPanel(content);
	await tick(200);
	const frame = iframes()[0];
	beforeRemoval();
	panel.unmount();
	content.replaceChildren();
	await tick(100);
	expect(iframes()).toHaveLength(1);
	expect(content.contains(frame)).toBe(false);
	mountPanel(content);
	await tick(200);
	expect(iframes()).toHaveLength(1);
	expect(iframes()[0]).toBe(frame);
	expect(content.contains(frame)).toBe(true);
});

test('with_the_side_panel_setting_every_notebook_shows_as_a_row_and_none_runs_in_the_conversation', async () => {
	const { card, mountPanel } = await setup({ placement: 'panel' });
	const { cards, content } = page();
	const [first, second] = cards(2);
	card(first, 'nb-1', true);
	card(second, 'nb-2', true);
	await tick(300);
	expect(iframes()).toHaveLength(0);
	expect(dockShown(first)).toBe(true);
	expect(dockShown(second)).toBe(true);
	mountPanel(content);
	await tick(250);
	press(content, 'Load notebook');
	await tick(300);
	expect(content.querySelectorAll('iframe')).toHaveLength(1);
	expect(iframes()).toHaveLength(1);
});

test('move_back_keeps_that_notebook_in_the_conversation_for_this_visit', async () => {
	const { card, mountPanel } = await setup({ placement: 'panel' });
	const { cards, content } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	mountPanel(content);
	await tick(300);
	press(content, 'Load notebook');
	await tick(300);
	press(first, 'Move back');
	await tick(300);
	expect(dockShown(first)).toBe(false);
	expect(content.querySelectorAll('iframe')).toHaveLength(0);
	expect(iframes()).toHaveLength(1);
	expect(first.contains(iframes()[0])).toBe(true);
});

test('a_new_notebook_opens_the_closed_panel_only_with_the_side_panel_setting', async () => {
	const side = await setup({ placement: 'panel' });
	const one = page();
	side.card(one.cards(1)[0], 'nb-1', true);
	expect(side.announced).toEqual([
		expect.objectContaining({ panelId: 'lesson-notebooks', sessionId: SESSION, opens: true })
	]);
	document.body.replaceChildren();
	const conversation = await setup({ placement: 'conversation' });
	const two = page();
	conversation.card(two.cards(1)[0], 'nb-2', true);
	expect(conversation.announced).toEqual([expect.objectContaining({ opens: false })]);
});

test('opening_an_old_lesson_announces_nothing', async () => {
	const { card, announced } = await setup({ placement: 'panel' });
	const { cards } = page();
	card(cards(1)[0], 'nb-1', false);
	expect(announced).toEqual([]);
});

test('on_the_phone_there_is_no_move_to_panel', async () => {
	const { card } = await setup({ canMove: false });
	const { cards } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	expect(visible(first, 'Move to panel')).toBeFalsy();
	expect(iframes()).toHaveLength(1);
});

test('the_tab_exists_only_while_the_conversation_shows_a_notebook', async () => {
	const { card, available, stopCard } = await setup();
	const { cards } = page();
	card(cards(1)[0], 'nb-1', true);
	expect(available.at(-1)).toEqual(['lesson-notebooks', SESSION, true]);
	stopCard('nb-1');
	expect(available.at(-1)).toEqual(['lesson-notebooks', SESSION, false]);
	expect(iframes()).toHaveLength(0);
});

test('removing_a_docked_card_removes_its_frame_so_a_rewind_leaves_nothing_running', async () => {
	const { card, mountPanel, stopCard } = await setup();
	const { cards, content } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	press(first, 'Move to panel');
	mountPanel(content);
	await tick(200);
	stopCard('nb-1');
	await tick(100);
	expect(iframes()).toHaveLength(0);
});

test('disabling_the_plugin_removes_every_frame', async () => {
	const { card, abort } = await setup();
	const { cards } = page();
	card(cards(1)[0], 'nb-1', true);
	await tick(300);
	expect(iframes()).toHaveLength(1);
	abort.abort(ABORTED);
	await tick(100);
	expect(iframes()).toHaveLength(0);
});

test('a_keyboard_move_puts_focus_on_the_control_at_the_destination', async () => {
	const { card, mountPanel } = await setup();
	const { cards, content } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	press(first, 'Move to panel');
	mountPanel(content);
	await tick(200);
	expect(document.activeElement?.getAttribute('aria-label')).toBe('Move back to conversation');
	press(content, 'Move back to conversation');
	await tick(200);
	expect(document.activeElement?.getAttribute('aria-label')).toBe('Move to panel');
});

test('the_marimo_tab_fills_the_full_height_of_a_tall_panel', async () => {
	const { card, mountPanel } = await setup();
	const { cards, content, panel } = page(700);
	card(cards(1)[0], 'nb-1', true);
	await tick(300);
	press(document.body, 'Move to panel');
	mountPanel(content);
	await tick(300);
	const lesson = content.querySelector<HTMLElement>('.lh-marimo-lesson')!;
	expect(lesson.getBoundingClientRect().height).toBeGreaterThanOrEqual(panel.clientHeight - 1);
	const stage = content.querySelector<HTMLElement>('.lh-marimo-lesson-stage')!;
	const docked = content.querySelector<HTMLElement>('.lh-marimo-frame')!;
	expect(docked.getBoundingClientRect().height).toBeGreaterThan(panel.clientHeight - 120);
	expect(docked.getBoundingClientRect().height).toBeLessThanOrEqual(stage.clientHeight + 1);
	expect(panel.scrollHeight).toBeLessThanOrEqual(panel.clientHeight + 1);
});

test('a_loaded_notebook_scrolled_far_away_is_parked_and_returns_when_scrolled_back', async () => {
	const { card } = await setup();
	const { cards, scroller } = page();
	const [first] = cards(2);
	card(first, 'nb-1', true);
	await tick(300);
	await finish();
	const frame = iframes()[0];
	scroller.scrollTop = 2400;
	await tick(300);
	expect(first.contains(frame)).toBe(false);
	expect(first.textContent).toContain('Paused while it is out of view.');
	expect(iframes()).toHaveLength(1);
	scroller.scrollTop = 0;
	await tick(400);
	expect(first.contains(frame)).toBe(true);
});

test('a_notebook_parked_away_is_stopped_after_sixty_seconds_and_says_so', async () => {
	const { card } = await setup();
	const { cards, scroller } = page();
	const [first] = cards(2);
	card(first, 'nb-1', true);
	await tick(300);
	await finish();
	vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
	scroller.scrollTop = 2400;
	await painted();
	expect(iframes()).toHaveLength(1);
	await vi.advanceTimersByTimeAsync(61_000);
	vi.useRealTimers();
	await tick(100);
	expect(iframes()).toHaveLength(0);
	expect(first.textContent).toContain('Stopped to save memory. Changes you made in it are reset.');
	expect(visible(first, 'Load notebook')).toBeTruthy();
});

test('only_one_notebook_waits_parked_when_two_are_scrolled_away', async () => {
	const { card } = await setup();
	const { cards, scroller } = page();
	const [first, second] = cards(3);
	card(first, 'nb-1', true);
	card(second, 'nb-2', true);
	await tick(300);
	await finish();
	scroller.scrollTop = 1900;
	await tick(400);
	expect(iframes()).toHaveLength(2);
	await finish(second.querySelector('iframe')!);
	scroller.scrollTop = 3800;
	await tick(500);
	expect(iframes()).toHaveLength(1);
	expect(first.querySelector('iframe')).toBeNull();
	expect(first.textContent).toContain('Stopped to save memory. Changes you made in it are reset.');
});

test('a_notebook_with_keyboard_focus_is_never_released_by_scrolling_away', async () => {
	const { card } = await setup();
	const { cards, scroller } = page();
	const [first] = cards(2);
	card(first, 'nb-1', true);
	await tick(300);
	iframes()[0].focus();
	scroller.scrollTop = 2400;
	await tick(300);
	expect(first.contains(iframes()[0])).toBe(true);
});

test('a_notebook_removed_from_the_conversation_ends_its_kernel_at_once', async () => {
	const { card, stopCard, ended } = await setup();
	const { cards } = page();
	card(cards(1)[0], 'nb-1', true);
	await tick(300);
	await finish();
	stopCard('nb-1');
	await tick(50);
	expect(ended).toEqual(['s_page']);
});

test('moving_a_notebook_between_its_card_and_the_tab_keeps_its_kernel', async () => {
	const { card, mountPanel, ended } = await setup();
	const { cards, content } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	await finish();
	press(first, 'Move to panel');
	mountPanel(content);
	await tick(200);
	press(content, 'Move back to conversation');
	await tick(200);
	expect(ended).toEqual([]);
});

test('a_notebook_whose_wait_ran_out_ends_its_kernel_at_once', async () => {
	const { card, ended } = await setup();
	const { cards, scroller } = page();
	card(cards(2)[0], 'nb-1', true);
	await tick(300);
	await finish();
	vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
	scroller.scrollTop = 2400;
	await painted();
	await vi.advanceTimersByTimeAsync(61_000);
	vi.useRealTimers();
	await tick(50);
	expect(ended).toEqual(['s_page']);
});

test('leaving_the_session_after_a_scroll_park_leaves_one_owner_for_the_frame', async () => {
	const { card, emit, ended } = await setup();
	const { cards, scroller } = page();
	const [first] = cards(2);
	card(first, 'nb-1', true);
	await tick(300);
	await finish();
	const frame = iframes()[0];
	vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
	scroller.scrollTop = 2400;
	await painted();
	emit('session-leaving');
	scroller.scrollTop = 0;
	await painted();
	expect(first.contains(frame)).toBe(true);
	await vi.advanceTimersByTimeAsync(400_000);
	expect(first.contains(frame)).toBe(true);
	expect(ended).toEqual([]);
});

test('a_reset_ends_the_old_kernel_when_the_new_picture_is_ready', async () => {
	const { card, ended } = await setup();
	const { cards } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	await finish(iframes()[0], 's_old');
	press(first, 'Reset all controls');
	await tick(100);
	expect(iframes()).toHaveLength(2);
	expect(ended).toEqual([]);
	await finish(iframes()[1], 's_new');
	await tick(50);
	expect(iframes()).toHaveLength(1);
	expect(ended).toEqual(['s_old']);
});

test('a_reset_that_fails_or_is_cancelled_still_ends_the_old_kernel', async () => {
	const failing = await setup();
	const one = page();
	const [first] = one.cards(1);
	failing.card(first, 'nb-1', true);
	await tick(300);
	await finish(iframes()[0], 's_old');
	press(first, 'Reset all controls');
	await tick(100);
	window.dispatchEvent(
		new MessageEvent('message', {
			data: { type: 'lh-marimo-error', message: 'broken' },
			origin: 'http://127.0.0.2:9',
			source: iframes()[1].contentWindow
		})
	);
	await tick(50);
	expect(failing.ended).toEqual(['s_old']);
	document.body.replaceChildren();

	const cancelled = await setup();
	const two = page();
	const [second] = two.cards(1);
	cancelled.card(second, 'nb-2', true);
	await tick(300);
	await finish(iframes()[0], 's_first');
	press(second, 'Reset all controls');
	await tick(100);
	cancelled.stopCard('nb-2');
	await tick(50);
	expect(cancelled.ended).toContain('s_first');
});

test('in_a_session_without_the_tab_a_notebook_stays_in_the_conversation_and_waits_for_load_notebook', async () => {
	const { card, setCanMove } = await setup({ placement: 'panel' });
	setCanMove(false);
	const { cards } = page();
	const [first] = cards(1);
	card(first, 'nb-1', false);
	await tick(300);
	expect(visible(first, 'Move to panel')).toBeFalsy();
	expect(dockShown(first)).toBe(false);
	expect(visible(first, 'Load notebook')).toBeTruthy();
});

test('a_docked_notebook_parked_in_a_hidden_tab_is_released_at_once_when_its_card_goes', async () => {
	const { card, mountPanel, beforeRemoval, stopCard, ended } = await setup();
	const { cards, content } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	await finish();
	press(first, 'Move to panel');
	const panel = mountPanel(content);
	await tick(200);
	beforeRemoval();
	panel.unmount();
	content.replaceChildren();
	await tick(100);
	expect(iframes()).toHaveLength(1);
	stopCard('nb-1');
	await tick(100);
	expect(iframes()).toHaveLength(0);
	expect(ended).toEqual(['s_page']);
});

test('moving_back_without_moveBefore_still_starts_a_running_notebook_in_its_card', async () => {
	const moveBefore = Element.prototype.moveBefore;
	// @ts-expect-error the browser may not have it; the plugin must cope.
	delete Element.prototype.moveBefore;
	try {
		const { card, mountPanel } = await setup();
		const { cards, content } = page();
		const [first] = cards(1);
		card(first, 'nb-1', true);
		await tick(300);
		await finish();
		press(first, 'Move to panel');
		mountPanel(content);
		await tick(200);
		press(content, 'Move back to conversation');
		await tick(300);
		expect(iframes()).toHaveLength(1);
		expect(first.contains(iframes()[0])).toBe(true);
		expect(visible(first, 'Load notebook')).toBeFalsy();
	} finally {
		Element.prototype.moveBefore = moveBefore;
	}
});

test('moving_back_before_the_notebook_finished_opening_starts_it_in_its_card', async () => {
	const { card, mountPanel } = await setup();
	const { cards, content } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	press(first, 'Move to panel');
	mountPanel(content);
	await tick(200);
	press(content, 'Move back to conversation');
	await tick(300);
	expect(iframes()).toHaveLength(1);
	expect(first.contains(iframes()[0])).toBe(true);
	expect(visible(first, 'Load notebook')).toBeFalsy();
});

test('a_notebook_that_arrives_while_another_is_docked_leaves_the_dock_alone', async () => {
	const { card, mountPanel, announced } = await setup();
	const { cards, content } = page();
	const [first, second] = cards(2);
	card(first, 'nb-1', true);
	await tick(300);
	await finish();
	press(first, 'Move to panel');
	mountPanel(content);
	await tick(200);
	const frame = iframes()[0];
	card(second, 'nb-2', true);
	await tick(300);
	expect(content.contains(frame)).toBe(true);
	expect(dockShown(first)).toBe(true);
	expect(announced.length).toBeGreaterThan(1);
});

test('moving_back_brings_the_conversation_to_the_main_pane_first', async () => {
	const { card, mountPanel, app } = await setup();
	const { cards, content } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	press(first, 'Move to panel');
	mountPanel(content);
	await tick(200);
	press(content, 'Move back to conversation');
	expect(app.showConversation).toHaveBeenCalled();
});

test('notebooks_above_load_previous_messages_are_listed_in_the_tab_and_open_without_a_card', async () => {
	const { setSaved, available, mountPanel } = await setup();
	const { content } = page();
	setSaved(['nb-1', 'nb-2']);
	expect(available.at(-1)).toEqual(['lesson-notebooks', SESSION, true]);
	mountPanel(content);
	await tick(300);
	press(content, 'Load notebook');
	await tick(300);
	await chooser().click();
	await expect.element(notebookOptions().nth(0)).toHaveTextContent('Notebook nb-2');
	await expect.element(notebookOptions().nth(1)).toHaveTextContent('Notebook nb-1');
	await expect.poll(() => notebookOptions().elements().length).toBe(2);
	expect(iframes()).toHaveLength(1);
	expect(content.contains(iframes()[0])).toBe(true);
	expect(iframes()[0].src).toContain('/nb/nb-2-slug/');
});

test('the_tab_goes_when_the_saved_notebooks_and_cards_are_gone', async () => {
	const { setSaved, available } = await setup();
	setSaved(['nb-1']);
	expect(available.at(-1)).toEqual(['lesson-notebooks', SESSION, true]);
	setSaved([]);
	expect(available.at(-1)).toEqual(['lesson-notebooks', SESSION, false]);
});

test('moving_back_a_notebook_with_no_card_on_screen_just_ends_it', async () => {
	const { setSaved, mountPanel, ended } = await setup();
	const { content } = page();
	setSaved(['nb-1']);
	mountPanel(content, 'nb-1');
	await tick(300);
	await finish();
	press(content, 'Move back to conversation');
	await tick(100);
	expect(iframes()).toHaveLength(0);
	expect(ended).toEqual(['s_page']);
});

test('closing_the_panel_ends_a_notebook_with_no_card_on_screen', async () => {
	const { setSaved, mountPanel, host, ended } = await setup();
	const { content } = page();
	setSaved(['nb-1']);
	const panel = mountPanel(content, 'nb-1');
	await tick(300);
	await finish();
	host(false);
	panel.unmount();
	await tick(100);
	expect(iframes()).toHaveLength(0);
	expect(ended).toEqual(['s_page']);
});

test('a_card_that_mounts_later_takes_over_the_running_notebook_and_show_still_works', async () => {
	const { setSaved, mountPanel, card } = await setup();
	const { cards, content } = page();
	setSaved(['nb-1']);
	mountPanel(content, 'nb-1');
	await tick(300);
	await finish();
	const frame = iframes()[0];
	const [first] = cards(1);
	card(first, 'nb-1');
	await tick(200);
	expect(iframes()).toHaveLength(1);
	expect(iframes()[0]).toBe(frame);
	expect(dockShown(first)).toBe(true);
	press(first, 'Move back');
	await tick(200);
	expect(first.contains(iframes()[0])).toBe(true);
	press(first, 'Move to panel');
	await tick(200);
	expect(iframes()).toHaveLength(1);
	expect(content.contains(iframes()[0])).toBe(true);
});

test('removing_the_card_of_a_notebook_the_lesson_still_saves_keeps_it_listed_but_ends_a_rewound_one', async () => {
	const { setSaved, mountPanel, card, stopCard, available } = await setup();
	const { cards, content } = page();
	const [first] = cards(1);
	setSaved(['nb-1']);
	card(first, 'nb-1', true);
	await tick(300);
	press(first, 'Move to panel');
	mountPanel(content);
	await tick(200);
	stopCard('nb-1');
	setSaved([]);
	await tick(200);
	expect(iframes()).toHaveLength(0);
	expect(available.at(-1)).toEqual(['lesson-notebooks', SESSION, false]);
});

test('a_notebook_parked_when_the_theme_changes_ends_instead_of_running_beside_a_new_copy', async () => {
	const { card, notify, ended } = await setup();
	const { cards, scroller } = page();
	const [first] = cards(2);
	card(first, 'nb-1', true);
	await tick(300);
	await finish();
	scroller.scrollTop = 2400;
	await tick(300);
	expect(iframes()).toHaveLength(1);
	const src = iframes()[0].src;
	const themeMode = src.includes('theme=dark') ? 'light' : 'dark';
	notify(TOPICS.settingsChanged, { ...SETTINGS, revision: 2, themeMode });
	await tick(100);
	expect(iframes()).toHaveLength(0);
	expect(ended).toEqual(['s_page']);
	scroller.scrollTop = 0;
	await tick(300);
	expect(visible(first, 'Load notebook')).toBeTruthy();
});

test('closing_the_panel_with_the_side_panel_setting_ends_a_notebook_with_no_card', async () => {
	for (const hostFirst of [true, false]) {
		const { setSaved, mountPanel, host, ended, abort } = await setup({ placement: 'panel' });
		const { content } = page();
		setSaved(['nb-1']);
		const panel = mountPanel(content, 'nb-1');
		await tick(300);
		await finish();
		if (hostFirst) host(false);
		panel.unmount();
		if (!hostFirst) host(false);
		await tick(100);
		expect(iframes()).toHaveLength(0);
		expect(ended).toEqual(['s_page']);
		abort.abort(ABORTED);
	}
});

test('a_deleted_notebook_leaves_the_tab_though_the_lesson_saved_it', async () => {
	const { setSaved, mountPanel, notify, available } = await setup();
	const { content } = page();
	setSaved(['nb-1', 'nb-2', 'nb-9']);
	mountPanel(content, 'nb-1');
	await tick(300);
	await chooser().click();
	await expect.element(notebookOptions().nth(0)).toHaveTextContent('Notebook nb-2');
	await expect.element(notebookOptions().nth(1)).toHaveTextContent('Notebook nb-1');
	await expect.poll(() => notebookOptions().elements().length).toBe(2);
	notify(TOPICS.visualizerDeleted, { id: 'nb-1' });
	await tick(100);
	await expect.element(notebookOptions().nth(0)).toHaveTextContent('Notebook nb-2');
	await expect.poll(() => notebookOptions().elements().length).toBe(1);
	expect(iframes().filter((frame) => frame.src.includes('nb-1-slug'))).toHaveLength(0);
	notify(TOPICS.visualizerDeleted, { id: 'nb-2' });
	await tick(100);
	expect(available.at(-1)).toEqual(['lesson-notebooks', SESSION, false]);
});

test('opening_the_tab_starts_nothing_until_load_notebook', async () => {
	const { setSaved, mountPanel } = await setup();
	const { content } = page();
	setSaved(['nb-1', 'nb-2']);
	mountPanel(content);
	await tick(300);
	expect(iframes()).toHaveLength(0);
	press(content, 'Load notebook');
	await tick(300);
	expect(iframes()).toHaveLength(1);
	expect(content.contains(iframes()[0])).toBe(true);
});

test('choosing_a_notebook_in_the_tab_starts_it_even_when_it_was_already_on_show', async () => {
	const { setSaved, mountPanel } = await setup();
	const { content } = page();
	setSaved(['nb-1']);
	const panel = mountPanel(content);
	await tick(300);
	expect(iframes()).toHaveLength(0);
	panel.select('nb-1');
	await tick(300);
	expect(iframes()).toHaveLength(1);
});

test('a_notebook_whose_script_failed_to_load_reloads_once_by_itself_then_shows_the_error', async () => {
	const { card } = await setup();
	const { cards } = page();
	const [first] = cards(1);
	card(first, 'nb-1', true);
	await tick(300);
	const fail = async () => {
		window.dispatchEvent(
			new MessageEvent('message', {
				data: {
					type: 'lh-marimo-error',
					message: 'Uncaught TypeError: Failed to fetch dynamically imported module: x/Plot.js'
				},
				origin: 'http://127.0.0.2:9',
				source: iframes()[0].contentWindow
			})
		);
		await tick(200);
	};
	const before = iframes()[0];
	await fail();
	expect(iframes()).toHaveLength(1);
	expect(iframes()[0]).not.toBe(before);
	expect(first.textContent).not.toContain("couldn't render");
	const second = iframes()[0];
	await fail();
	expect(iframes()[0]).toBe(second);
	expect(first.textContent).toContain("Notebook couldn't render");
});
