import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page, type Locator } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import { models } from '#lib/models/catalog.svelte.js';
import { testCatalog } from '#lib/models/test-fixtures.js';
import StationsPage from './stations-page.svelte';
import { attemptFixture, ideaFixture, planFixture, stationFixture } from './station-fixtures.js';

const { location, gotoCalls } = vi.hoisted(() => ({
	location: { url: new URL('http://localhost/stations') },
	gotoCalls: vi.fn()
}));
const navigation = vi.hoisted(() => ({ listeners: [] as (() => void)[] }));
vi.mock('$app/state', () => ({ page: location }));
vi.mock('$app/navigation', () => ({
	beforeNavigate: (callback: () => void) => navigation.listeners.push(callback),
	goto: async (...args: unknown[]) => {
		gotoCalls(...args);
	}
}));
vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	listStationLessons: vi.fn(),
	getStationPlan: vi.fn(),
	getModels: vi.fn(),
	refreshModels: vi.fn(),
	getSettings: vi.fn(),
	createSession: vi.fn()
}));

const idea = ideaFixture;
const station = (
	id: string,
	status: api.Station['status'],
	ideas: api.StationIdea[],
	resume: string | null = null
) => stationFixture(id, status, ideas, { resume_session_id: resume });
const plan = planFixture({
	stations: [
		station('a', 'completed', [idea('n1', 2), idea('n2', 3)]),
		station('b', 'in_progress', [idea('n3', 1), idea('n4')], 'practice-b'),
		station('c', 'ready', [idea('n5')]),
		station('d', 'upcoming', [])
	],
	not_placed: [idea('n6')]
});

function open(search = '?session=lesson') {
	location.url = new URL(`http://localhost/stations${search}`);
}

beforeEach(() => {
	vi.clearAllMocks();
	sessionStorage.clear();
	models.reset();
	open();
	vi.mocked(api.refreshModels).mockResolvedValue(undefined);
	vi.mocked(api.getModels).mockResolvedValue(structuredClone(testCatalog));
	vi.mocked(api.listStationLessons).mockResolvedValue([
		{ session_id: 'lesson', title: 'Calculus' },
		{ session_id: 'other', title: 'Algebra' }
	]);
	vi.mocked(api.getStationPlan).mockResolvedValue(structuredClone(plan));
	vi.mocked(api.createSession).mockResolvedValue({ id: 'practice-new' });
});

const card = (title: string) => page.getByTestId('station-card').filter({ hasText: title });
const status = (title: string) => card(title).getByTestId('station-status');

test('the_page_lists_lessons_and_shows_each_station_with_its_status_and_buttons', async () => {
	await render(StationsPage);
	await expect.element(page.getByTestId('station-plan-title')).toHaveTextContent('Calculus');
	await expect
		.element(page.getByTestId('stations-progress'))
		.toHaveTextContent('1 of 4 stations practiced');
	await expect
		.element(page.getByTestId('station-lesson').filter({ hasText: 'Algebra' }))
		.toHaveAttribute('href', '/stations?session=other');
	await expect.element(status('Station a')).toHaveTextContent('Completed · 2×');
	await expect
		.element(card('Station a').getByRole('button', { name: 'Practice again' }))
		.toBeVisible();
	await expect.element(status('Station b')).toHaveTextContent('In progress · 1/2');
	await expect
		.element(card('Station b').getByTestId('station-resume'))
		.toHaveAttribute('href', '/session/practice-b');
	await expect.element(status('Station c')).toHaveTextContent('Ready');
	await expect.element(card('Station c').getByRole('button', { name: 'Practice' })).toBeVisible();
	await expect.element(status('Station d')).toHaveTextContent('Upcoming');
	await expect.element(card('Station d').getByTestId('station-practice')).not.toBeInTheDocument();
	await expect.element(card('Not placed').getByTestId('station-practice')).not.toBeInTheDocument();
});

test('a_card_expands_to_its_summary_and_ideas_with_their_solved_counts', async () => {
	await render(StationsPage);
	await card('Station a')
		.getByRole('button', { name: /Station a/ })
		.click();
	await expect.element(card('Station a').getByText('About a')).toBeVisible();
	await expect.element(card('Station a').getByText('Idea n1')).toBeVisible();
	await expect.element(card('Station a').getByText('n2 holds')).toBeVisible();
	await expect
		.element(card('Station a').getByTestId('idea-solved').first())
		.toHaveTextContent('2×');
	await expect.element(card('Station c').getByTestId('station-details')).not.toBeInTheDocument();
});

test('practice_creates_one_linked_session_with_the_opening_message_and_opens_it', async () => {
	await render(StationsPage);
	await card('Station c').getByRole('button', { name: 'Practice' }).click();
	await vi.waitFor(() => expect(gotoCalls).toHaveBeenCalledWith('/session/practice-new'));
	expect(api.createSession).toHaveBeenCalledWith(
		'Practice: Station c',
		null,
		{
			propositions: [{ id: 'n5', name: 'Idea n5', statement: 'n5 holds' }],
			station: { session_id: 'lesson', station_id: 'c' }
		},
		'practice',
		undefined,
		expect.any(String)
	);
	expect(JSON.parse(sessionStorage.getItem('verstehen.opening.practice-new') ?? 'null')).toEqual({
		text: 'Let\'s practice the concepts from "Station c". Start with a targeted problem.',
		attempted: false
	});
});

test('a_failed_launch_shows_the_error_and_the_retry_reuses_the_request_id', async () => {
	vi.mocked(api.createSession).mockRejectedValueOnce(new api.ApiError(500, undefined, 'Boom'));
	await render(StationsPage);
	await card('Station c').getByRole('button', { name: 'Practice' }).click();
	await expect.element(card('Station c').getByRole('alert')).toHaveTextContent('Boom');
	expect(gotoCalls).not.toHaveBeenCalled();
	await card('Station c').getByRole('button', { name: 'Practice' }).click();
	await vi.waitFor(() => expect(gotoCalls).toHaveBeenCalledOnce());
	const [first, second] = vi.mocked(api.createSession).mock.calls;
	expect(second[5]).toBe(first[5]);
});

test('an_incomplete_model_setup_opens_the_setup_dialog_instead_of_creating_a_session', async () => {
	vi.mocked(api.getModels).mockResolvedValue({ ...structuredClone(testCatalog), slots: {} });
	vi.mocked(api.getSettings).mockResolvedValue({ models: {}, background: {} } as api.Settings);
	await render(StationsPage);
	await card('Station c').getByRole('button', { name: 'Practice' }).click();
	await expect
		.element(page.getByRole('button', { name: 'Save models', exact: true }))
		.toBeVisible();
	expect(api.createSession).not.toHaveBeenCalled();
});

test('no_lessons_no_selection_and_a_vanished_lesson_each_say_so', async () => {
	vi.mocked(api.listStationLessons).mockResolvedValue([]);
	open('');
	const empty = await render(StationsPage);
	await expect.element(empty.getByText('No lesson plans yet.')).toBeVisible();
	await expect.element(empty.getByText('Choose a lesson plan.')).toBeVisible();
	await empty.unmount();
	vi.mocked(api.getStationPlan).mockRejectedValue(new api.ApiError(404, undefined, 'Not found'));
	open('?session=gone');
	const gone = await render(StationsPage);
	await expect.element(gone.getByText('This lesson plan no longer exists.')).toBeVisible();
});

test('failed_reads_offer_retry', async () => {
	vi.mocked(api.listStationLessons).mockRejectedValueOnce(new Error('No list'));
	vi.mocked(api.getStationPlan).mockRejectedValueOnce(new Error('No plan'));
	await render(StationsPage);
	await expect.element(page.getByText('No list')).toBeVisible();
	await expect.element(page.getByText('No plan')).toBeVisible();
	await page.getByRole('button', { name: 'Retry' }).first().click();
	await expect.element(page.getByTestId('station-plan-title')).toHaveTextContent('Calculus');
	await expect.element(page.getByText('No list')).not.toBeInTheDocument();
});

test('a_failed_refresh_keeps_the_plan_and_the_lessons_and_shows_the_error_with_retry', async () => {
	await render(StationsPage);
	await expect.element(page.getByTestId('station-plan-title')).toHaveTextContent('Calculus');
	vi.mocked(api.listStationLessons).mockRejectedValueOnce(new Error('List down'));
	vi.mocked(api.getStationPlan).mockRejectedValueOnce(new Error('Plan down'));
	window.dispatchEvent(new Event('verstehen:graph-changed'));
	await expect.element(page.getByText('List down')).toBeVisible();
	await expect.element(page.getByText('Plan down')).toBeVisible();
	await expect.element(page.getByTestId('station-plan-title')).toBeVisible();
	await expect.element(page.getByTestId('station-lesson').first()).toBeVisible();
	await page.getByRole('button', { name: 'Retry' }).first().click();
	await expect.element(page.getByText('Plan down')).not.toBeInTheDocument();
});

test('an_unsolved_idea_shows_zero_times', async () => {
	await render(StationsPage);
	await card('Station b')
		.getByRole('button', { name: /Station b/ })
		.click();
	await expect.element(card('Station b').getByTestId('idea-solved').last()).toHaveTextContent('0×');
});

test('a_launch_never_overrides_a_navigation_the_learner_has_started', async () => {
	let created!: (value: { id: string }) => void;
	vi.mocked(api.createSession).mockReturnValueOnce(new Promise((done) => (created = done)));
	await render(StationsPage);
	await card('Station c').getByRole('button', { name: 'Practice' }).click();
	await vi.waitFor(() => expect(api.createSession).toHaveBeenCalledOnce());
	for (const listener of navigation.listeners) listener();
	created({ id: 'practice-new' });
	await vi.waitFor(() =>
		expect(sessionStorage.getItem('verstehen.opening.practice-new')).not.toBeNull()
	);
	expect(gotoCalls).not.toHaveBeenCalled();
	await card('Station c').getByRole('button', { name: 'Practice' }).click();
	await vi.waitFor(() => expect(gotoCalls).toHaveBeenCalledOnce());
});

/** Whitespace-collapsed text, since a card's text spans template line breaks. */
const expectText = (locator: Locator, text: string) =>
	vi.waitFor(() =>
		expect(locator.element().textContent?.replace(/\s+/g, ' ').trim()).toContain(text)
	);

test('an_idea_shows_its_practice_counts_and_its_history_links_each_problem', async () => {
	const practised = idea('n7', 1, {
		modes: { recall: 1, discrimination: 0, composition: 1 },
		independent: 0,
		with_hints: 1,
		last_practiced: '2026-12-03T10:00:00Z'
	});
	vi.mocked(api.getStationPlan).mockResolvedValue(
		planFixture({
			stations: [
				stationFixture('e', 'completed', [practised], {
					problems: 2,
					last_practiced: '2026-12-03T10:00:00Z'
				})
			],
			attempts: [
				attemptFixture('problem-2', ['n7'], {
					mode: 'composition',
					outcome: 'solvedWithHints',
					rung: 'R2',
					miss_class: 'cue'
				}),
				attemptFixture('problem-1', ['n7'], { outcome: 'movedOn', session_id: 'practice-0' })
			]
		})
	);
	await render(StationsPage);
	await expectText(card('Station e').getByTestId('station-overview'), '1 idea · 2 problems · last');
	await card('Station e')
		.getByRole('button', { name: /Station e/ })
		.click();
	await expectText(
		card('Station e').getByTestId('idea-practice'),
		'Recall 1Discrimination 0Composition 1 · Independent 0 With hints 1 · Last'
	);
	await expect.element(card('Station e').getByTestId('idea-history')).not.toBeInTheDocument();
	await card('Station e').getByTestId('idea-history-toggle').click();
	const rows = card('Station e').getByTestId('idea-attempt');
	await expectText(rows.first(), 'Composition Solved with hints · Hint R2 · Miss: cue');
	await expect
		.element(rows.first())
		.toHaveAttribute('href', '/session/practice-1?problem=problem-2');
	await expectText(rows.last(), 'Recall Moved on · No hints');
	await expect
		.element(rows.last())
		.toHaveAttribute('href', '/session/practice-0?problem=problem-1');
});

test('an_unpractised_idea_says_so_without_history', async () => {
	await render(StationsPage);
	await card('Station c')
		.getByRole('button', { name: /Station c/ })
		.click();
	await expect.element(card('Station c').getByText('Not practised yet.')).toBeVisible();
	await expect
		.element(card('Station c').getByTestId('idea-history-toggle'))
		.not.toBeInTheDocument();
});
