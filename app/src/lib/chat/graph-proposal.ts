import { asObject } from '#lib/questions/question-input.js';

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

export function parseGraphProposal(details: unknown): GraphProposal | undefined {
	const raw = asObject(details);
	if (typeof raw?.summary !== 'string' || !Array.isArray(raw.items) || !raw.items.length) return;
	const strings = (value: unknown) =>
		Array.isArray(value) && value.every((v) => typeof v === 'string');
	if (
		!raw.items.every((item) => {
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
		})
	)
		return;
	return raw as unknown as GraphProposal;
}
