import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { getCodeDemo, listCodeDemos, type CodeDemoItem } from '#lib/api/client.js';
import { clientMode } from '#lib/api/connection.js';
import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';
import DemosPanel from './demos-panel.svelte';
import {
	CODE_DEMOS_CHANGED,
	CodeDemosController,
	demoArrived,
	forgetDemoNotices,
	hasDemoNotices,
	hasUnseenDemo
} from './demos.svelte.js';

vi.mock('#lib/api/connection.js', async (original) => ({
	...(await original<typeof import('#lib/api/connection.js')>()),
	clientMode: vi.fn(() => 'sidecar')
}));
vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof import('#lib/api/client.js')>()),
	listCodeDemos: vi.fn(),
	getCodeDemo: vi.fn()
}));

const item = (id: string, state: CodeDemoItem['state'], updated = '1'): CodeDemoItem => ({
	id,
	title: `Demo ${id}`,
	state,
	error: state === 'rejected' ? 'boom' : null,
	updated_at: updated
});

let controllers: CodeDemosController[] = [];
function open(sessionId = 's1') {
	const controller = new CodeDemosController(sessionId);
	controllers.push(controller);
	return controller;
}
const announce = (detail: string) =>
	window.dispatchEvent(new CustomEvent(CODE_DEMOS_CHANGED, { detail }));

beforeEach(() => {
	vi.mocked(clientMode).mockReturnValue('sidecar');
	vi.mocked(getCodeDemo).mockImplementation(async (_id, demoId) => ({
		...item(demoId, 'checked'),
		html: `<p>${demoId}</p>`
	}));
});
afterEach(() => {
	for (const controller of controllers) controller.dispose();
	controllers = [];
	for (const id of ['s1', 's2']) forgetDemoNotices(id);
	sidePanelNotices.messages = [];
	vi.resetAllMocks();
});

test('first_read_selects_the_newest_checked_demo_without_announcing_an_arrival', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('b', 'unchecked'), item('a', 'checked')]);
	const demos = open();
	await vi.waitFor(() => expect(demos.html).toBe('<p>a</p>'));
	expect(demos.selectedId).toBe('a');
	expect(demos.arrived).toBe(false);
});

test('a_new_or_changed_checked_demo_is_selected_and_announced_after_the_first_read', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked')]);
	const demos = open();
	await vi.waitFor(() => expect(demos.loaded).toBe(true));
	vi.mocked(listCodeDemos).mockResolvedValue([item('b', 'checked'), item('a', 'checked')]);
	announce('s1');
	await vi.waitFor(() => expect(demos.selectedId).toBe('b'));
	expect(demos.arrived).toBe(true);
	demos.arrived = false;
	vi.mocked(listCodeDemos).mockResolvedValue([item('b', 'checked'), item('a', 'checked', '2')]);
	announce('s1');
	await vi.waitFor(() => expect(demos.selectedId).toBe('a'));
	expect(demos.arrived).toBe(true);
});

test('a_rejected_draft_does_not_move_the_selection_or_count_as_an_arrival', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked')]);
	const demos = open();
	await vi.waitFor(() => expect(demos.loaded).toBe(true));
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'rejected', '2')]);
	announce('s1');
	await vi.waitFor(() => expect(demos.selected?.state).toBe('rejected'));
	expect(demos.selectedId).toBe('a');
	expect(demos.arrived).toBe(false);
});

test('a_new_title_that_fails_its_check_is_announced_without_moving_the_selection', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked')]);
	const demos = open();
	await vi.waitFor(() => expect(demos.loaded).toBe(true));
	expect(demos.failed).toBe(false);
	vi.mocked(listCodeDemos).mockResolvedValue([item('b', 'rejected'), item('a', 'checked')]);
	announce('s1');
	await vi.waitFor(() => expect(demos.failed).toBe(true));
	expect(demos.arrived).toBe(false);
	expect(demos.selectedId).toBe('a');
	expect(demos.chooserDot).toBe(true);
});

test('the_chooser_dot_waits_for_the_chooser_and_goes_when_the_failed_demo_is_chosen_or_fixed', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked')]);
	const demos = open();
	await vi.waitFor(() => expect(demos.loaded).toBe(true));
	const screen = await render(DemosPanel, { demos });
	vi.mocked(listCodeDemos).mockResolvedValue([item('b', 'rejected'), item('a', 'checked')]);
	announce('s1');
	await expect.element(screen.getByTestId('chooser-dot')).toBeInTheDocument();
	await screen.getByTestId('demo-chooser').click();
	await expect.element(screen.getByTestId('chooser-dot')).not.toBeInTheDocument();
	const labels = screen.getByTestId('demo-choice');
	await expect.element(labels.first()).toMatchTextContent(/failed check/);

	vi.mocked(listCodeDemos).mockResolvedValue([
		item('c', 'rejected'),
		item('b', 'rejected'),
		item('a', 'checked')
	]);
	announce('s1');
	await vi.waitFor(() => expect(demos.unopened.has('c')).toBe(true));
	demos.select('c');
	expect(demos.chooserDot).toBe(false);
	vi.mocked(listCodeDemos).mockResolvedValue([
		item('d', 'rejected'),
		item('c', 'checked', '2'),
		item('b', 'rejected'),
		item('a', 'checked')
	]);
	announce('s1');
	await vi.waitFor(() => expect(demos.unopened.has('d')).toBe(true));
	vi.mocked(listCodeDemos).mockResolvedValue([
		item('d', 'checked', '2'),
		item('c', 'checked', '2'),
		item('b', 'rejected'),
		item('a', 'checked')
	]);
	announce('s1');
	await vi.waitFor(() => expect(demos.unopened.has('d')).toBe(false));
});

test('unnoticed_demos_survive_leaving_the_session_until_the_learner_opens_demos_or_the_chooser', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked')]);
	const first = open();
	await vi.waitFor(() => expect(first.loaded).toBe(true));
	vi.mocked(listCodeDemos).mockResolvedValue([item('b', 'rejected'), item('a', 'checked')]);
	announce('s1');
	await vi.waitFor(() => expect(first.failed).toBe(true));
	first.unseen = true;
	first.dispose();

	const back = open();
	await vi.waitFor(() => expect(back.loaded).toBe(true));
	expect(back.unseen).toBe(true);
	expect(back.chooserDot).toBe(true);
	back.unseen = false;
	back.chooserOpened();
	back.dispose();

	const again = open();
	await vi.waitFor(() => expect(again.loaded).toBe(true));
	expect(again.unseen).toBe(false);
	expect(again.chooserDot).toBe(false);
});

test('a_failure_the_learner_saw_on_the_selected_demo_does_not_come_back_as_unnoticed', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked'), item('b', 'checked')]);
	const demos = open();
	await vi.waitFor(() => expect(demos.selectedId).toBe('a'));
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'rejected', '2'), item('b', 'checked')]);
	announce('s1');
	await vi.waitFor(() => expect(demos.failed).toBe(true));
	demos.noticed();
	demos.dispose();

	const back = open();
	await vi.waitFor(() => expect(back.selectedId).toBe('b'));
	expect(back.chooserDot).toBe(false);
});

test('only_unnoticed_demos_are_remembered_and_deleting_the_session_forgets_them', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked')]);
	const quiet = open();
	await vi.waitFor(() => expect(quiet.loaded).toBe(true));
	quiet.dispose();
	expect(hasDemoNotices('s1')).toBe(false);

	const demos = open();
	await vi.waitFor(() => expect(demos.loaded).toBe(true));
	vi.mocked(listCodeDemos).mockResolvedValue([item('b', 'rejected'), item('a', 'checked')]);
	announce('s1');
	await vi.waitFor(() => expect(demos.failed).toBe(true));
	demos.dispose();
	expect(hasDemoNotices('s1')).toBe(true);
	forgetDemoNotices('s1');
	expect(hasDemoNotices('s1')).toBe(false);
});

test('a_failure_that_was_fixed_while_the_learner_was_away_is_no_longer_waiting', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked')]);
	const first = open();
	await vi.waitFor(() => expect(first.loaded).toBe(true));
	vi.mocked(listCodeDemos).mockResolvedValue([item('b', 'rejected'), item('a', 'checked')]);
	announce('s1');
	await vi.waitFor(() => expect(first.unopened.has('b')).toBe(true));
	first.dispose();

	vi.mocked(listCodeDemos).mockResolvedValue([item('b', 'checked', '2'), item('a', 'checked')]);
	const back = open();
	await vi.waitFor(() => expect(back.loaded).toBe(true));
	expect(back.chooserDot).toBe(false);
});

test('unnoticed_demos_of_one_session_do_not_show_in_another', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked')]);
	const first = open('s1');
	await vi.waitFor(() => expect(first.loaded).toBe(true));
	first.unseen = true;
	const other = open('s2');
	expect(other.unseen).toBe(false);
});

test('an_unchecked_demo_waits_without_any_request_from_this_window_and_shows_once_checked', async () => {
	vi.mocked(listCodeDemos).mockResolvedValueOnce([item('a', 'unchecked')]);
	vi.mocked(getCodeDemo).mockResolvedValueOnce({ ...item('a', 'unchecked'), html: null });
	const demos = open();
	await vi.waitFor(() => expect(demos.selected?.state).toBe('unchecked'));
	expect(demos.html).toBeNull();
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked', '2')]);
	announce('s1');
	await vi.waitFor(() => expect(demos.html).toBe('<p>a</p>'));
	expect(demos.arrived).toBe(true);
});

test('announcements_for_other_sessions_are_ignored_and_dispose_stops_listening', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([]);
	const demos = open();
	await vi.waitFor(() => expect(demos.loaded).toBe(true));
	announce('other');
	demos.dispose();
	announce('s1');
	await new Promise((resolve) => setTimeout(resolve, 20));
	expect(listCodeDemos).toHaveBeenCalledTimes(1);
});

test('the_panel_shows_an_empty_state_then_the_checked_copy_with_a_failed_check_banner', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([]);
	const empty = open();
	const screen = await render(DemosPanel, { demos: empty });
	await expect.element(screen.getByTestId('demos-empty')).toBeInTheDocument();
	screen.unmount();

	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'rejected')]);
	vi.mocked(getCodeDemo).mockResolvedValue({ ...item('a', 'rejected'), html: '<p>last good</p>' });
	const rejected = open('s2');
	const second = await render(DemosPanel, { demos: rejected });
	await expect.element(second.getByTestId('demo-failed-check')).toMatchTextContent(/boom/);
	await expect.element(second.getByTestId('demo-iframe')).toBeInTheDocument();
});

test('choosing_another_demo_clears_the_html_until_its_own_copy_arrives', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked'), item('b', 'checked')]);
	const demos = open();
	await vi.waitFor(() => expect(demos.html).toBe('<p>a</p>'));
	let release: (html: string) => void = () => {};
	vi.mocked(getCodeDemo).mockReturnValue(
		new Promise((resolve) => (release = (html) => resolve({ ...item('b', 'checked'), html })))
	);
	demos.select('b');
	expect(demos.html).toBeNull();
	release('<p>b</p>');
	await vi.waitFor(() => expect(demos.html).toBe('<p>b</p>'));
});

test('detail_responses_finishing_in_reverse_order_never_show_the_older_demo', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked'), item('b', 'checked')]);
	const demos = open();
	await vi.waitFor(() => expect(demos.html).toBe('<p>a</p>'));
	const released = new Map<string, () => void>();
	vi.mocked(getCodeDemo).mockImplementation(
		(_session, demoId) =>
			new Promise((resolve) =>
				released.set(demoId, () =>
					resolve({ ...item(demoId, 'checked'), html: `<p>${demoId}</p>` })
				)
			)
	);
	demos.select('b');
	demos.select('a');
	demos.select('b');
	released.get('b')!();
	await vi.waitFor(() => expect(demos.html).toBe('<p>b</p>'));
	released.get('a')!();
	await new Promise((resolve) => setTimeout(resolve, 20));
	expect(demos.html).toBe('<p>b</p>');
});

test('a_slower_detail_for_the_same_demo_does_not_replace_the_newer_copy', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked')]);
	const demos = open();
	await vi.waitFor(() => expect(demos.html).toBe('<p>a</p>'));
	const answers: ((html: string) => void)[] = [];
	vi.mocked(getCodeDemo).mockImplementation(
		() =>
			new Promise((resolve) => answers.push((html) => resolve({ ...item('a', 'checked'), html })))
	);
	announce('s1');
	await vi.waitFor(() => expect(answers.length).toBe(1));
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked', '2')]);
	announce('s1');
	await vi.waitFor(() => expect(answers.length).toBe(2));
	answers[1]!('<p>newer</p>');
	await vi.waitFor(() => expect(demos.html).toBe('<p>newer</p>'));
	answers[0]!('<p>older</p>');
	await new Promise((resolve) => setTimeout(resolve, 20));
	expect(demos.html).toBe('<p>newer</p>');
});

const passed = { id: 'd1', title: 'Slope' };

test('a_demo_passing_in_a_session_not_on_screen_shows_a_message_and_marks_its_row', () => {
	demoArrived('s2', passed);
	expect(sidePanelNotices.messages).toEqual([
		{ sessionId: 's2', tab: 'demos', itemId: 'd1', label: 'New demo: Slope' }
	]);
	expect(hasUnseenDemo('s2')).toBe(true);
	expect(hasUnseenDemo('s1')).toBe(false);
});

test('a_session_on_screen_shows_no_message_and_no_row_mark_for_its_own_arrivals', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked')]);
	const demos = open('s2');
	await vi.waitFor(() => expect(demos.loaded).toBe(true));
	demoArrived('s2', passed);
	expect(sidePanelNotices.messages).toEqual([]);
	expect(hasUnseenDemo('s2')).toBe(false);
});

test('a_session_that_leaves_the_screen_shows_the_next_arrival_again', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([]);
	const demos = open('s2');
	demos.dispose();
	demoArrived('s2', passed);
	expect(sidePanelNotices.messages).toHaveLength(1);
	expect(hasUnseenDemo('s2')).toBe(true);
});

test('opening_the_session_by_any_route_removes_its_message_and_keeps_the_row_mark_until_demos_is_seen', async () => {
	vi.mocked(listCodeDemos).mockResolvedValue([item('d1', 'checked')]);
	demoArrived('s2', passed);
	const demos = open('s2');
	expect(sidePanelNotices.messages).toEqual([]);
	await vi.waitFor(() => expect(demos.loaded).toBe(true));
	expect(demos.unseen).toBe(true);
	expect(hasUnseenDemo('s2')).toBe(true);
	demos.noticed();
	expect(hasUnseenDemo('s2')).toBe(false);
});

test('the_row_mark_and_the_tab_dot_are_the_same_unseen_flag', async () => {
	demoArrived('s2', passed);
	vi.mocked(listCodeDemos).mockResolvedValue([]);
	const demos = open('s2');
	expect(demos.unseen).toBe(hasUnseenDemo('s2'));
	demos.unseen = false;
	expect(hasUnseenDemo('s2')).toBe(false);
});

test('deleting_the_session_clears_its_row_mark_and_message', () => {
	demoArrived('s2', passed);
	forgetDemoNotices('s2');
	expect(hasUnseenDemo('s2')).toBe(false);
	expect(sidePanelNotices.messages).toEqual([]);
});

test('a_remote_client_gets_neither_a_message_nor_a_row_mark', () => {
	vi.mocked(clientMode).mockReturnValue('remote');
	demoArrived('s2', passed);
	expect(sidePanelNotices.messages).toEqual([]);
	expect(hasUnseenDemo('s2')).toBe(false);
});

test('a_later_demo_of_the_same_session_replaces_the_message_and_keeps_one_mark', () => {
	demoArrived('s2', passed);
	demoArrived('s2', { id: 'd2', title: 'Slope v2' });
	expect(sidePanelNotices.messages.map((message) => message.label)).toEqual(['New demo: Slope v2']);
	expect(hasUnseenDemo('s2')).toBe(true);
});
