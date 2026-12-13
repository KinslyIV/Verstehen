import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import * as api from '#lib/api/client.js';
import { GraphController } from './controller.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSettings: vi.fn(),
	getGraph: vi.fn(),
	getGraphCosts: vi.fn(),
	getGraphRenderSettings: vi.fn(),
	getGraphTitles: vi.fn(),
	getExtractionStatus: vi.fn(),
	putGraphPositions: vi.fn(),
	putGraphRenderSettings: vi.fn()
}));

const snapshot = (
	revision: number,
	overrides: Partial<api.GraphSnapshot> = {}
): api.GraphSnapshot =>
	({
		nodes: [{ id: 'a' }, { id: 'b' }],
		edges: [],
		logical_edges: [],
		imp_links: [],
		propositions: [],
		chains: [],
		sessions: { s1: 'Algebra' },
		file_sources: {},
		node_sessions: {},
		clusters: [{ id: 's1', label: 'Algebra', members: ['a', 'b'] }],
		positions: { a: { x: 1, y: 1 }, b: { x: 2, y: 2 } },
		revision,
		teach_sessions: 1,
		practice_sessions: 0,
		chat_sessions: 0,
		code_sessions: 0,
		...overrides
	}) as unknown as api.GraphSnapshot;

const deferred = <T>() => {
	let resolve!: (value: T) => void;
	let reject!: (reason: unknown) => void;
	const promise = new Promise<T>((done, fail) => {
		resolve = done;
		reject = fail;
	});
	return { promise, resolve, reject };
};
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
const graphChanged = (revision?: number) =>
	window.dispatchEvent(
		revision === undefined
			? new CustomEvent('verstehen:graph-changed')
			: new CustomEvent('verstehen:graph-changed', { detail: revision })
	);

let controller: GraphController;
beforeEach(() => {
	vi.mocked(api.getSettings)
		.mockReset()
		.mockResolvedValue({} as api.SettingsStatus);
	vi.mocked(api.getGraph).mockReset().mockResolvedValue(snapshot(5));
	vi.mocked(api.getGraphCosts)
		.mockReset()
		.mockResolvedValue({} as api.GraphCostSummary);
	vi.mocked(api.getGraphRenderSettings).mockReset().mockResolvedValue(null);
	vi.mocked(api.getGraphTitles)
		.mockReset()
		.mockResolvedValue({ sessions: { s1: 'Algebra' } });
	vi.mocked(api.getExtractionStatus).mockReset().mockResolvedValue([]);
	vi.mocked(api.putGraphPositions).mockReset().mockResolvedValue(6);
	vi.mocked(api.putGraphRenderSettings).mockReset().mockResolvedValue();
});
afterEach(() => controller.dispose());

test('costs_and_status_are_only_requested_after_the_graph_has_arrived', async () => {
	const graph = deferred<api.GraphSnapshot>();
	vi.mocked(api.getGraph).mockReturnValue(graph.promise);
	controller = new GraphController();
	await settle();
	expect(api.getGraph).toHaveBeenCalledOnce();
	expect(api.getGraphRenderSettings).toHaveBeenCalledOnce();
	expect(api.getGraphCosts).not.toHaveBeenCalled();
	expect(api.getExtractionStatus).not.toHaveBeenCalled();
	graph.resolve(snapshot(5));
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	await vi.waitFor(() => expect(api.getGraphCosts).toHaveBeenCalledOnce());
	expect(api.getExtractionStatus).toHaveBeenCalledOnce();
});

test('a_costs_call_that_never_answers_does_not_hold_the_graph_back', async () => {
	vi.mocked(api.getGraphCosts).mockReturnValue(new Promise(() => {}));
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph?.snapshot.revision).toBe(5));
	expect(controller.loadError).toBeUndefined();
});

test('a_graph_with_rendering_off_keeps_unplaced_nodes_unsaved', async () => {
	vi.mocked(api.getSettings).mockResolvedValue({
		graph: { rendering: false }
	} as unknown as api.SettingsStatus);
	vi.mocked(api.getGraph).mockResolvedValue(snapshot(5, { positions: {} }));
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	expect(controller.rendering).toBe(false);
	expect(api.putGraphPositions).not.toHaveBeenCalled();
});

test('a_renamed_session_retitles_its_cluster_without_refetching_the_graph', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	vi.mocked(api.getGraphTitles).mockResolvedValue({
		sessions: { s1: 'Linear algebra', s2: 'Other' }
	});
	window.dispatchEvent(new CustomEvent('verstehen:sessions-changed'));
	await vi.waitFor(() => expect(controller.clusterLabels).toEqual({ s1: 'Linear algebra' }));
	expect(controller.titles).toEqual({ s1: 'Linear algebra' });
	expect(api.getGraph).toHaveBeenCalledOnce();
	expect(controller.graph?.snapshot.revision).toBe(5);
});

test('a_session_change_with_rendering_off_refreshes_the_summary_counts', async () => {
	vi.mocked(api.getSettings).mockResolvedValue({
		graph: { rendering: false }
	} as unknown as api.SettingsStatus);
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph?.snapshot.code_sessions).toBe(0));
	vi.mocked(api.getGraph).mockResolvedValue(snapshot(5, { code_sessions: 1 }));
	window.dispatchEvent(new CustomEvent('verstehen:sessions-changed'));
	await vi.waitFor(() => expect(controller.graph?.snapshot.code_sessions).toBe(1));
	expect(api.getGraphTitles).not.toHaveBeenCalled();
});

test('a_title_response_that_arrives_before_the_first_snapshot_is_applied_to_it', async () => {
	const graph = deferred<api.GraphSnapshot>();
	vi.mocked(api.getGraph).mockReturnValue(graph.promise);
	vi.mocked(api.getGraphTitles).mockResolvedValue({ sessions: { s1: 'Renamed' } });
	controller = new GraphController();
	window.dispatchEvent(new CustomEvent('verstehen:sessions-changed'));
	await vi.waitFor(() => expect(api.getGraphTitles).toHaveBeenCalledOnce());
	await settle();
	graph.resolve(snapshot(5));
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	expect(controller.titles).toEqual({ s1: 'Renamed' });
	expect(controller.clusterLabels).toEqual({ s1: 'Renamed' });
});

test('a_snapshot_fetched_before_a_rename_does_not_undo_the_fresher_title', async () => {
	const stale = deferred<api.GraphSnapshot>();
	vi.mocked(api.getGraph).mockResolvedValueOnce(snapshot(5)).mockReturnValueOnce(stale.promise);
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	graphChanged(6);
	await vi.waitFor(() => expect(api.getGraph).toHaveBeenCalledTimes(2));
	vi.mocked(api.getGraphTitles).mockResolvedValue({ sessions: { s1: 'Renamed' } });
	window.dispatchEvent(new CustomEvent('verstehen:sessions-changed'));
	await vi.waitFor(() => expect(controller.titles).toEqual({ s1: 'Renamed' }));
	stale.resolve(snapshot(6, { sessions: { s1: 'Algebra' } }));
	await vi.waitFor(() => expect(controller.graph?.snapshot.revision).toBe(6));
	expect(controller.titles).toEqual({ s1: 'Renamed' });
	expect(controller.clusterLabels).toEqual({ s1: 'Renamed' });
});

test('a_late_titles_response_does_not_undo_a_snapshot_that_started_after_its_request', async () => {
	const titles = deferred<{ sessions: Record<string, string> }>();
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	vi.mocked(api.getGraphTitles).mockReturnValue(titles.promise);
	window.dispatchEvent(new CustomEvent('verstehen:sessions-changed'));
	await vi.waitFor(() => expect(api.getGraphTitles).toHaveBeenCalledOnce());
	vi.mocked(api.getGraph).mockResolvedValue(
		snapshot(6, {
			sessions: { s1: 'Newest' },
			clusters: [{ id: 's1', label: 'Newest', members: ['a'] }]
		})
	);
	graphChanged(6);
	await vi.waitFor(() => expect(controller.graph?.snapshot.revision).toBe(6));
	titles.resolve({ sessions: { s1: 'Older rename' } });
	await settle();
	expect(controller.titles).toEqual({ s1: 'Newest' });
	expect(controller.clusterLabels).toEqual({});
});

test('a_failed_older_graph_request_does_not_report_an_error_over_a_newer_success', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	const older = deferred<api.GraphSnapshot>();
	vi.mocked(api.getGraph).mockReturnValueOnce(older.promise).mockResolvedValueOnce(snapshot(7));
	graphChanged(6);
	graphChanged(7);
	await vi.waitFor(() => expect(controller.graph?.snapshot.revision).toBe(7));
	older.reject(new Error('older failed'));
	await settle();
	expect(controller.loadError).toBeUndefined();
});

test('a_successful_refresh_clears_an_earlier_load_error_and_keeps_the_loaded_graph_through_a_failure', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	vi.mocked(api.getGraph).mockRejectedValueOnce(new Error('offline'));
	graphChanged(6);
	await vi.waitFor(() => expect(controller.loadError).toBe('offline'));
	expect(controller.graph?.snapshot.revision).toBe(5);
	vi.mocked(api.getGraph).mockResolvedValueOnce(snapshot(6));
	graphChanged(6);
	await vi.waitFor(() => expect(controller.graph?.snapshot.revision).toBe(6));
	expect(controller.loadError).toBeUndefined();
});

test('unchanged_titles_leave_the_drawn_labels_untouched', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	const titles = controller.titles;
	window.dispatchEvent(new CustomEvent('verstehen:sessions-changed'));
	await vi.waitFor(() => expect(api.getGraphTitles).toHaveBeenCalledOnce());
	await settle();
	expect(controller.titles).toBe(titles);
	expect(controller.clusterLabels).toEqual({});
});

test('a_change_the_page_already_shows_is_not_refetched_but_a_newer_one_is', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	graphChanged(5);
	graphChanged(4);
	await settle();
	expect(api.getGraph).toHaveBeenCalledOnce();
	graphChanged(6);
	await vi.waitFor(() => expect(api.getGraph).toHaveBeenCalledTimes(2));
	graphChanged();
	await vi.waitFor(() => expect(api.getGraph).toHaveBeenCalledTimes(3));
});

test('the_change_made_by_the_pages_own_position_save_is_not_refetched', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	const saved = deferred<number>();
	vi.mocked(api.putGraphPositions).mockReturnValue(saved.promise);
	const saving = controller.savePositions({ a: { x: 9, y: 9 } });
	graphChanged(6);
	saved.resolve(6);
	await saving;
	expect(controller.graph?.positions.a).toEqual({ x: 9, y: 9 });
	graphChanged(6);
	await settle();
	expect(api.getGraph).toHaveBeenCalledOnce();
});

test('a_change_beyond_the_pages_own_save_is_refetched_once_the_save_finishes', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	const saved = deferred<number>();
	vi.mocked(api.putGraphPositions).mockReturnValue(saved.promise);
	const saving = controller.savePositions({ a: { x: 9, y: 9 } });
	graphChanged(7);
	await settle();
	expect(api.getGraph).toHaveBeenCalledOnce();
	saved.resolve(6);
	await saving;
	await vi.waitFor(() => expect(api.getGraph).toHaveBeenCalledTimes(2));
});

test('a_failed_position_save_refetches_the_change_it_may_have_made', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	const saved = deferred<number>();
	vi.mocked(api.putGraphPositions).mockReturnValue(saved.promise);
	const saving = controller.savePositions({ a: { x: 9, y: 9 } });
	graphChanged(6);
	saved.reject(new Error('lost'));
	await saving;
	await vi.waitFor(() => expect(api.getGraph).toHaveBeenCalledTimes(2));
});

test('a_local_save_does_not_hide_an_earlier_graph_change', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	const saved = deferred<number>();
	vi.mocked(api.putGraphPositions).mockReturnValue(saved.promise);
	const saving = controller.savePositions({ a: { x: 9, y: 9 } });
	graphChanged(6);
	graphChanged(7);
	saved.resolve(7);
	await saving;
	await vi.waitFor(() => expect(api.getGraph).toHaveBeenCalledTimes(2));
});

test('a_snapshot_older_than_the_pages_own_save_keeps_the_saved_positions', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	await controller.savePositions({ a: { x: 9, y: 9 }, b: { x: 8, y: 8 } });
	vi.mocked(api.getGraph).mockResolvedValue(snapshot(5));
	graphChanged();
	await vi.waitFor(() => expect(api.getGraph).toHaveBeenCalledTimes(2));
	await vi.waitFor(() => expect(controller.graph?.positions.a).toEqual({ x: 9, y: 9 }));
	expect(controller.graph?.positions.b).toEqual({ x: 8, y: 8 });
});

test('a_newer_snapshot_replaces_the_pages_own_saved_positions', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	await controller.savePositions({ a: { x: 9, y: 9 } });
	vi.mocked(api.getGraph).mockResolvedValue(
		snapshot(8, { positions: { a: { x: 3, y: 3 }, b: { x: 4, y: 4 } } })
	);
	graphChanged(8);
	await vi.waitFor(() => expect(controller.graph?.snapshot.revision).toBe(8));
	expect(controller.graph?.positions.a).toEqual({ x: 3, y: 3 });
});

test('a_snapshot_that_arrives_while_a_position_save_is_in_flight_waits_for_it', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	const saved = deferred<number>();
	vi.mocked(api.putGraphPositions).mockReturnValue(saved.promise);
	const saving = controller.savePositions({ a: { x: 9, y: 9 } });
	vi.mocked(api.getGraph).mockResolvedValue(snapshot(5));
	graphChanged();
	await vi.waitFor(() => expect(api.getGraph).toHaveBeenCalledTimes(2));
	await settle();
	expect(controller.graph?.positions.a).toEqual({ x: 1, y: 1 });
	saved.resolve(6);
	await saving;
	await vi.waitFor(() => expect(controller.graph?.positions.a).toEqual({ x: 9, y: 9 }));
});

test('a_failed_first_load_recovers_when_the_connection_returns', async () => {
	vi.mocked(api.getSettings).mockRejectedValueOnce(new TypeError('Failed to fetch'));
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.loadError).toBe('Failed to fetch'));
	expect(controller.graph).toBeUndefined();
	graphChanged();
	await vi.waitFor(() => expect(controller.graph?.snapshot.revision).toBe(5));
	expect(controller.loadError).toBeUndefined();
	expect(controller.rendering).toBe(true);
});

test('a_disposed_controller_ignores_graph_events_and_late_failures', async () => {
	vi.mocked(api.getSettings).mockRejectedValueOnce(new TypeError('Failed to fetch'));
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.loadError).toBe('Failed to fetch'));
	const slow = deferred<api.GraphSnapshot>();
	vi.mocked(api.getGraph).mockReturnValueOnce(slow.promise);
	graphChanged();
	controller.dispose();
	slow.reject(new TypeError('Failed to fetch'));
	await vi.waitFor(() => expect(api.getGraph).toHaveBeenCalledTimes(2));
	graphChanged();
	await new Promise((done) => setTimeout(done, 20));
	expect(api.getGraph).toHaveBeenCalledTimes(2);
	expect(controller.loadError).toBe('Failed to fetch');
});

test('settings_changed_updates_rendering_and_dispose_unsubscribes', async () => {
	controller = new GraphController();
	await vi.waitFor(() => expect(controller.rendering).toBe(true));

	window.dispatchEvent(
		new CustomEvent('verstehen:settings-changed', {
			detail: { graph: { rendering: false } }
		})
	);
	expect(controller.rendering).toBe(false);

	controller.dispose();
	window.dispatchEvent(
		new CustomEvent('verstehen:settings-changed', {
			detail: { graph: { rendering: true } }
		})
	);
	expect(controller.rendering).toBe(false);
});

test('enabling_rendering_live_settles_unplaced_node_positions', async () => {
	vi.mocked(api.getSettings).mockResolvedValueOnce({
		graph: { rendering: false }
	} as api.SettingsStatus);
	vi.mocked(api.getGraph).mockResolvedValueOnce(snapshot(5, { positions: {} }));
	vi.mocked(api.putGraphPositions).mockReset().mockResolvedValue(6);

	controller = new GraphController();
	await vi.waitFor(() => expect(controller.graph).toBeDefined());
	expect(controller.rendering).toBe(false);
	expect(controller.graph?.positions).toEqual({});
	expect(api.putGraphPositions).not.toHaveBeenCalled();

	window.dispatchEvent(
		new CustomEvent('verstehen:settings-changed', {
			detail: { graph: { rendering: true } }
		})
	);
	expect(controller.rendering).toBe(true);
	expect(controller.graph?.positions.a).toBeDefined();
	expect(controller.graph?.positions.b).toBeDefined();
	expect(api.putGraphPositions).toHaveBeenCalledOnce();
});
