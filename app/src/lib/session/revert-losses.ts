import type { RewindPreview } from '#lib/api/client.js';

const count = (n: number, one: string, many = `${one}s`) =>
	n ? [`${n} ${n === 1 ? one : many}`] : [];

/** What a revert deletes, one line per kind. `openWork` is unsent work in an open question or problem. */
export function lossesOf(preview: RewindPreview, openWork = false): string[] {
	return [
		...count(preview.messages, 'message'),
		...count(preview.questions, 'answered question'),
		...count(preview.side_threads, 'side thread'),
		...count(preview.side_messages, 'side message'),
		...count(preview.jobs, 'background job'),
		...count(preview.queued, 'queued message'),
		...(preview.stops_reply ? ['The reply being written'] : []),
		...(openWork ? ['Unsent work in the open question or problem'] : []),
		...(preview.side_threads ? ['Unsent drafts in deleted side threads'] : [])
	];
}
