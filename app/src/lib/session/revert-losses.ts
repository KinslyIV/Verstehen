import type { RewindPreview } from '#lib/api/client.js';

const count = (n: number, one: string, many = `${one}s`) =>
	n ? [`${n} ${n === 1 ? one : many}`] : [];

/** What a revert deletes from the saved session, one line per kind. */
export function lossesOf(preview: RewindPreview): string[] {
	return [
		...count(preview.messages, 'message'),
		...count(preview.questions, 'answered question'),
		...count(preview.side_threads, 'side thread'),
		...count(preview.side_messages, 'side message'),
		...count(preview.jobs, 'background job'),
		...count(preview.queued, 'queued message'),
		...(preview.stops_reply ? ['The reply being written'] : [])
	];
}

/** What one field holds unsent. Drawings are images. */
export interface Unsent {
	written: boolean;
	quotes: number;
	images: number;
}

/** One line naming a draft and what these fields hold; none when they are all empty. */
export function unsentLoss(draft: string, fields: Unsent[], written = 'text'): string[] {
	const total = (key: 'quotes' | 'images') => fields.reduce((sum, field) => sum + field[key], 0);
	const held = [
		...(fields.some((field) => field.written) ? [written] : []),
		...count(total('quotes'), 'quote'),
		...count(total('images'), 'image')
	];
	return held.length ? [`${draft} (${held.join(', ')})`] : [];
}
