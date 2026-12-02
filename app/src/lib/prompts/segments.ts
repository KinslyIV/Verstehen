import type { PromptSegment, PromptSegments } from '#lib/api/client.js';

const allAgents = [
	{ id: 'teacher', label: 'Teacher' },
	{ id: 'prober', label: 'Prober' },
	{ id: 'practice', label: 'Practice' },
	{ id: 'chat', label: 'Chat' },
	{ id: 'code', label: 'Code' }
] as const;

export type PromptSection = {
	id: string;
	label: string;
	segments: (PromptSegment & { usage?: string })[];
};

/** "teacher/20-teaching.md" becomes "Teaching". */
export function segmentName(path: string): string {
	const file = (path.split('/').at(-1) ?? '').replace(/\.[^.]+$/, '');
	const name = file.replace(/^[\d-]+/, '').replace(/-+/g, ' ');
	return name.charAt(0).toUpperCase() + name.slice(1);
}

function joinNames(names: string[]): string {
	return names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names.at(-1)}` : names[0];
}

/** Teacher, Prober, Practice, Chat, Code (desktop only), then each shared fragment once with the agents that use it. */
export function sectionedSegments(view: PromptSegments, desktop: boolean): PromptSection[] {
	const agents = allAgents.filter(({ id }) => id !== 'code' || desktop);
	const shared = new Map<string, PromptSegment>();
	for (const { id } of agents)
		for (const segment of view[id])
			if (segment.shared && !shared.has(segment.path)) shared.set(segment.path, segment);
	return [
		...agents.map(({ id, label }) => ({
			id,
			label,
			segments: view[id].filter((segment) => !segment.shared)
		})),
		{
			id: 'shared',
			label: 'Shared',
			segments: [...shared.values()].map((segment) => ({
				...segment,
				usage: `Used by ${joinNames(
					agents
						.filter(({ id }) => view[id].some((other) => other.path === segment.path))
						.map(({ label }) => label)
				)}`
			}))
		}
	];
}
