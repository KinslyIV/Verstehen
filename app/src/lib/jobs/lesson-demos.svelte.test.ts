import '../../routes/layout.css';
import { afterEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import type { Entry } from '#lib/api/client.js';
import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';
import { LessonDemos, lessonDemosOf } from './lesson-demos.svelte.js';
import LessonDemosPanel from './lesson-demos-panel.svelte';

const created: LessonDemos[] = [];

afterEach(() => {
	for (const demos of created.splice(0)) demos.dispose();
	sidePanelNotices.forget('lesson');
	vi.restoreAllMocks();
});

const demo = (
	id: string,
	title: string,
	html = `<p>${title}</p>`,
	details: object = {}
): Entry => ({
	kind: 'marker',
	entry_id: id,
	marker_type: 'subagent-steer',
	content: 'Model-facing note',
	display: true,
	details: { kind: 'demo', job_id: id, result: { title, html }, ...details }
});
const compaction: Entry = {
	kind: 'marker',
	entry_id: 'compaction-1',
	marker_type: 'compaction',
	content: 'Summary',
	display: true,
	details: {}
};

test('the_demo_list_is_newest_first_with_the_titles_the_transcript_cards_show', () => {
	const entries = [demo('d1', 'Pendulum'), demo('d2', 'Orbit'), demo('d3', 'Slope')];
	expect(lessonDemosOf(entries).map((item) => [item.id, item.title])).toEqual([
		['d3', 'Slope'],
		['d2', 'Orbit'],
		['d1', 'Pendulum']
	]);
});

test('a_failed_running_or_other_job_result_is_not_listed', () => {
	const failed = demo('d2', 'Failed', '', {
		result: { title: 'Failed', html: '', notes: 'No browser' }
	});
	const research: Entry = {
		kind: 'marker',
		entry_id: 'r1',
		marker_type: 'subagent-steer',
		content: '',
		display: true,
		details: { kind: 'research', result: { brief: 'Done', sources: [] } }
	};
	const aborted: Entry = {
		kind: 'marker',
		entry_id: 'a1',
		marker_type: 'subagent-abort',
		content: '',
		display: true,
		details: { kind: 'demo', aborted: true }
	};
	const unreadable = demo('u1', 'Broken', '', { result: { title: 'Broken' } });
	const user: Entry = { kind: 'user', entry_id: 'u', text: 'Show me' };
	expect(
		lessonDemosOf([user, demo('d1', 'Working'), failed, research, aborted, unreadable]).map(
			(item) => item.id
		)
	).toEqual(['d1']);
});

test('demos_from_before_a_compaction_still_list', () => {
	const entries = [demo('d1', 'Before'), compaction, demo('d2', 'After')];
	expect(lessonDemosOf(entries).map((item) => item.title)).toEqual(['After', 'Before']);
});

test('an_imported_lessons_demo_with_no_attempt_still_lists', () => {
	const imported: Entry = {
		kind: 'marker',
		entry_id: 'imported-1',
		marker_type: 'subagent-steer',
		content: 'Imported',
		display: true,
		details: {
			job_id: 'j',
			kind: 'demo',
			tool_call_id: 'c',
			result: { title: 'Imported demo', html: '<p>old</p>' }
		}
	};
	expect(lessonDemosOf([imported])).toEqual([
		{ id: 'imported-1', title: 'Imported demo', html: '<p>old</p>' }
	]);
});

test('a_rebuilt_demo_lists_beside_the_old_one_as_the_transcript_shows_both_cards', () => {
	const entries = [demo('d1', 'Pendulum', '<p>v1</p>'), demo('d2', 'Pendulum', '<p>v2</p>')];
	expect(lessonDemosOf(entries).map((item) => [item.id, item.html])).toEqual([
		['d2', '<p>v2</p>'],
		['d1', '<p>v1</p>']
	]);
});

test('demos_in_a_lesson_when_it_opens_are_not_arrivals_and_leave_no_dot', () => {
	sidePanelNotices.markUnseen('lesson', 'demos', 'stale', false);
	const demos = new LessonDemos('lesson', () => [demo('d1', 'Old')]);
	expect(demos.takeArrival(false)).toBeNull();
	expect(sidePanelNotices.hasUnseen('lesson')).toBe(false);
});

test('a_demo_after_opening_is_one_arrival_and_the_first_one_says_the_tab_appeared', () => {
	const lesson = $state({ entries: [] as Entry[] });
	const demos = new LessonDemos('lesson', () => lesson.entries);
	expect(demos.takeArrival(false)).toBeNull();
	lesson.entries = [demo('d1', 'First')];
	expect(demos.takeArrival(false)).toEqual({ tabAppeared: true });
	expect(demos.takeArrival(false)).toBeNull();
	lesson.entries = [...lesson.entries, demo('d2', 'Second')];
	expect(demos.takeArrival(false)).toEqual({ tabAppeared: false });
	expect(demos.takeArrival(false)).toBeNull();
});

test('the_newest_demo_is_selected_until_the_learner_chooses_and_a_choice_survives_arrivals', () => {
	const lesson = $state({ entries: [demo('d1', 'One'), demo('d2', 'Two')] });
	const demos = new LessonDemos('lesson', () => lesson.entries);
	expect(demos.selected?.id).toBe('d2');
	demos.select('d1');
	lesson.entries = [...lesson.entries, demo('d3', 'Three')];
	expect(demos.selected?.id).toBe('d1');
	lesson.entries = lesson.entries.filter((entry) => entry.entry_id !== 'd1');
	expect(demos.selected?.id).toBe('d3');
});

test('an_arrival_never_swaps_the_demo_on_show_while_the_tab_is_in_front', () => {
	const lesson = $state({ entries: [demo('d1', 'One')] });
	const demos = new LessonDemos('lesson', () => lesson.entries);
	demos.hold();
	lesson.entries = [...lesson.entries, demo('d2', 'Two')];
	expect(demos.takeArrival(true)).toEqual({ tabAppeared: false });
	expect(demos.selected?.id).toBe('d1');
});

test('an_arrival_while_away_puts_the_newest_demo_on_show_even_after_a_choice', () => {
	const lesson = $state({ entries: [demo('d1', 'One'), demo('d2', 'Two')] });
	const demos = new LessonDemos('lesson', () => lesson.entries);
	demos.select('d1');
	lesson.entries = [...lesson.entries, demo('d3', 'Three')];
	expect(demos.takeArrival(false)).toEqual({ tabAppeared: false });
	expect(demos.selected?.id).toBe('d3');
});

test('a_rewind_past_an_unseen_demo_leaves_nothing_unseen', () => {
	const lesson = $state({ entries: [demo('d1', 'One')] });
	const demos = new LessonDemos('lesson', () => lesson.entries);
	lesson.entries = [...lesson.entries, demo('d2', 'Two')];
	demos.takeArrival(false);
	expect(demos.hasUnseen).toBe(true);
	lesson.entries = lesson.entries.slice(0, 1);
	expect(demos.hasUnseen).toBe(false);
});

test('a_demo_replayed_after_returning_mid_turn_is_not_an_arrival_again', () => {
	const lesson = $state({ entries: [demo('mid-1', 'One')] });
	new LessonDemos('mid-turn', () => lesson.entries).dispose();
	lesson.entries = [];
	const returned = new LessonDemos('mid-turn', () => lesson.entries);
	lesson.entries = [demo('mid-1', 'One')];
	expect(returned.takeArrival(false)).toBeNull();
	lesson.entries = [...lesson.entries, demo('mid-2', 'Made meanwhile')];
	expect(returned.takeArrival(false)).not.toBeNull();
});

test('streamed_updates_keep_the_same_list_so_nothing_rerenders', () => {
	const lesson = $state({ entries: [demo('d1', 'One')] });
	const demos = new LessonDemos('lesson', () => lesson.entries);
	const before = demos.list;
	lesson.entries = [...lesson.entries, { kind: 'user', entry_id: 'u', text: 'Hi' }];
	expect(demos.list).toBe(before);
	lesson.entries = [...lesson.entries, demo('d2', 'Two')];
	expect(demos.list).not.toBe(before);
});

test('leaving_the_lesson_takes_its_tab_dot_with_it', () => {
	const demos = new LessonDemos('lesson', () => []);
	sidePanelNotices.markUnseen('lesson', 'demos', 'New demo', false);
	expect(sidePanelNotices.hasUnseen('lesson', 'demos')).toBe(true);
	demos.dispose();
	expect(sidePanelNotices.hasUnseen('lesson')).toBe(false);
});

test('the_tab_dot_never_reaches_the_sidebar_row_but_other_dots_do', () => {
	sidePanelNotices.markUnseen('lesson', 'demos', 'New demo', false);
	expect(sidePanelNotices.hasUnseen('lesson', 'demos')).toBe(true);
	expect(sidePanelNotices.hasRowDot('lesson')).toBe(false);
	sidePanelNotices.markUnseen('lesson', 'notebook', 'New in Notebook');
	expect(sidePanelNotices.hasRowDot('lesson')).toBe(true);
	expect(sidePanelNotices.rowDotLabel('lesson')).toBe('New in Notebook');
});

function panel(props: Partial<Parameters<typeof render<typeof LessonDemosPanel>>[1]> = {}) {
	const demos = new LessonDemos('lesson', () => [demo('d1', 'Pendulum'), demo('d2', 'Orbit')]);
	demos.setView(true, true);
	created.push(demos);
	return {
		demos,
		props: {
			demos,
			active: true,
			inverted: false,
			oninvert: vi.fn(),
			onsenderror: vi.fn(),
			...props
		}
	};
}

test('the_tab_shows_the_newest_demo_large_with_the_cards_controls', async () => {
	const { props } = panel();
	const screen = await render(LessonDemosPanel, props);
	(screen.container as HTMLElement).style.height = '480px';
	await expect.element(screen.getByTestId('demo-chooser')).toHaveTextContent('Orbit');
	const frame = screen.getByTestId('demo-iframe');
	await expect.element(frame).toHaveAttribute('sandbox', 'allow-scripts');
	await expect
		.element(screen.getByRole('switch', { name: 'Invert demo brightness' }))
		.toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Zoom demo' })).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Download demo as HTML' })).toBeVisible();
	const area = screen.getByTestId('lesson-demo-area').element();
	expect(area.getBoundingClientRect().height).toBeGreaterThan(300);
	expect((frame.element() as HTMLElement).getBoundingClientRect().height).toBeGreaterThan(
		area.getBoundingClientRect().height - 2
	);
});

test('the_chooser_lists_the_demos_newest_first_and_picks_one', async () => {
	const { props, demos } = panel();
	const screen = await render(LessonDemosPanel, props);
	await screen.getByTestId('demo-chooser').click();
	const choices = chooserItems();
	expect(choices.map((choice) => choice.textContent?.trim())).toEqual(['Orbit', 'Pendulum']);
	(choices[1] as HTMLElement).click();
	await expect.element(screen.getByTestId('demo-chooser')).toHaveTextContent('Pendulum');
	expect(demos.tabItem?.id).toBe('d1');
});

function chooserItems(): Element[] {
	return [...document.querySelectorAll('[data-testid="demo-choice"]')];
}

test('the_frame_sits_in_the_tab_only_while_it_is_in_front_and_then_waits_off_screen', async () => {
	const { props, demos } = panel();
	const screen = await render(LessonDemosPanel, { ...props, active: false });
	await expect.element(screen.getByTestId('demo-chooser')).toBeVisible();
	expect(demos.frames.running).toEqual([]);
	await screen.rerender({ ...props, active: true });
	await expect.element(screen.getByTestId('demo-iframe')).toBeInTheDocument();
	const frame = demos.frames.frameOf('d2')!;
	expect(screen.getByTestId('lesson-demo-area').element().contains(frame)).toBe(true);
	await screen.rerender({ ...props, active: false });
	await expect
		.poll(() => screen.getByTestId('lesson-demo-area').element().contains(frame))
		.toBe(false);
	expect(demos.frames.frameOf('d2')).toBe(frame);
});

test('the_invert_switch_reports_the_choice_and_inverts_the_frame', async () => {
	const { props } = panel();
	const screen = await render(LessonDemosPanel, props);
	await screen.getByRole('switch', { name: 'Invert demo brightness' }).click();
	expect(props.oninvert).toHaveBeenCalledWith(true);
	await screen.rerender({ ...props, inverted: true });
	await expect
		.element(screen.getByTestId('demo-iframe'))
		.toHaveStyle({ filter: 'invert(1) hue-rotate(180deg)' });
});

test('an_error_in_the_demo_offers_send_to_teacher_with_the_cards_words', async () => {
	const { props } = panel();
	const screen = await render(LessonDemosPanel, props);
	const frame = screen.getByTestId('demo-iframe').element() as HTMLIFrameElement;
	await expect.element(screen.getByTestId('demo-iframe')).toBeInTheDocument();
	window.dispatchEvent(
		new MessageEvent('message', {
			data: { type: 'demo-error', message: 'boom' },
			source: frame.contentWindow
		})
	);
	await screen.getByRole('button', { name: 'Send to teacher' }).click();
	expect(props.onsenderror).toHaveBeenCalledWith('The demo "Orbit" threw an error: boom');
});

test('zoom_opens_the_tab_in_place_keeps_its_frame_and_closes_when_the_tab_leaves', async () => {
	const { props } = panel();
	const screen = await render(LessonDemosPanel, props);
	const dialog = screen.getByRole('dialog').element() as HTMLDialogElement;
	await expect.element(screen.getByTestId('demo-iframe')).toBeInTheDocument();
	const frame = screen.getByTestId('demo-iframe').element();
	(screen.getByTestId('demo-zoom').element() as HTMLButtonElement).click();
	expect(dialog.matches(':modal')).toBe(true);
	expect(screen.getByTestId('demo-iframe').element()).toBe(frame);
	window.dispatchEvent(
		new MessageEvent('message', {
			data: { type: 'demo-escape' },
			source: (frame as HTMLIFrameElement).contentWindow
		})
	);
	expect(dialog.open).toBe(false);
	await expect.element(screen.getByRole('button', { name: 'Zoom demo' })).toBeVisible();
	(screen.getByTestId('demo-zoom').element() as HTMLButtonElement).click();
	expect(dialog.open).toBe(true);
	await screen.rerender({ ...props, active: false });
	await expect.poll(() => dialog.open).toBe(false);
});
