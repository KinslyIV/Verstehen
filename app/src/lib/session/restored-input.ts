import type { Entry, QuestionAnswer, Reference, UserImage } from '#lib/api/client.js';
import { questionCallsOf } from '#lib/questions/pending.js';
import { draftOfAnswer, type QuestionDraft } from '#lib/questions/question-core.js';
import { asObject } from '#lib/questions/question-input.js';
import { sameReference } from '#lib/references/reference.js';
import type { PendingImage } from './composer-images.svelte.js';

/** One submitted input, as it goes back into its field. */
export interface SentInput {
	text: string;
	references: Reference[];
	images: UserImage[];
}

/** What a revert puts back: a message, a problem's work, or each reopened question's answer by key. */
export interface RestoredInput {
	message?: SentInput;
	thinking?: SentInput & { problemCallId: string };
	answers: { key: string; draft: QuestionDraft; references: Reference[]; images: UserImage[] }[];
}

/** What one field holds unsent; its images may still be uploading. */
export interface FieldWork {
	text: string;
	references: Reference[];
	images: PendingImage[];
}

export const hasWork = ({ text, references, images }: FieldWork) =>
	!!text.trim() || references.length > 0 || images.length > 0;

export function sameWork(a: FieldWork, b: FieldWork): boolean {
	const contents = ({ text, references, images }: FieldWork) =>
		JSON.stringify([text, references, images.map(({ id }) => id)]);
	return contents(a) === contents(b);
}

/** Whether `current` holds unsent work that differs from what the learner confirmed losing. */
export const changedSince = (current: FieldWork, confirmed?: FieldWork): boolean =>
	hasWork(current) && !(confirmed && sameWork(confirmed, current));

/** Restored text, then what was typed since. */
export const joinTexts = (restored: string, typed: string) =>
	restored === typed ? typed : [restored, typed].filter(Boolean).join('\n\n');

/** Restored quotes, then those added since, each once. */
export const joinQuotes = (restored: Reference[], added: Reference[]) => [
	...restored.filter((quote) => !added.some((known) => sameReference(known, quote))),
	...added
];

/** Read the reverted action's input, and its later siblings' answers, from the history before the revert. */
export function restoredInput(entries: Entry[], entryId: string): RestoredInput {
	const at = entries.findIndex((entry) => entry.entry_id === entryId);
	const target = entries[at];
	if (target?.kind === 'user')
		return {
			message: {
				text: target.text,
				references: target.references ?? [],
				images: target.images ?? []
			},
			answers: []
		};
	if (target?.kind === 'marker' && target.marker_type === 'practice-thinking') {
		const details = asObject(target.details) as
			(Partial<SentInput> & { problem_call_id?: string }) | undefined;
		if (!details?.problem_call_id) return { answers: [] };
		return {
			thinking: {
				problemCallId: details.problem_call_id,
				text: details.text ?? '',
				references: details.references ?? [],
				images: details.images ?? []
			},
			answers: []
		};
	}
	if (target?.kind !== 'tool_result') return { answers: [] };
	const reopened = questionCallsOf(entries.slice(0, at));
	const answers: RestoredInput['answers'] = [];
	for (const entry of entries.slice(at)) {
		if (entry.kind === 'assistant') break;
		if (entry.kind !== 'tool_result' || entry.is_error) continue;
		const call = reopened.find(({ toolCallId }) => toolCallId === entry.tool_call_id);
		const answer = asObject(entry.details) as unknown as QuestionAnswer | undefined;
		if (!call?.question || !answer?.kind || answer.dismissed) continue;
		answers.push({
			key: call.key,
			draft: draftOfAnswer(call.question, answer),
			references: answer.references ?? [],
			images: answer.images ?? []
		});
	}
	return { answers };
}
