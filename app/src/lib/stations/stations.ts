import type { GraphContext, Station, StationPlan } from '#lib/api/client.js';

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

/** What starting Practice on a station creates: the session title, its graph context, and the opening message. */
export function practiceRequest(
	plan: StationPlan,
	station: Station
): { title: string; graphContext: GraphContext; opening: string } {
	return {
		title: `Practice: ${station.title}`,
		graphContext: {
			propositions: [...station.ideas]
				.sort((a, b) => a.solved - b.solved)
				.map(({ id, name, statement }) => ({ id, name, statement })),
			station: { session_id: plan.session_id, station_id: station.id }
		},
		opening: `Let's practice the concepts from "${station.title}". Start with a targeted problem.`
	};
}

/** The query string that selects a lesson's plan on the Station Practice page. */
export const stationQuery = (sessionId: string) => `?session=${encodeURIComponent(sessionId)}`;
