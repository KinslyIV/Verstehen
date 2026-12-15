import type {
	GraphContext,
	PracticeAttempt,
	Station,
	StationIdea,
	StationPlan
} from '#lib/api/client.js';
import { formatMessageTime } from '#lib/session/message-meta.js';

const solvedIdeas = (station: Station) => station.ideas.filter((idea) => idea.solved > 0).length;
const rounds = (station: Station) => Math.min(...station.ideas.map((idea) => idea.solved));

/** The status line of a station card. */
export function statusLabel(station: Station): string {
	switch (station.status) {
		case 'upcoming':
			return 'Upcoming';
		case 'ready':
			return 'Ready';
		case 'in_progress':
			return `In progress · ${solvedIdeas(station)}/${station.ideas.length}`;
		case 'completed':
			return rounds(station) > 1 ? `Completed · ${rounds(station)}×` : 'Completed';
	}
}

export const practiceLabel = (station: Station) =>
	station.status === 'completed' ? 'Practice again' : 'Practice';

export const practicedCount = (plan: StationPlan) =>
	plan.stations.filter((station) => station.status === 'completed').length;

const practicedAt = (idea: StationIdea) =>
	idea.last_practiced ? Date.parse(idea.last_practiced) : -Infinity;

/** Least solved first; on a tie the idea practised longest ago, never practised first; else station order. */
export const launchOrder = (ideas: StationIdea[]) =>
	[...ideas].sort((a, b) => a.solved - b.solved || practicedAt(a) - practicedAt(b));

/** What starting Practice on a station creates: the session title, its folder, graph context, and opening message. */
export function practiceRequest(
	plan: StationPlan,
	station: Station
): { title: string; folderId?: string; graphContext: GraphContext; opening: string } {
	return {
		title: `Practice: ${station.title}`,
		folderId: plan.folder_id ?? undefined,
		graphContext: {
			propositions: launchOrder(station.ideas).map(({ id, name, statement }) => ({
				id,
				name,
				statement
			})),
			station: { session_id: plan.session_id, station_id: station.id }
		},
		opening: `Let's practice the concepts from "${station.title}". Start with a targeted problem.`
	};
}

/** The query string that selects a lesson's plan on the Station Practice page. */
export const stationQuery = (sessionId: string) => `?session=${encodeURIComponent(sessionId)}`;

/** A station card's overview line after its status: ideas, distinct problems, and last practice. */
export function overviewParts(station: { ideas: StationIdea[] } & Partial<Station>): string[] {
	const parts = [`${station.ideas.length} ${station.ideas.length === 1 ? 'idea' : 'ideas'}`];
	if (station.problems)
		parts.push(`${station.problems} ${station.problems === 1 ? 'problem' : 'problems'}`);
	const last = formatMessageTime(station.last_practiced ?? undefined)?.short;
	if (last) parts.push(`last ${last}`);
	return parts;
}

/** The attempts on one idea, newest first, as the plan lists them. */
export const ideaAttempts = (attempts: PracticeAttempt[], idea: StationIdea) =>
	attempts.filter((attempt) => attempt.targets.includes(idea.id));

export const MODE_LABELS = {
	recall: 'Recall',
	discrimination: 'Discrimination',
	composition: 'Composition'
} as const;

export const OUTCOME_LABELS: Record<PracticeAttempt['outcome'], string> = {
	solved: 'Solved',
	solvedWithHints: 'Solved with hints',
	movedOn: 'Moved on',
	surrendered: 'Surrendered'
};

/** The hint rung an attempt needed and, on a miss, its class. */
export const attemptHelp = (attempt: PracticeAttempt) =>
	[
		attempt.rung ? `Hint ${attempt.rung}` : 'No hints',
		...(attempt.miss_class ? [`Miss: ${attempt.miss_class}`] : [])
	].join(' · ');

/** Where an attempt's problem was posed: its session, scrolled to the problem. */
export const problemQuery = (attempt: PracticeAttempt) =>
	`?problem=${encodeURIComponent(attempt.problem_entry_id)}`;
