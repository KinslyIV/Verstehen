import { expect, test } from 'vitest';
import {
	closePane,
	closePaneById,
	closeTab,
	createTab,
	emptyLayout,
	fromPersistedLayout,
	hasSavedLayout,
	MAX_LAYOUT_TABS,
	selectTab,
	setSplitRatio,
	splitPane,
	tabLabel,
	toPersistedLayout
} from './layout.js';

function twoTabs() {
	return createTab(createTab(emptyLayout(), 'shell'), 'claude');
}

test('new_tabs_are_added_selected_and_selectable', () => {
	const layout = twoTabs();
	expect(layout.tabs.map((tab) => tab.panes[0]!.kind)).toEqual(['shell', 'claude']);
	expect(layout.activeTabId).toBe(layout.tabs[1]!.id);
	expect(selectTab(layout, layout.tabs[0]!.id).activeTabId).toBe(layout.tabs[0]!.id);
	expect(selectTab(layout, 'missing')).toBe(layout);
});

test('splitting_right_or_down_adds_a_second_pane_and_a_second_split_is_refused', () => {
	const layout = createTab(emptyLayout());
	const tabId = layout.tabs[0]!.id;
	const right = splitPane(layout, tabId, 'right');
	expect(right.tabs[0]).toMatchObject({ direction: 'right', ratio: 0.5 });
	expect(right.tabs[0]!.panes).toHaveLength(2);
	expect(splitPane(layout, tabId, 'down').tabs[0]!.direction).toBe('down');
	expect(splitPane(right, tabId, 'down')).toBe(right);
});

test('split_ratio_is_clamped', () => {
	const base = createTab(emptyLayout());
	const tabId = base.tabs[0]!.id;
	expect(setSplitRatio(base, tabId, 0.01).tabs[0]!.ratio).toBe(0.15);
	expect(setSplitRatio(base, tabId, 0.99).tabs[0]!.ratio).toBe(0.85);
	expect(setSplitRatio(base, tabId, 0.3).tabs[0]!.ratio).toBe(0.3);
});

test('closing_one_of_two_panes_collapses_the_split_and_the_last_pane_closes_the_tab', () => {
	const base = twoTabs();
	const tab = base.tabs[1]!;
	const split = splitPane(base, tab.id, 'down');
	const [first, second] = split.tabs[1]!.panes;
	const collapsed = closePane(split, tab.id, second!.id);
	expect(collapsed.tabs[1]).toMatchObject({ direction: null });
	expect(collapsed.tabs[1]!.panes.map((pane) => pane.id)).toEqual([first!.id]);
	const closed = closePane(collapsed, tab.id, first!.id);
	expect(closed.tabs).toHaveLength(1);
	expect(closed.activeTabId).toBe(base.tabs[0]!.id);
});

test('closing_the_active_tab_selects_its_neighbour', () => {
	const layout = twoTabs();
	const [first, second] = layout.tabs;
	expect(closeTab(layout, second!.id).activeTabId).toBe(first!.id);
	const selected = selectTab(layout, first!.id);
	expect(closeTab(selected, first!.id).activeTabId).toBe(second!.id);
	expect(closeTab(layout, 'missing')).toBe(layout);
});

test('persisted_layouts_round_trip_without_terminal_ids', () => {
	const base = twoTabs();
	const split = setSplitRatio(splitPane(base, base.tabs[0]!.id, 'right'), base.tabs[0]!.id, 0.3);
	const persisted = toPersistedLayout(split);
	expect(JSON.stringify(persisted)).not.toContain('terminalId');
	const restored = fromPersistedLayout(JSON.parse(JSON.stringify(persisted)));
	expect(toPersistedLayout(restored)).toEqual(persisted);
	expect(restored.tabs.flatMap((tab) => tab.panes).every((pane) => pane.terminalId === null)).toBe(
		true
	);
});

test('malformed_persisted_layouts_fall_back_safely', () => {
	for (const raw of [
		null,
		'x',
		7,
		[],
		{},
		{ tabs: 'no' },
		{ tabs: [null, { id: 1 }, { id: 'a' }] }
	])
		expect(fromPersistedLayout(raw)).toEqual(emptyLayout());
	const partial = fromPersistedLayout({
		activeTabId: 'gone',
		tabs: [
			{
				id: 'a',
				direction: 'sideways',
				ratio: 9,
				panes: [
					{ id: 'p1', kind: 'shell' },
					{ id: 'p2', kind: 'bogus' },
					{ id: 'p3', kind: 'codex' },
					{ id: 'p4', kind: 'shell' }
				]
			}
		]
	});
	expect(partial.activeTabId).toBe('a');
	expect(partial.tabs[0]).toMatchObject({ direction: 'right', ratio: 0.85 });
	expect(partial.tabs[0]!.panes.map((pane) => pane.id)).toEqual(['p1', 'p3']);
});

test('a_tab_is_labelled_by_its_pane_kinds_without_repeating_a_kind', () => {
	const shell = createTab(emptyLayout(), 'shell');
	const tabId = shell.tabs[0]!.id;
	const twoShells = splitPane(shell, tabId, 'right', 'shell');
	expect(tabLabel(shell.tabs[0]!)).toBe('Shell');
	expect(tabLabel(twoShells.tabs[0]!)).toBe('Shell');
	expect(tabLabel(splitPane(shell, tabId, 'right', 'codex').tabs[0]!)).toBe('Shell + Codex');
	expect(tabLabel(splitPane(shell, tabId, 'right', 'pi').tabs[0]!)).toBe('Shell + Pi');
});

test('an_explicitly_saved_empty_layout_is_distinct_from_a_never_saved_one', () => {
	expect(hasSavedLayout(null)).toBe(false);
	expect(hasSavedLayout(undefined)).toBe(false);
	expect(hasSavedLayout({ tabs: [], activeTabId: null })).toBe(true);
	expect(fromPersistedLayout({ tabs: [], activeTabId: null }).tabs).toEqual([]);
});

test('creating_a_tab_at_the_tab_limit_is_a_no_op', () => {
	let layout = emptyLayout();
	for (let n = 0; n < MAX_LAYOUT_TABS; n += 1) layout = createTab(layout);
	expect(layout.tabs).toHaveLength(MAX_LAYOUT_TABS);
	expect(createTab(layout, 'claude')).toBe(layout);
});

test('a_pane_is_closed_by_id_in_whichever_tab_holds_it_and_an_unknown_id_changes_nothing', () => {
	const base = twoTabs();
	const split = splitPane(base, base.tabs[1]!.id, 'right');
	const [first, second] = split.tabs[1]!.panes;
	const collapsed = closePaneById(split, second!.id);
	expect(collapsed.tabs[1]!.panes.map((pane) => pane.id)).toEqual([first!.id]);
	expect(closePaneById(collapsed, first!.id).tabs).toHaveLength(1);
	expect(closePaneById(split, 'missing')).toBe(split);
});
