import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { checkCodeDemo, getCodeDemo, listCodeDemos, type CodeDemoItem } from '#lib/api/client.js';
import DemosPanel from './demos-panel.svelte';
import { CODE_DEMOS_CHANGED, CodeDemosController } from './demos.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof import('#lib/api/client.js')>()),
	listCodeDemos: vi.fn(),
	getCodeDemo: vi.fn(),
	checkCodeDemo: vi.fn()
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
	vi.mocked(getCodeDemo).mockImplementation(async (_id, demoId) => ({
		...item(demoId, 'checked'),
		html: `<p>${demoId}</p>`
	}));
	vi.mocked(checkCodeDemo).mockResolvedValue(item('x', 'checked'));
});
afterEach(() => {
	for (const controller of controllers) controller.dispose();
	controllers = [];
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

test('an_unchecked_demo_is_checked_once_in_this_window_then_the_list_is_read_again', async () => {
	vi.mocked(listCodeDemos).mockResolvedValueOnce([item('a', 'unchecked')]);
	vi.mocked(listCodeDemos).mockResolvedValue([item('a', 'checked', '2')]);
	const demos = open();
	await vi.waitFor(() => expect(demos.selected?.state).toBe('checked'));
	expect(checkCodeDemo).toHaveBeenCalledTimes(1);
	expect(vi.mocked(checkCodeDemo).mock.calls[0]![1]).toBe('a');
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
