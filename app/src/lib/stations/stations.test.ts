import { describe, expect, it } from 'vitest';
import type { Station, StationPlan } from '#lib/api/client.js';
import { practiceLabel, practiceRequest, practicedCount, statusLabel } from './stations.js';

const idea = (id: string, solved = 0) => ({
	id,
	name: `Idea ${id}`,
	statement: `${id} holds`,
	solved
});
const station = (status: Station['status'], ideas = [idea('a'), idea('b')]): Station => ({
	id: 'st',
	title: 'Limits',
	summary: null,
	status,
	ideas,
	resume_session_id: null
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

describe('practice', () => {
	it('puts the least solved ideas first so repeated launches reach every idea', () => {
		const mixed = station('ready', [idea('a', 2), idea('b', 0), idea('c', 2), idea('d', 0)]);
		const request = practiceRequest(
			{ session_id: 'l', title: 't', stations: [mixed], not_placed: [] },
			mixed
		);
		expect(request.graphContext.propositions.map((p) => p.id)).toEqual(['b', 'd', 'a', 'c']);
	});

	const plan: StationPlan = {
		session_id: 'lesson',
		title: 'Calculus',
		stations: [station('completed'), station('ready')],
		not_placed: []
	};

	it('offers Practice again once a station is completed', () => {
		expect(practiceLabel(station('completed'))).toBe('Practice again');
		expect(practiceLabel(station('ready'))).toBe('Practice');
		expect(practiceLabel(station('in_progress'))).toBe('Practice');
	});

	it('counts the completed stations as practiced', () => {
		expect(practicedCount(plan)).toBe(1);
	});

	it('requests a practice session on the ideas of the station, linked to it', () => {
		expect(practiceRequest(plan, plan.stations[1])).toEqual({
			title: 'Practice: Limits',
			graphContext: {
				propositions: [
					{ id: 'a', name: 'Idea a', statement: 'a holds' },
					{ id: 'b', name: 'Idea b', statement: 'b holds' }
				],
				station: { session_id: 'lesson', station_id: 'st' }
			},
			opening: `Let's practice the concepts from "Limits". Start with a targeted problem.`
		});
	});
});
