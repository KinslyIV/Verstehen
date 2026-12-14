import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import * as api from '#lib/api/client.js';
import { planFixture } from './station-fixtures.js';
import { StationsState } from './stations.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	listStationLessons: vi.fn(),
	getStationPlan: vi.fn()
}));

const plan = (title: string) => planFixture({ session_id: 'one', title });
const deferred = <T>() => {
	let resolve!: (value: T) => void;
	const promise = new Promise<T>((done) => (resolve = done));
	return { promise, resolve };
};
let state: StationsState;

beforeEach(() => {
	vi.clearAllMocks();
	vi.mocked(api.listStationLessons).mockResolvedValue([]);
	state = new StationsState();
});
afterEach(() => state.dispose());

test('a_slower_older_plan_response_never_replaces_a_newer_one', async () => {
	const slow = deferred<api.StationPlan>();
	vi.mocked(api.getStationPlan).mockReturnValueOnce(slow.promise);
	state.select('one');
	vi.mocked(api.getStationPlan).mockResolvedValueOnce(plan('Newer'));
	window.dispatchEvent(new Event('verstehen:graph-changed'));
	await vi.waitFor(() => expect(state.plan?.title).toBe('Newer'));
	slow.resolve(plan('Older'));
	await Promise.resolve();
	expect(state.plan?.title).toBe('Newer');
});

test('a_response_for_a_lesson_no_longer_selected_is_dropped', async () => {
	const slow = deferred<api.StationPlan>();
	vi.mocked(api.getStationPlan).mockReturnValueOnce(slow.promise);
	state.select('one');
	state.select(undefined);
	slow.resolve(plan('Old lesson'));
	await Promise.resolve();
	expect(state.plan).toBeUndefined();
});

test('both_reads_run_again_on_graph_and_session_changes', async () => {
	vi.mocked(api.getStationPlan).mockResolvedValue(plan('Calculus'));
	state.select('one');
	await vi.waitFor(() => expect(state.plan?.title).toBe('Calculus'));
	vi.mocked(api.listStationLessons).mockClear();
	vi.mocked(api.getStationPlan).mockClear();
	window.dispatchEvent(new CustomEvent('verstehen:sessions-changed', { detail: 'one' }));
	expect(api.listStationLessons).toHaveBeenCalledOnce();
	expect(api.getStationPlan).toHaveBeenCalledOnce();
	state.dispose();
	window.dispatchEvent(new Event('verstehen:graph-changed'));
	expect(api.listStationLessons).toHaveBeenCalledOnce();
});

test('a_missing_plan_is_told_apart_from_a_failed_read_and_a_retry_recovers', async () => {
	vi.mocked(api.getStationPlan).mockRejectedValueOnce(
		new api.ApiError(404, undefined, 'Not found')
	);
	state.select('gone');
	await vi.waitFor(() => expect(state.planMissing).toBe(true));
	vi.mocked(api.getStationPlan).mockRejectedValueOnce(new Error('Server down'));
	state.select('one');
	await vi.waitFor(() => expect(state.planFailure).toBe('Server down'));
	expect(state.planMissing).toBe(false);
	vi.mocked(api.getStationPlan).mockResolvedValueOnce(plan('Back'));
	state.retry();
	await vi.waitFor(() => expect(state.plan?.title).toBe('Back'));
	expect(state.planFailure).toBe('');
});

test('a_failed_reread_keeps_the_last_good_plan', async () => {
	vi.mocked(api.getStationPlan).mockResolvedValueOnce(plan('Calculus'));
	state.select('one');
	await vi.waitFor(() => expect(state.plan?.title).toBe('Calculus'));
	vi.mocked(api.getStationPlan).mockRejectedValueOnce(new Error('Server down'));
	window.dispatchEvent(new Event('verstehen:graph-changed'));
	await vi.waitFor(() => expect(state.planFailure).toBe('Server down'));
	expect(state.plan?.title).toBe('Calculus');
});

test('a_failed_lesson_list_is_reported_until_a_retry_succeeds', async () => {
	state.dispose();
	vi.mocked(api.listStationLessons).mockRejectedValueOnce(new Error('No list'));
	state = new StationsState();
	await vi.waitFor(() => expect(state.lessonsFailure).toBe('No list'));
	expect(state.lessons).toBeUndefined();
	state.retry();
	await vi.waitFor(() => expect(state.lessons).toEqual([]));
	expect(state.lessonsFailure).toBe('');
});

test('a_burst_of_changes_makes_one_running_read_and_one_follow_up', async () => {
	const slow = deferred<api.StationPlan>();
	vi.mocked(api.getStationPlan).mockReturnValue(slow.promise);
	state.select('one');
	vi.mocked(api.getStationPlan).mockClear();
	for (let n = 0; n < 5; n++) window.dispatchEvent(new Event('verstehen:graph-changed'));
	expect(api.getStationPlan).toHaveBeenCalledTimes(1);
	slow.resolve(plan('Done'));
	await vi.waitFor(() => expect(api.getStationPlan).toHaveBeenCalledTimes(2));
});

test('selecting_another_plan_does_not_wait_for_the_previous_read', async () => {
	vi.mocked(api.getStationPlan).mockReturnValueOnce(new Promise(() => {}));
	state.select('one');
	vi.mocked(api.getStationPlan).mockResolvedValueOnce(plan('Two'));
	state.select('two');
	await vi.waitFor(() => expect(state.plan?.title).toBe('Two'));
});

test('a_lesson_deleted_after_a_failed_refresh_shows_only_that_it_is_gone', async () => {
	vi.mocked(api.getStationPlan).mockRejectedValueOnce(new Error('Offline'));
	state.select('one');
	await vi.waitFor(() => expect(state.planFailure).toBe('Offline'));
	vi.mocked(api.getStationPlan).mockRejectedValueOnce(
		new api.ApiError(404, undefined, 'Not found')
	);
	state.retry();
	await vi.waitFor(() => expect(state.planMissing).toBe(true));
	expect(state.planFailure).toBe('');
});
