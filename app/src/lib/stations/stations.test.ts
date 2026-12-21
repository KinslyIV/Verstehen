import { describe, expect, it } from 'vitest';
import type { Station } from '#lib/api/client.js';
import { attemptFixture, ideaFixture, planFixture, stationFixture } from './station-fixtures.js';
import {
	ideaAttempts,
	launchOrder,
	overviewParts,
	practiceLabel,
	practiceRequest,
	practicedCount,
	problemQuery,
	statusLabel
} from './stations.js';

const idea = ideaFixture;
const station = (status: Station['status'], ideas = [idea('a'), idea('b')], more = {}) => ({
	...stationFixture('st', status, ideas, more),
	title: 'Limits',
	summary: null
});

describe('status labels', () => {
	it('names upcoming and ready stations', () => {
		expect(statusLabel(station('upcoming', []))).toBe('Upcoming');
		expect(statusLabel(station('ready'))).toBe('Ready');
	});

	it('counts the solved ideas of a station in progress', () => {
		expect(statusLabel(station('in_progress', [idea('a', 2), idea('b')]))).toBe(
			'In progress · 1/2'
		);
	});

	it('shows the rounds only once the weakest idea was solved more than once', () => {
		expect(statusLabel(station('completed', [idea('a', 3), idea('b', 1)]))).toBe('Completed');
		expect(statusLabel(station('completed', [idea('a', 3), idea('b', 2)]))).toBe('Completed · 2×');
	});
});

describe('overview', () => {
	it('lists ideas only until a problem was practised', () => {
		expect(overviewParts(station('ready', [idea('a')]))).toEqual(['1 idea']);
	});

	it('adds the distinct problems and the last practice', () => {
		const parts = overviewParts(
			station('in_progress', [idea('a'), idea('b')], {
				problems: 3,
				last_practiced: '2025-12-03T10:00:00Z'
			})
		);
		expect(parts.slice(0, 2)).toEqual(['2 ideas', '3 problems']);
		expect(parts[2]).toMatch(/^last .*2025/);
	});
});

describe('history', () => {
	it('gives each idea the attempts that target it and links each to its problem', () => {
		const shared = attemptFixture('problem-1', ['a', 'b']);
		const only = attemptFixture('problem-2', ['b']);
		expect(ideaAttempts([shared, only], idea('a'))).toEqual([shared]);
		expect(ideaAttempts([shared, only], idea('b'))).toEqual([shared, only]);
		expect(problemQuery(shared)).toBe('?problem=problem-1');
	});
});

describe('practice', () => {
	it('puts the least solved ideas first so repeated launches reach every idea', () => {
		const mixed = station('ready', [idea('a', 2), idea('b', 0), idea('c', 2), idea('d', 0)]);
		const request = practiceRequest(planFixture({ stations: [mixed] }), mixed);
		expect((request.graphContext.propositions ?? []).map((p) => p.id)).toEqual([
			'b',
			'd',
			'a',
			'c'
		]);
	});

	it('breaks ties by oldest practice, never practised first, then station order', () => {
		const at = (last_practiced: string) => ({ last_practiced });
		const ideas = [
			idea('recent', 1, at('2026-12-05T10:00:00Z')),
			idea('old', 1, at('2026-12-01T10:00:00Z')),
			idea('never1', 1),
			idea('never2', 1),
			idea('solvedLess', 0, at('2026-12-09T10:00:00Z'))
		];
		expect(launchOrder(ideas).map((i) => i.id)).toEqual([
			'solvedLess',
			'never1',
			'never2',
			'old',
			'recent'
		]);
	});

	const plan = planFixture({
		session_id: 'lesson',
		stations: [station('completed'), station('ready')]
	});

	it('offers Practice again once a station is completed', () => {
		expect(practiceLabel(station('completed'))).toBe('Practice again');
		expect(practiceLabel(station('ready'))).toBe('Practice');
		expect(practiceLabel(station('in_progress'))).toBe('Practice');
	});

	it('counts the completed stations as practiced', () => {
		expect(practicedCount(plan)).toBe(1);
	});

	it('requests a practice session on the ideas of the station, linked to it, in its lesson folder', () => {
		expect(practiceRequest({ ...plan, folder_id: 'physics' }, plan.stations[1])).toEqual({
			title: 'Practice: Limits',
			folderId: 'physics',
			graphContext: {
				propositions: [
					{ id: 'a', name: 'Idea a', statement: 'a holds' },
					{ id: 'b', name: 'Idea b', statement: 'b holds' }
				],
				station: { session_id: 'lesson', station_id: 'st' }
			},
			opening: `Let's practice the concepts from "Limits". Start with a targeted problem.`
		});
		expect(practiceRequest(plan, plan.stations[1]).folderId).toBeUndefined();
	});
});
