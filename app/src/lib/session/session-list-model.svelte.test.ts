import { beforeEach, expect, test } from 'vitest';
import type { SessionItem } from '#lib/api/client.js';
import {
	filterAfterCreating,
	isSearchFolded,
	isWaitingForInput,
	kindIncludes,
	noSearchFolds,
	pinnedSessions,
	readKindFilter,
	readWaitingFilter,
	saveKindFilter,
	saveWaitingFilter,
	readOpenFolders,
	saveOpenFolders,
	readSidebarIds,
	saveSidebarIds,
	sessionMeta,
	shortTime,
	toggleSidebarId,
	toggleSearchFold,
	unfoldSearchFold,
	walkIndex,
	type KindFilter
} from './session-list-model.js';

const now = new Date('2026-01-01T01:00:00Z');
const session = (patch: Partial<SessionItem> = {}): SessionItem => ({
	id: 's',
	title: 'T',
	kind: 'teach',
	updated_at: '2026-01-01T00:00:00Z',
	busy: false,
	...patch
});

beforeEach(() => localStorage.clear());

test('the_kind_filter_keeps_all_sessions_or_any_selected_kind', () => {
	const sessions = [
		session({ id: 'a' }),
		session({ id: 'b', kind: 'practice' }),
		session({ id: 'c', kind: 'chat' })
	];
	expect(sessions.filter(kindIncludes([]))).toHaveLength(3);
	expect(sessions.filter(kindIncludes(['teach'])).map(({ id }) => id)).toEqual(['a']);
	expect(sessions.filter(kindIncludes(['practice', 'chat'])).map(({ id }) => id)).toEqual([
		'b',
		'c'
	]);
});

test('a_remote_client_never_lists_code_sessions_but_the_laptop_does', () => {
	const sessions = [session({ id: 'a' }), session({ id: 'k', kind: 'code' })];
	expect(sessions.filter(kindIncludes([], true)).map(({ id }) => id)).toEqual(['a']);
	expect(sessions.filter(kindIncludes([], false)).map(({ id }) => id)).toEqual(['a', 'k']);
	expect(sessions.filter(kindIncludes(['code'], true))).toEqual([]);
});

test('the_kind_filter_defaults_to_all_and_survives_reloads', () => {
	expect(readKindFilter(false)).toEqual([]);
	saveKindFilter(['practice', 'chat']);
	expect(readKindFilter(false)).toEqual(['practice', 'chat']);
	localStorage.setItem('verstehen-session-kind-filter', 'nonsense');
	expect(readKindFilter(false)).toEqual([]);
	localStorage.setItem('verstehen-session-kind-filter', '{"broken"');
	expect(readKindFilter(false)).toEqual([]);
});

test('a_saved_single_kind_filter_still_applies', () => {
	localStorage.setItem('verstehen-session-kind-filter', 'chat');
	expect(readKindFilter(false)).toEqual(['chat']);
	localStorage.setItem('verstehen-session-kind-filter', 'all');
	expect(readKindFilter(false)).toEqual([]);
});

test('a_remote_client_drops_a_saved_code_filter', () => {
	saveKindFilter(['code', 'chat']);
	expect(readKindFilter(true)).toEqual(['chat']);
	expect(readKindFilter(false)).toEqual(['chat', 'code']);
});

test('creating_a_session_outside_the_selected_types_clears_the_filter', () => {
	expect(filterAfterCreating(['practice', 'chat'], 'teach')).toEqual([]);
	const kept: KindFilter = ['practice', 'chat'];
	expect(filterAfterCreating(kept, 'chat')).toBe(kept);
	expect(filterAfterCreating([], 'code')).toEqual([]);
});

test('the_row_time_is_compact', () => {
	expect(shortTime('2026-01-01T00:59:40Z', now)).toBe('now');
	expect(shortTime('2026-01-01T00:55:00Z', now)).toBe('5m');
	expect(shortTime('2025-12-31T22:00:00Z', now)).toBe('3h');
	expect(shortTime('2025-12-29T01:00:00Z', now)).toBe('3d');
	expect(shortTime('2025-12-01T12:00:00Z', now)).toBe('Dec 1');
});

test('the_open_folders_are_remembered_and_a_corrupt_value_means_none', () => {
	expect(readOpenFolders().size).toBe(0);
	saveOpenFolders(new Set(['f1', 'f2']));
	expect([...readOpenFolders()]).toEqual(['f1', 'f2']);
	localStorage.setItem('verstehen-sidebar-open-folders', '{nonsense');
	expect(readOpenFolders().size).toBe(0);
	localStorage.setItem('verstehen-sidebar-open-folders', '[1,"f3"]');
	expect([...readOpenFolders()]).toEqual(['f3']);
});

test('the_row_meta_names_what_the_session_waits_on', () => {
	expect(sessionMeta(session(), now)).toBe('1h ago');
	expect(sessionMeta(session({ busy: true }), now)).toBe('Working…');
	expect(sessionMeta(session({ pending_question: true }), now)).toBe('Waiting for input · 1h ago');
	const practice = session({ kind: 'practice', pending_problem: true });
	expect(sessionMeta(practice, now)).toBe('Problem waiting · 1h ago');
	expect(sessionMeta(session({ pending_problem: true }), now)).toBe('1h ago');
	expect(sessionMeta({ ...practice, pending_question: true }, now)).toBe(
		'Waiting for input · 1h ago'
	);
	expect(sessionMeta({ ...practice, compacting: true }, now)).toBe('Compacting context');
});

test('a_folder_closed_during_a_search_is_forgotten_when_the_query_changes', () => {
	const folds = toggleSearchFold(noSearchFolds, 'calc', 'f1');
	expect(isSearchFolded(folds, 'calc', 'f1')).toBe(true);
	expect(isSearchFolded(folds, 'calc', 'f2')).toBe(false);
	expect(isSearchFolded(folds, 'calcu', 'f1')).toBe(false);
	expect(isSearchFolded(toggleSearchFold(folds, 'calc', 'f1'), 'calc', 'f1')).toBe(false);
});

test('arrow_keys_start_at_the_first_or_last_row_and_wrap_around', () => {
	expect(walkIndex(null, 1, 3)).toBe(0);
	expect(walkIndex(null, -1, 3)).toBe(2);
	expect(walkIndex(2, 1, 3)).toBe(0);
	expect(walkIndex(0, -1, 3)).toBe(2);
	expect(walkIndex(1, 1, 3)).toBe(2);
	expect(walkIndex(5, 1, 3)).toBe(0);
});

test('a_new_subfolder_unfolds_its_parent_in_the_search_state_and_leaves_open_parents_alone', () => {
	const folded = toggleSearchFold(noSearchFolds, 'calc', 'f1');
	expect(isSearchFolded(unfoldSearchFold(folded, 'calc', 'f1'), 'calc', 'f1')).toBe(false);
	const open = noSearchFolds;
	expect(unfoldSearchFold(open, 'calc', 'f1')).toBe(open);
	expect(readOpenFolders().size).toBe(0);
});

test('pinned_sessions_survive_reloads_deduplicate_and_ignore_corrupt_storage', () => {
	expect(readSidebarIds('pinned')).toEqual([]);
	saveSidebarIds('pinned', ['s2', 's1']);
	expect(readSidebarIds('pinned')).toEqual(['s2', 's1']);
	localStorage.setItem('verstehen-sidebar-pinned-sessions', '["s1", 42, "s1", "s2"]');
	expect(readSidebarIds('pinned')).toEqual(['s1', 's2']);
	localStorage.setItem('verstehen-sidebar-pinned-sessions', '{broken');
	expect(readSidebarIds('pinned')).toEqual([]);
});

test('toggling_and_unpinning_sessions_keeps_pin_order', () => {
	const first = toggleSidebarId([], 's1');
	expect(first).toEqual(['s1']);
	const second = toggleSidebarId(first, 's2');
	expect(second).toEqual(['s2', 's1']);
	expect(toggleSidebarId(second, 's1')).toEqual(['s2']);
	saveSidebarIds('pinned', second);
	saveSidebarIds('archived', ['s2']);
	expect(readSidebarIds('archived')).toEqual(['s2']);
	expect(readSidebarIds('pinned')).toEqual(['s2', 's1']);
});

test('pinned_shortcuts_honor_the_kind_filter_and_skip_missing_sessions', () => {
	const sessions = [
		session({ id: 'a', kind: 'teach' }),
		session({ id: 'b', kind: 'practice' }),
		session({ id: 'c', kind: 'code' })
	];
	expect(
		pinnedSessions(sessions, ['b', 'missing', 'a'], kindIncludes([], false)).map((s) => s.id)
	).toEqual(['b', 'a']);
	expect(
		pinnedSessions(sessions, ['b', 'a'], kindIncludes(['teach'], false)).map((s) => s.id)
	).toEqual(['a']);
	expect(pinnedSessions(sessions, ['c', 'a'], kindIncludes([], true)).map((s) => s.id)).toEqual([
		'a'
	]);
});

test('waiting_for_input_matches_idle_pending_questions_and_practice_problems_and_persists', () => {
	expect(isWaitingForInput(session())).toBe(false);
	expect(isWaitingForInput(session({ pending_question: true }))).toBe(true);
	expect(isWaitingForInput(session({ pending_question: true, busy: true }))).toBe(false);
	expect(isWaitingForInput(session({ pending_question: true, compacting: true }))).toBe(false);
	expect(isWaitingForInput(session({ kind: 'practice', pending_problem: true }))).toBe(true);
	expect(isWaitingForInput(session({ kind: 'teach', pending_problem: true }))).toBe(false);
	expect(readWaitingFilter()).toBe(false);
	saveWaitingFilter(true);
	expect(readWaitingFilter()).toBe(true);
	saveWaitingFilter(false);
	expect(readWaitingFilter()).toBe(false);
});
