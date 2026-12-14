import type { PracticeAttempt, Station, StationIdea, StationPlan } from '#lib/api/client.js';

/** An idea never practised unless `practice` says otherwise. */
export const ideaFixture = (
	id: string,
	solved = 0,
	practice: Partial<StationIdea> = {}
): StationIdea => ({
	id,
	name: `Idea ${id}`,
	statement: `${id} holds`,
	solved,
	modes: { recall: 0, discrimination: 0, composition: 0 },
	independent: 0,
	with_hints: 0,
	last_practiced: null,
	...practice
});

export const stationFixture = (
	id: string,
	status: Station['status'],
	ideas: StationIdea[],
	more: Partial<Station> = {}
): Station => ({
	id,
	title: `Station ${id}`,
	summary: `About ${id}`,
	status,
	ideas,
	resume_session_id: null,
	problems: 0,
	last_practiced: null,
	...more
});

export const planFixture = (more: Partial<StationPlan> = {}): StationPlan => ({
	session_id: 'lesson',
	title: 'Calculus',
	folder_id: null,
	stations: [],
	not_placed: [],
	attempts: [],
	...more
});

export const attemptFixture = (
	problem_entry_id: string,
	targets: string[],
	more: Partial<PracticeAttempt> = {}
): PracticeAttempt => ({
	session_id: 'practice-1',
	problem_entry_id,
	concluded_at: '2026-12-03T10:00:00Z',
	mode: 'recall',
	outcome: 'solved',
	rung: null,
	miss_class: null,
	targets,
	...more
});
