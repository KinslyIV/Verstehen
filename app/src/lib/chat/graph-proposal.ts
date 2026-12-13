import { asObject } from '#lib/questions/question-input.js';
import { parseProposalDetails } from './proposal-decision.svelte.js';

export interface GraphProposalItem {
	id: string;
	change: { kind: string };
	dependencies: string[];
	preview: {
		title: string;
		before: string[];
		after: string[];
		warning: string | null;
		dropped_chains: string[];
		match: string | null;
	};
}
export interface GraphProposal {
	summary: string;
	items: GraphProposalItem[];
}

const strings = (value: unknown) =>
	Array.isArray(value) && value.every((v) => typeof v === 'string');

export function parseGraphProposal(details: unknown): GraphProposal | undefined {
	return parseProposalDetails<GraphProposal>(asObject(details), (item) => {
		const row = asObject(item);
		const preview = asObject(row?.preview);
		return (
			typeof row?.id === 'string' &&
			typeof asObject(row.change)?.kind === 'string' &&
			strings(row.dependencies) &&
			typeof preview?.title === 'string' &&
			strings(preview.before) &&
			strings(preview.after) &&
			strings(preview.dropped_chains) &&
			(preview.warning === null || typeof preview.warning === 'string') &&
			(preview.match === null || typeof preview.match === 'string')
		);
	});
}
