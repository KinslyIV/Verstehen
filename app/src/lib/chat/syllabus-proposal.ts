import { asObject } from '#lib/questions/question-input.js';

export interface ProposedSyllabusBlock {
	id: string;
	title: string;
	sources?: string | null;
	priority?: 'high' | 'medium' | 'low' | null;
	target_date?: string | null;
	notes?: string | null;
	objectives?: string[];
	optional?: boolean;
	depends_on?: string[];
}

export interface SyllabusProposal {
	folder_id: string;
	folder_name: string;
	title: string;
	description?: string | null;
	exam_date?: string | null;
	teaching_style?: 'first_principles' | 'problem_first';
	blocks: ProposedSyllabusBlock[];
	added_ids: string[];
	updated_ids: string[];
	removed_ids: string[];
	unchanged_ids: string[];
	is_update: boolean;
}

const isStringArray = (value: unknown): value is string[] =>
	Array.isArray(value) && value.every((item) => typeof item === 'string');

const isBlock = (value: unknown): value is ProposedSyllabusBlock => {
	const obj = asObject(value);
	return typeof obj?.id === 'string' && typeof obj?.title === 'string';
};

/** Parses the saved metadata of a `propose_syllabus` tool result; undefined when unreadable. */
export function parseSyllabusProposal(details: unknown): SyllabusProposal | undefined {
	const obj = asObject(details);
	if (
		!obj ||
		typeof obj.folder_id !== 'string' ||
		typeof obj.folder_name !== 'string' ||
		typeof obj.title !== 'string' ||
		!Array.isArray(obj.blocks) ||
		!obj.blocks.every(isBlock)
	) {
		return undefined;
	}
	return {
		folder_id: obj.folder_id,
		folder_name: obj.folder_name,
		title: obj.title,
		description: typeof obj.description === 'string' ? obj.description : null,
		exam_date: typeof obj.exam_date === 'string' ? obj.exam_date : null,
		teaching_style: obj.teaching_style === 'problem_first' ? 'problem_first' : 'first_principles',
		blocks: obj.blocks,
		added_ids: isStringArray(obj.added_ids) ? obj.added_ids : [],
		updated_ids: isStringArray(obj.updated_ids) ? obj.updated_ids : [],
		removed_ids: isStringArray(obj.removed_ids) ? obj.removed_ids : [],
		unchanged_ids: isStringArray(obj.unchanged_ids) ? obj.unchanged_ids : [],
		is_update: obj.is_update === true
	};
}
