import { beforeEach, expect, test, vi } from 'vitest';
import * as api from '#lib/api/client.js';
import { models } from '#lib/models/catalog.svelte.js';
import { testCatalog } from '#lib/models/test-fixtures.js';
import { PracticeLaunch } from './practice-launch.svelte.js';
import { ideaFixture, planFixture, stationFixture } from './station-fixtures.js';

const { gotoCalls } = vi.hoisted(() => ({ gotoCalls: vi.fn() }));
vi.mock('$app/navigation', () => ({
	goto: async (...args: unknown[]) => {
		gotoCalls(...args);
	}
}));
vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getModels: vi.fn(),
	refreshModels: vi.fn(),
	createSession: vi.fn()
}));

const station = stationFixture('limits', 'ready', [ideaFixture('n1')]);
const planOf = (session_id: string, folder_id: string | null = null) =>
	planFixture({ session_id, title: session_id, folder_id, stations: [station] });

beforeEach(() => {
	vi.clearAllMocks();
	sessionStorage.clear();
	models.reset();
	vi.mocked(api.refreshModels).mockResolvedValue(undefined);
	vi.mocked(api.getModels).mockResolvedValue(structuredClone(testCatalog));
	vi.mocked(api.createSession).mockResolvedValue({ id: 'practice-new' });
});

test('a_station_slug_shared_by_two_plans_never_reuses_the_other_plans_request_id', async () => {
	vi.mocked(api.createSession).mockRejectedValueOnce(new Error('lost reply'));
	const launch = new PracticeLaunch();
	await launch.start(planOf('A'), station, () => true);
	expect(launch.failureOf(planOf('A'), station)).toBeDefined();
	expect(launch.failureOf(planOf('B'), station)).toBeUndefined();
	await launch.start(planOf('B'), station, () => true);
	const [first, second] = vi.mocked(api.createSession).mock.calls;
	expect(second[5]).not.toBe(first[5]);
	await launch.start(planOf('A'), station, () => true);
	expect(vi.mocked(api.createSession).mock.calls[2][5]).toBe(first[5]);
});

test('a_launch_finishing_after_the_learner_moved_on_stashes_the_opening_without_navigating', async () => {
	const launch = new PracticeLaunch();
	await launch.start(planOf('A'), station, () => false);
	expect(gotoCalls).not.toHaveBeenCalled();
	expect(sessionStorage.getItem('verstehen.opening.practice-new')).not.toBeNull();
});

test('a_station_launch_places_the_practice_session_in_the_lesson_folder', async () => {
	const launch = new PracticeLaunch();
	await launch.start(planOf('A', 'folder-1'), station, () => true);
	expect(vi.mocked(api.createSession).mock.calls[0][4]).toBe('folder-1');
	await launch.start(planOf('B'), station, () => true);
	expect(vi.mocked(api.createSession).mock.calls[1][4]).toBeUndefined();
});
