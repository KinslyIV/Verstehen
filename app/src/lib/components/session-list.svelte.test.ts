import '../../routes/layout.css';
import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page, userEvent } from 'vitest/browser';
import type { SessionItem, SourceDirectory } from '#lib/api/client.js';
import { demoArrived, forgetDemoNotices } from '#lib/code/demos.svelte.js';
import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';
import { sessionKindFilter } from '#lib/session/session-kind-filter.svelte.js';
import SessionList from './session-list.svelte';

const mockGoto = vi.hoisted(() => vi.fn(async () => {}));
const mockPage = vi.hoisted(() => ({
	route: { id: '/(lesson)/session/[id]' },
	params: { id: 's1' } as { id?: string }
}));
const mockApi = vi.hoisted(() => ({
	sessions: [] as SessionItem[],
	directory: {
		revision: 0,
		organization: { version: 1, folders: [], placements: {} },
		sources: []
	} as SourceDirectory
}));

vi.mock('$app/navigation', () => ({ goto: mockGoto }));
vi.mock('$app/state', () => ({ page: mockPage, navigating: { to: null } }));
vi.mock('#lib/api/client.js', async (importOriginal) => {
	const actual = await importOriginal<typeof import('#lib/api/client.js')>();
	return {
		...actual,
		listSessions: vi.fn(async () => mockApi.sessions),
		getSessionItem: vi.fn(
			async (id: string) => mockApi.sessions.find((session) => session.id === id) ?? null
		),
		setSessionArchived: vi.fn(async (id: string, archived: boolean) => {
			mockApi.sessions = mockApi.sessions.map((session) =>
				session.id === id ? { ...session, archived } : session
			);
			const updated = mockApi.sessions.find((session) => session.id === id);
			return { title: updated?.title ?? '', archived };
		}),
		listSyllabi: vi.fn(async () => []),
		getSourceDirectory: vi.fn(async () => mockApi.directory),
		getSessionCoverage: vi.fn(async () => null),
		organizeSources: vi.fn(async () => ({}))
	};
});

const makeSession = (patch: Partial<SessionItem>): SessionItem => ({
	id: 's1',
	title: 'Session 1',
	kind: 'teach',
	updated_at: '2026-01-01T00:00:00Z',
	busy: false,
	...patch
});

beforeEach(() => {
	localStorage.clear();
	mockGoto.mockClear();
	mockPage.params = { id: 's1' };
	sessionKindFilter.clear();
	mockApi.sessions = [
		makeSession({ id: 's1', title: 'Linear Algebra', kind: 'teach', pending_question: true }),
		makeSession({ id: 's2', title: 'Practice Proofs', kind: 'practice' }),
		makeSession({ id: 's3', title: 'General Chat', kind: 'chat' })
	];
	mockApi.directory = {
		revision: 1,
		organization: {
			version: 1,
			folders: [
				{
					id: 'f1',
					name: 'Maths',
					parent_id: null,
					created_at: '2026-01-01T00:00:00Z'
				}
			],
			placements: {
				s1: { folder_id: 'f1' }
			}
		},
		sources: []
	};
	localStorage.setItem('verstehen-sidebar-open-folders', JSON.stringify(['f1']));
});

test('pinning_keeps_the_original_row_and_allows_renaming_from_the_shortcut', async () => {
	render(SessionList);

	const treeRow = page.getByTestId('sidebar-row-tree:s1');
	await expect.element(treeRow).toBeVisible();
	await expect.element(treeRow.getByTestId('session-waiting')).toBeVisible();

	await treeRow.getByTestId('session-row-menu').click();
	await page.getByRole('menuitem', { name: 'Pin', exact: true }).click();
	await expect
		.element(page.getByRole('menuitem', { name: 'Rename', exact: true }))
		.not.toBeInTheDocument();

	const pinned = page.getByTestId('sidebar-pinned');
	const pinnedRow = page.getByTestId('sidebar-row-pinned:s1');
	await expect.element(pinned).toBeVisible();
	await expect.element(pinnedRow).toBeVisible();
	await expect.element(treeRow).toBeVisible();

	// Renaming from the pinned row opens only the pinned row's editor, not the duplicate tree row.
	await pinnedRow.getByTestId('session-row-menu').click();
	await page.getByRole('menuitem', { name: 'Rename', exact: true }).click();
	await expect.element(pinned.getByRole('textbox')).toBeVisible();
	await expect.element(treeRow.getByRole('link', { name: /Linear Algebra/ })).toBeVisible();
	await userEvent.keyboard('{Escape}');
});

test('searching_hides_duplicate_shortcuts_and_clear_restores_them', async () => {
	localStorage.setItem('verstehen-sidebar-pinned-sessions', JSON.stringify(['s1']));
	await render(SessionList);
	const pinned = page.getByTestId('sidebar-pinned');
	await expect.element(pinned).toBeVisible();
	const search = page.getByTestId('session-search');
	await search.fill('Linear');
	await expect.element(pinned).not.toBeInTheDocument();
	await expect.element(page.getByTestId('session-search-clear')).toBeVisible();
	await page.getByTestId('session-search-clear').click();
	await expect.element(search).toHaveValue('');
	await expect.element(pinned).toBeVisible();
});

test('pinned_shortcuts_honor_filters_empty_state_clears_and_keyboard_walk_distinguishes_rows', async () => {
	localStorage.setItem('verstehen-sidebar-pinned-sessions', JSON.stringify(['s1']));
	render(SessionList);

	await expect.element(page.getByTestId('sidebar-pinned')).toBeVisible();

	// Keyboard walk visits the pinned shortcut first, then the tree row with distinct keys.
	const search = page.getByTestId('session-search');
	await search.click();
	await userEvent.keyboard('{ArrowDown}');
	await expect
		.element(page.getByTestId('sidebar-row-pinned:s1'))
		.toHaveAttribute('data-walked', 'true');
	await expect
		.element(page.getByTestId('sidebar-row-tree:s1'))
		.toHaveAttribute('data-walked', 'false');
	await userEvent.keyboard('{ArrowDown}');
	await expect
		.element(page.getByTestId('sidebar-row-pinned:s1'))
		.toHaveAttribute('data-walked', 'false');
	await expect
		.element(page.getByTestId('sidebar-row-tree:s1'))
		.toHaveAttribute('data-walked', 'true');

	// Filtering to Chat hides the pinned Teaching session and offers Clear filters.
	sessionKindFilter.set(['chat']);
	await expect.element(page.getByTestId('sidebar-pinned')).not.toBeInTheDocument();
	await expect.element(page.getByTestId('session-kind-clear')).toBeVisible();

	// Unmatched search + filter shows the combined empty-state recovery action.
	await search.fill('nonexistent');
	await expect.element(page.getByTestId('session-empty-clear-all')).toBeVisible();
	await page.getByTestId('session-empty-clear-all').click();
	await expect.element(search).toHaveValue('');
	await expect.element(page.getByTestId('sidebar-pinned')).toBeVisible();
});

test('archiving_preserves_the_pin_folder_and_pending_question_and_is_searchable', async () => {
	localStorage.setItem('verstehen-sidebar-pinned-sessions', JSON.stringify(['s1']));
	await render(SessionList);
	const pinned = page.getByTestId('sidebar-row-pinned:s1');
	const tree = page.getByTestId('sidebar-row-tree:s1');
	const archived = page.getByTestId('sidebar-row-archive:s1');
	await pinned.getByTestId('session-row-menu').click();
	await page.getByRole('menuitem', { name: 'Archive', exact: true }).click();
	await expect.element(pinned).not.toBeInTheDocument();
	await expect.element(tree).not.toBeInTheDocument();
	await expect.element(archived).not.toBeInTheDocument();
	await expect
		.element(page.getByRole('button', { name: 'Archived 1' }))
		.toHaveAttribute('aria-expanded', 'false');
	const search = page.getByTestId('session-search');
	await search.fill('Linear');
	await expect.element(archived.getByTestId('session-waiting')).toBeVisible();
	await expect.element(page.getByTestId('session-list-empty')).not.toBeInTheDocument();
	sessionKindFilter.set(['chat']);
	await expect.element(archived).not.toBeInTheDocument();
	sessionKindFilter.set([]);
	await search.click();
	await userEvent.keyboard('{ArrowDown}');
	await expect.element(archived).toHaveAttribute('data-walked', 'true');
	await archived.getByTestId('session-row-menu').click();
	await page.getByRole('menuitem', { name: 'Restore to sidebar' }).click();
	await expect.element(archived).not.toBeInTheDocument();
	await page.getByTestId('session-search-clear').click();
	await expect.element(tree).toBeVisible();
	await expect.element(pinned).toBeVisible();
	expect(mockApi.directory.organization.placements?.s1?.folder_id).toBe('f1');
	expect(localStorage.getItem('verstehen-sidebar-archived-sessions')).toBeNull();
});

test('archive_changes_from_sync_refresh_and_exact_matches_rank_first', async () => {
	mockApi.sessions.push(
		makeSession({ id: 's4', title: 'Algebra', updated_at: '2025-01-01T00:00:00Z' })
	);
	await render(SessionList);
	await expect.element(page.getByTestId('sidebar-row-tree:s4')).toBeVisible();
	mockApi.sessions = mockApi.sessions.map((session) =>
		session.id === 's4' ? { ...session, archived: true } : session
	);
	window.dispatchEvent(new CustomEvent('verstehen:session-list-changed', { detail: 's4' }));
	await expect.element(page.getByTestId('sidebar-row-tree:s4')).not.toBeInTheDocument();
	await page.getByTestId('sidebar-row-tree:s1').getByTestId('session-row-menu').click();
	await page.getByRole('menuitem', { name: 'Archive', exact: true }).click();
	expect(
		mockApi.sessions.filter((session) => session.archived).map((session) => session.id)
	).toEqual(['s1', 's4']);
	const search = page.getByTestId('session-search');
	await search.fill('Algebra');
	await userEvent.keyboard('{ArrowDown}');
	await expect
		.element(page.getByTestId('sidebar-row-archive:s4'))
		.toHaveAttribute('data-walked', 'true');
});

test('waiting_for_input_filter_narrows_to_pending_sessions_and_clears_via_chip', async () => {
	await render(SessionList);
	await expect.element(page.getByTestId('sidebar-row-tree:s1')).toBeVisible();
	await expect.element(page.getByTestId('sidebar-row-tree:s2')).toBeVisible();
	await expect.element(page.getByTestId('sidebar-row-tree:s3')).toBeVisible();

	await page.getByTestId('session-kind-filter').click();
	await page.getByTestId('status-filter-waiting').click();
	await userEvent.keyboard('{Escape}');

	await expect.element(page.getByTestId('status-chip-waiting')).toBeVisible();
	await expect.element(page.getByTestId('sidebar-row-tree:s1')).toBeVisible();
	await expect.element(page.getByTestId('sidebar-row-tree:s2')).not.toBeInTheDocument();
	await expect.element(page.getByTestId('sidebar-row-tree:s3')).not.toBeInTheDocument();

	await page.getByTestId('status-chip-waiting').click();
	await expect.element(page.getByTestId('status-chip-waiting')).not.toBeInTheDocument();
	await expect.element(page.getByTestId('sidebar-row-tree:s2')).toBeVisible();
	await expect.element(page.getByTestId('sidebar-row-tree:s3')).toBeVisible();
});

test('a_new_demo_mark_sits_beside_the_waiting_mark_and_goes_when_the_demos_are_seen', async () => {
	mockApi.sessions = [
		makeSession({ id: 's4', title: 'Code App', kind: 'code', pending_question: true })
	];
	render(SessionList);
	const row = page.getByTestId('sidebar-row-tree:s4');
	await expect.element(row.getByTestId('session-waiting')).toBeVisible();
	await expect.element(row.getByTestId('session-demo-dot')).not.toBeInTheDocument();

	demoArrived('s4', { id: 'd1', title: 'Slope' });
	await expect.element(row.getByRole('img', { name: 'New demo' })).toBeVisible();
	await expect.element(row.getByTestId('session-waiting')).toBeVisible();

	forgetDemoNotices('s4');
	await expect.element(row.getByTestId('session-demo-dot')).not.toBeInTheDocument();
	await expect.element(row.getByTestId('session-waiting')).toBeVisible();
});

test('a_plugin_tabs_unseen_item_marks_the_row_with_its_own_words_until_it_is_seen', async () => {
	mockApi.sessions = [makeSession({ id: 's5', title: 'Code App', kind: 'code' })];
	render(SessionList);
	const row = page.getByTestId('sidebar-row-tree:s5');
	sidePanelNotices.markUnseen('s5', 'plugin:nb:book', 'New in Notebook');
	await expect.element(row.getByRole('img', { name: 'New in Notebook' })).toBeVisible();
	sidePanelNotices.markSeen('s5', 'plugin:nb:book');
	await expect.element(row.getByTestId('session-demo-dot')).not.toBeInTheDocument();
});

test('a_lessons_new_demo_dot_never_marks_its_sidebar_row', async () => {
	mockApi.sessions = [makeSession({ id: 's6', title: 'Algebra' })];
	render(SessionList);
	const row = page.getByTestId('sidebar-row-tree:s6');
	await expect.element(row).toBeVisible();
	sidePanelNotices.markUnseen('s6', 'demos', 'New demo', false);
	expect(sidePanelNotices.hasUnseen('s6', 'demos')).toBe(true);
	await expect.element(row.getByTestId('session-demo-dot')).not.toBeInTheDocument();
	sidePanelNotices.markSeen('s6', 'demos');
});

/** Chromium restyles a whole hovered block on every hover change if any `:hover` rule ends at a
 * placeholder, which froze scrolling past messages full of math. */
test('no_hover_rule_reaches_a_placeholder', () => {
	const found: string[] = [];
	const walk = (rules: CSSRuleList, outer: string) => {
		for (const rule of rules) {
			const own = 'selectorText' in rule ? (rule as CSSStyleRule).selectorText : '';
			const selector = `${outer} ${own}`;
			if (own && selector.includes(':hover') && selector.includes('::placeholder'))
				found.push(selector);
			if ('cssRules' in rule) walk((rule as CSSGroupingRule).cssRules, selector);
		}
	};
	for (const sheet of document.styleSheets) walk(sheet.cssRules, '');
	expect(found).toEqual([]);
});

test('hovering_the_search_row_still_brightens_its_placeholder', async () => {
	render(SessionList);
	const search = page.getByTestId('session-search');
	await expect.element(search).toBeVisible();
	const color = () => getComputedStyle(search.element(), '::placeholder').color;
	const resting = color();
	await search.hover();
	await expect.poll(color).not.toBe(resting);
});

test('sidebar_lesson_links_only_preload_on_tap', async () => {
	render(SessionList);
	const link = page.getByRole('link', { name: /Linear Algebra/ });
	await expect.element(link).toHaveAttribute('data-sveltekit-preload-data', 'tap');
});
