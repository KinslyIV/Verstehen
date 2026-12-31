import '../../routes/layout.css';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import type { Entry } from '#lib/api/client.js';
import { lessonDemoPlacement } from '#lib/layout/lesson-demo-placement.svelte.js';
import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';
import { HIDDEN_PARK_MS } from './demo-frames.svelte.js';
import Harness from './fixtures/lesson-harness.svelte';
import { LessonDemos } from './lesson-demos.svelte.js';

const PROBE = `<p>Probe</p><script>var n=0;addEventListener('message',function(){n++;parent.postMessage({type:'probe',origin:performance.timeOrigin,n:n},'*')})</script>`;

const demo = (id: string, title: string): Entry => ({
	kind: 'marker',
	entry_id: id,
	marker_type: 'subagent-steer',
	content: 'note',
	display: true,
	details: { kind: 'demo', job_id: id, result: { title, html: PROBE } }
});

const created: LessonDemos[] = [];

function lesson(...ids: string[]) {
	const entries = ids.map((id) => demo(id, `Demo ${id}`));
	const demos = new LessonDemos('dock', () => entries);
	created.push(demos);
	return { demos, entries };
}

beforeEach(() => lessonDemoPlacement.set('conversation'));

afterEach(async () => {
	vi.useRealTimers();
	await page.viewport(1280, 800);
	for (const demos of created.splice(0)) demos.dispose();
	lessonDemoPlacement.set('conversation');
	sidePanelNotices.forget('dock');
	if (moveBefore) Object.defineProperty(Element.prototype, 'moveBefore', moveBefore);
});

const moveBefore = Object.getOwnPropertyDescriptor(Element.prototype, 'moveBefore');

/** Asks the frame what it remembers: the demo counts the asks and reports its page's start time. */
function probe(frame: HTMLIFrameElement): Promise<{ origin: number; n: number }> {
	return new Promise((resolve) => {
		const listen = (event: MessageEvent) => {
			if (event.source !== frame.contentWindow || event.data?.type !== 'probe') return;
			window.removeEventListener('message', listen);
			clearInterval(timer);
			resolve(event.data);
		};
		window.addEventListener('message', listen);
		const timer = setInterval(() => frame.contentWindow?.postMessage('ask', '*'), 30);
	});
}

const frames = () => [
	...document.querySelectorAll<HTMLIFrameElement>('[data-testid="demo-iframe"]')
];

test('this_browser_can_move_a_frame_without_reloading_it', () => {
	expect(typeof (Element.prototype as { moveBefore?: unknown }).moveBefore).toBe('function');
});

test('a_card_runs_its_demo_in_the_conversation_until_the_learner_moves_it', async () => {
	const { demos, entries } = lesson('d1');
	const screen = await render(Harness, { demos, entries, open: false, visible: false });
	await expect.poll(() => frames().length).toBe(1);
	expect(screen.getByTestId('harness-viewport').element().contains(frames()[0]!)).toBe(true);
	await expect.element(screen.getByTestId('demo-move-to-panel')).toBeVisible();
});

/** The lesson with its card running and the panel closed, as a learner finds it. */
async function lessonWithRunningCard(...ids: string[]) {
	const { demos, entries } = lesson(...ids);
	const screen = await render(Harness, { demos, entries, open: false, visible: false });
	await expect.poll(() => frames().length).toBe(ids.length);
	return { demos, entries, screen };
}

/** Plays what the layout does when the learner presses Move to panel: open the panel on the tab. */
async function openPanelOn(
	screen: Awaited<ReturnType<typeof render>>,
	demos: LessonDemos,
	entries: Entry[]
) {
	await screen.rerender({ demos, entries, open: true, visible: true });
}

const inPanel = (screen: Awaited<ReturnType<typeof render>>, frame: HTMLElement) =>
	screen.getByTestId('harness-panel').element().contains(frame);
const inConversation = (screen: Awaited<ReturnType<typeof render>>, frame: HTMLElement) =>
	screen.getByTestId('harness-viewport').element().contains(frame);

test('moving_to_the_panel_keeps_one_frame_and_its_state_and_leaves_a_compact_row', async () => {
	const { demos, entries, screen } = await lessonWithRunningCard('d1');
	const frame = frames()[0]!;
	const contentWindow = frame.contentWindow;
	const before = await probe(frame);
	await screen.getByRole('button', { name: 'Move to panel' }).click();
	await openPanelOn(screen, demos, entries);
	await expect.poll(() => inPanel(screen, frame)).toBe(true);
	expect(frames()).toEqual([frame]);
	expect(frame.contentWindow).toBe(contentWindow);
	const after = await probe(frame);
	expect(after.origin).toBe(before.origin);
	expect(after.n).toBeGreaterThan(before.n);
	await expect
		.poll(() => screen.getByTestId('demo-docked-row').element().textContent)
		.toContain('In the Demos panel');
	await expect.element(screen.getByRole('button', { name: 'Show' })).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Move back' })).toBeVisible();
	await expect
		.element(screen.getByRole('button', { name: 'Move back to conversation' }))
		.toBeVisible();
});

test('moving_back_returns_the_same_running_frame_to_its_card', async () => {
	const { demos, entries, screen } = await lessonWithRunningCard('d1');
	const frame = frames()[0]!;
	demos.showInPanel('d1');
	await openPanelOn(screen, demos, entries);
	await expect.poll(() => inPanel(screen, frame)).toBe(true);
	const before = await probe(frame);
	await new Promise((resolve) => setTimeout(resolve, 300));
	await screen.getByRole('button', { name: 'Move back to conversation' }).click();
	await expect.poll(() => inConversation(screen, frame)).toBe(true);
	expect(frames()).toEqual([frame]);
	const after = await probe(frame);
	expect(after.origin).toBe(before.origin);
	expect(after.n).toBeGreaterThan(before.n);
});

test('without_moveBefore_the_frame_reloads_but_there_is_never_a_second_copy', async () => {
	Object.defineProperty(Element.prototype, 'moveBefore', { value: undefined, configurable: true });
	const { demos, entries, screen } = await lessonWithRunningCard('d1');
	const before = await probe(frames()[0]!);
	demos.showInPanel('d1');
	await openPanelOn(screen, demos, entries);
	await expect
		.poll(() => screen.getByTestId('harness-panel').element().querySelectorAll('iframe').length)
		.toBe(1);
	expect(frames().length).toBe(1);
	expect((await probe(frames()[0]!)).origin).toBeGreaterThan(before.origin);
});

test('choosing_another_demo_in_the_tab_returns_the_previous_one_to_its_card', async () => {
	const { demos, entries, screen } = await lessonWithRunningCard('d1', 'd2');
	demos.showInPanel('d1');
	await openPanelOn(screen, demos, entries);
	await expect.poll(() => demos.homeOf('d1')).toBe('panel');
	demos.choose('d2');
	expect(demos.homeOf('d1')).toBe('conversation');
	expect(demos.homeOf('d2')).toBe('panel');
	await expect.element(screen.getByTestId('harness-tab-item')).toHaveTextContent('d2');
	await expect.poll(() => demos.frames.running.sort()).toEqual(['d1', 'd2']);
	await expect.poll(() => inPanel(screen, demos.frames.frameOf('d2')!)).toBe(true);
	await expect.poll(() => inConversation(screen, demos.frames.frameOf('d1')!)).toBe(true);
	expect(frames().length).toBe(2);
});

test('closing_the_panel_returns_the_docked_demo_to_the_conversation', async () => {
	const { demos, entries, screen } = await lessonWithRunningCard('d1');
	const frame = frames()[0]!;
	demos.showInPanel('d1');
	await openPanelOn(screen, demos, entries);
	await expect.poll(() => inPanel(screen, frame)).toBe(true);
	const before = await probe(frame);
	await screen.rerender({ demos, entries, open: false, visible: false });
	await expect.poll(() => demos.homeOf('d1')).toBe('conversation');
	await expect.poll(() => inConversation(screen, frame)).toBe(true);
	expect(frames()).toEqual([frame]);
	expect((await probe(frame)).origin).toBe(before.origin);
});

test('another_tab_keeps_the_demo_docked_and_it_is_dropped_after_45_seconds', async () => {
	const { demos, entries, screen } = await lessonWithRunningCard('d1');
	demos.showInPanel('d1');
	await openPanelOn(screen, demos, entries);
	await expect.poll(() => inPanel(screen, demos.frames.frameOf('d1')!)).toBe(true);
	vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
	await screen.rerender({ demos, entries, open: true, visible: false });
	expect(demos.homeOf('d1')).toBe('panel');
	await expect.element(screen.getByTestId('demo-docked-row')).toBeVisible();
	await vi.advanceTimersByTimeAsync(10);
	expect(frames().length).toBe(1);
	expect(demos.frames.frameOf('d1')?.parentElement?.getAttribute('data-testid')).toBe(
		'demo-frame-lot'
	);
	await vi.advanceTimersByTimeAsync(HIDDEN_PARK_MS);
	expect(frames().length).toBe(0);
	await screen.rerender({ demos, entries, open: true, visible: true });
	await expect.poll(() => frames().length).toBe(1);
});

test('only_one_hidden_demo_waits_in_the_side_panel_setting', async () => {
	lessonDemoPlacement.set('panel');
	const { demos, entries } = lesson('d1', 'd2', 'd3');
	await render(Harness, { demos, entries, open: true, visible: true });
	await expect.poll(() => demos.frames.running).toEqual(['d3']);
	demos.choose('d2');
	await expect.poll(() => demos.frames.running.sort()).toEqual(['d2', 'd3']);
	demos.choose('d1');
	await expect.poll(() => demos.frames.running.sort()).toEqual(['d1', 'd2']);
	expect(frames().length).toBe(2);
});

test('the_side_panel_setting_shows_every_demo_as_a_row_and_move_back_keeps_one_in_the_conversation', async () => {
	lessonDemoPlacement.set('panel');
	const { demos, entries } = lesson('d1', 'd2');
	const screen = await render(Harness, { demos, entries, open: false, visible: false });
	await expect.poll(() => screen.getByTestId('demo-docked-row').elements().length).toBe(2);
	expect(frames().length).toBe(0);
	await screen.rerender({ demos, entries, open: true, visible: true });
	await expect.poll(() => frames().length).toBe(1);
	await screen.getByRole('button', { name: 'Move back' }).first().click();
	await expect.poll(() => screen.getByTestId('demo-docked-row').elements().length).toBe(1);
	await expect.element(screen.getByRole('button', { name: 'Move to panel' })).toBeVisible();
});

test('a_demo_returned_while_its_card_is_far_off_screen_is_dropped_at_once', async () => {
	const { demos, entries, screen } = await lessonWithRunningCard('d1');
	demos.showInPanel('d1');
	await openPanelOn(screen, demos, entries);
	await expect.poll(() => inPanel(screen, demos.frames.frameOf('d1')!)).toBe(true);
	const spacer = document.createElement('div');
	spacer.style.height = '5000px';
	screen.getByTestId('harness-viewport').element().prepend(spacer);
	await new Promise((resolve) => setTimeout(resolve, 200));
	demos.moveBack('d1');
	await expect.poll(() => frames().length).toBe(0);
});

test('a_rewind_past_a_docked_demo_releases_its_frame_and_row', async () => {
	const data = $state({
		entries: [demo('d1', 'Demo d1'), demo('d2', 'Demo d2')]
	});
	const live = new LessonDemos('rewind', () => data.entries);
	created.push(live);
	const screen = await render(Harness, {
		demos: live,
		entries: data.entries,
		open: false,
		visible: false
	});
	await expect.poll(() => frames().length).toBe(2);
	live.showInPanel('d2');
	await screen.rerender({ demos: live, entries: data.entries, open: true, visible: true });
	await expect.poll(() => inPanel(screen, live.frames.frameOf('d2')!)).toBe(true);
	data.entries = data.entries.slice(0, 1);
	await screen.rerender({ demos: live, entries: data.entries, open: true, visible: true });
	await expect.poll(() => live.frames.running).toEqual(['d1']);
	await expect.poll(() => frames().length).toBe(1);
	expect(screen.getByTestId('harness-tab-item').elements().length).toBe(0);
});

test('leaving_the_session_removes_every_frame_and_the_parking_lot', async () => {
	const { demos, entries, screen } = await lessonWithRunningCard('d1');
	demos.showInPanel('d1');
	await openPanelOn(screen, demos, entries);
	await screen.rerender({ demos, entries, open: true, visible: false });
	await expect
		.poll(() => demos.frames.frameOf('d1')?.parentElement?.dataset.testid)
		.toBe('demo-frame-lot');
	demos.dispose();
	expect(frames().length).toBe(0);
	expect(document.querySelector('[data-testid="demo-frame-lot"]')).toBeNull();
});

test('on_a_phone_demos_stay_in_the_conversation_whatever_the_setting_and_have_no_move_button', async () => {
	lessonDemoPlacement.set('panel');
	await page.viewport(400, 800);
	const { demos, entries } = lesson('d1');
	const screen = await render(Harness, { demos, entries, open: false, visible: false });
	await expect.poll(() => frames().length).toBe(1);
	expect(inConversation(screen, frames()[0]!)).toBe(true);
	expect(screen.getByTestId('demo-docked-row').elements()).toEqual([]);
	expect(screen.getByTestId('demo-move-to-panel').elements()).toEqual([]);
});

test('a_card_passed_in_a_quick_scroll_never_creates_a_frame_and_one_that_stays_does', async () => {
	const { demos, entries } = lesson('d1');
	const screen = await render(Harness, { demos, entries, open: false, visible: false });
	await expect.poll(() => frames().length).toBe(1);
	demos.dispose();
	await expect.poll(() => frames().length).toBe(0);
	const fresh = lesson('d1');
	const viewport = () =>
		document.querySelector<HTMLElement>('[data-slot="message-scroller-viewport"]')!;
	await screen.rerender({
		demos: fresh.demos,
		entries: fresh.entries,
		open: false,
		visible: false
	});
	const spacer = document.createElement('div');
	spacer.style.height = '6000px';
	viewport().prepend(spacer);
	viewport().scrollTop = 0;
	await new Promise((resolve) => setTimeout(resolve, 250));
	frames().forEach((frame) => frame.remove());
	viewport().scrollTop = 5000;
	await new Promise((resolve) => setTimeout(resolve, 60));
	viewport().scrollTop = 0;
	await new Promise((resolve) => setTimeout(resolve, 500));
	expect(fresh.demos.frames.running).toEqual([]);
	viewport().scrollTop = 6100;
	await expect.poll(() => fresh.demos.frames.running, { timeout: 3000 }).toEqual(['d1']);
});

test('zoom_closes_before_the_demo_moves_by_the_button_or_when_the_tab_takes_it', async () => {
	const { demos, entries, screen } = await lessonWithRunningCard('d1');
	const zoomedOpen = () => screen.getByTestId('demo-card').element().hasAttribute('open');
	await screen.getByTestId('demo-zoom').click();
	await expect.poll(zoomedOpen).toBe(true);
	await screen.getByRole('button', { name: 'Move to panel' }).click();
	await expect.poll(zoomedOpen).toBe(false);

	await screen.getByTestId('demo-zoom').click();
	await expect.poll(zoomedOpen).toBe(true);
	await openPanelOn(screen, demos, entries);
	await expect.poll(() => demos.homeOf('d1')).toBe('panel');
	await expect.poll(zoomedOpen).toBe(false);
});

test('a_keyboard_move_puts_focus_on_the_control_at_the_destination_and_a_pointer_move_leaves_it', async () => {
	const { demos, entries, screen } = await lessonWithRunningCard('d1');
	await openPanelOn(screen, demos, entries);
	demos.showInPanel('d1', true);
	await expect
		.poll(() => document.activeElement?.getAttribute('data-testid'))
		.toBe('demo-move-back-to-conversation');
	demos.moveBack('d1', true);
	await expect
		.poll(() => document.activeElement?.getAttribute('data-testid'))
		.toBe('demo-move-to-panel');
	(document.activeElement as HTMLElement).blur();
	demos.showInPanel('d1');
	await new Promise((resolve) => setTimeout(resolve, 200));
	expect(document.activeElement).toBe(document.body);
});

test('a_card_above_the_reading_position_changing_height_does_not_move_the_text_being_read', async () => {
	const { demos, entries, screen } = await lessonWithRunningCard('d1', 'd2');
	await openPanelOn(screen, demos, entries);
	const viewport = screen.getByTestId('harness-viewport').element();
	const items = [...viewport.querySelectorAll<HTMLElement>('[data-slot="message-scroller-item"]')];
	const first = items[0]!;
	const second = items[1]!;
	const room = viewport.appendChild(document.createElement('div'));
	room.style.height = '2000px';
	const tall = first.offsetHeight;
	viewport.scrollTop = tall + 40;
	await new Promise((resolve) => setTimeout(resolve, 100));
	const before = second.getBoundingClientRect().top - viewport.getBoundingClientRect().top;
	demos.showInPanel('d1');
	await expect.poll(() => first.offsetHeight).toBeLessThan(tall);
	const after = second.getBoundingClientRect().top - viewport.getBoundingClientRect().top;
	expect(Math.abs(after - before)).toBeLessThanOrEqual(2);
});

test('a_docked_demo_fills_the_full_height_of_a_tall_tab', async () => {
	const { demos, entries, screen } = await lessonWithRunningCard('d1');
	demos.showInPanel('d1');
	await openPanelOn(screen, demos, entries);
	const panel = screen.getByTestId('harness-panel').element();
	await expect.poll(() => inPanel(screen, demos.frames.frameOf('d1')!)).toBe(true);
	const frame = demos.frames.frameOf('d1')!;
	await expect
		.poll(() => frame.getBoundingClientRect().height)
		.toBeGreaterThan(panel.clientHeight - 150);
	expect(frame.getBoundingClientRect().bottom).toBeLessThanOrEqual(
		panel.getBoundingClientRect().bottom + 1
	);
});

test('a_demo_above_load_previous_messages_opens_in_the_tab_and_moving_back_just_releases_it', async () => {
	const { demos, entries } = lesson('d1', 'd2');
	const screen = await render(Harness, {
		demos,
		entries: entries.slice(1),
		open: false,
		visible: false
	});
	await expect.poll(() => frames().length).toBe(1);
	demos.showInPanel('d1');
	await screen.rerender({ demos, entries: entries.slice(1), open: true, visible: true });
	await expect.poll(() => demos.frames.running.sort()).toEqual(['d1', 'd2']);
	await expect.poll(() => inPanel(screen, demos.frames.frameOf('d1')!)).toBe(true);
	demos.moveBack('d1');
	await expect.poll(() => demos.frames.running).toEqual(['d2']);
	await expect.poll(() => frames().length).toBe(1);
	await screen.rerender({ demos, entries, open: true, visible: true });
	await expect
		.poll(() => screen.getByRole('button', { name: 'Move to panel' }).elements().length)
		.toBe(2);
	await screen.getByRole('button', { name: 'Move to panel' }).first().click();
	await expect.poll(() => demos.tabItem?.id).toBe('d1');
});

test('on_a_phone_the_tab_screen_borrows_the_running_frame_and_gives_it_back_on_leaving', async () => {
	await page.viewport(400, 800);
	const { demos, entries } = lesson('d1');
	const screen = await render(Harness, { demos, entries, open: false, visible: false });
	await expect.poll(() => frames().length).toBe(1);
	const frame = frames()[0]!;
	const before = await probe(frame);
	await screen.rerender({ demos, entries, open: true, visible: true });
	await expect.poll(() => inPanel(screen, frame)).toBe(true);
	expect(frames()).toEqual([frame]);
	await screen.rerender({ demos, entries, open: false, visible: false });
	await expect.poll(() => inConversation(screen, frame)).toBe(true);
	expect(frames()).toEqual([frame]);
	const after = await probe(frame);
	expect(after.origin).toBe(before.origin);
	expect(after.n).toBeGreaterThan(before.n);
});

test('a_docked_demo_keeps_its_state_when_its_tab_moves_to_the_main_pane', async () => {
	const { demos, entries } = lesson('d1');
	const screen = await render(Harness, { demos, entries, open: false, visible: false });
	await expect.poll(() => frames().length).toBe(1);
	const frame = frames()[0]!;
	demos.showInPanel('d1');
	await screen.rerender({ demos, entries, open: true, visible: true });
	await expect.poll(() => inPanel(screen, frame)).toBe(true);
	const before = await probe(frame);
	await screen.rerender({ demos, entries, open: true, visible: true, main: true });
	await expect.poll(() => screen.getByTestId('harness-main').element().contains(frame)).toBe(true);
	expect(frames()).toEqual([frame]);
	const after = await probe(frame);
	expect(after.origin).toBe(before.origin);
	expect(after.n).toBeGreaterThan(before.n);
});
