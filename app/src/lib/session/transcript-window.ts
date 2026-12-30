import type { Entry } from '#lib/api/client.js';

/** Rows a long lesson opens with, before going back to the start of that exchange. */
export const OPEN_ROWS = 40;
/** Rows each **Load previous messages** adds, before going back to the start of that exchange. */
export const LOAD_ROWS = 40;
/** Proposals wait for the learner to apply or dismiss them. */
const PROPOSAL_TOOLS = ['propose_graph_changes', 'propose_settings_change', 'propose_syllabus'];
/** Markers for something the learner did, like a typed message. */
const LEARNER_MARKERS = [
	'practice-thinking',
	'practice-next',
	'practice-wrap-up',
	'problem-dismissed'
];

type Cards = { has: (entryId: string) => boolean };

function isRow(entry: Entry, cards: Cards) {
	if (entry.kind === 'user' || entry.kind === 'assistant') return true;
	if (entry.kind === 'marker') return entry.display;
	return cards.has(entry.entry_id!);
}

function startsExchange(entry: Entry, cards: Cards) {
	if (entry.kind === 'user') return true;
	if (entry.kind === 'marker') return entry.display && LEARNER_MARKERS.includes(entry.marker_type);
	return entry.kind === 'tool_result' && cards.has(entry.entry_id!);
}

/** Where to start showing so at least `rows` rows before index `end` show, without cutting an
 * exchange; 0 when nothing older would be left out. */
export function windowStart(entries: Entry[], cards: Cards, end: number, rows: number): number {
	let count = 0;
	for (let index = end - 1; index > 0; index--) {
		const entry = entries[index]!;
		if (isRow(entry, cards)) count++;
		if (count >= rows && startsExchange(entry, cards))
			return entries.slice(0, index).some((older) => isRow(older, cards)) ? index : 0;
	}
	return 0;
}

/** Indexes of entries the learner may still have to act on, which must stay shown. */
export function actionIndexes(
	entries: Entry[],
	entryIds: ReadonlySet<string | undefined>,
	decidedCalls: { has: (toolCallId: string) => boolean }
): number[] {
	return entries.flatMap((entry, index) =>
		entryIds.has(entry.entry_id) ||
		(entry.kind === 'tool_result' &&
			!entry.is_error &&
			PROPOSAL_TOOLS.includes(entry.tool_name) &&
			!decidedCalls.has(entry.tool_call_id))
			? [index]
			: []
	);
}

/** The first shown entry: the newest rows, further back for anything in `actions`, and never later
 * than an entry in `keptIds`, already shown or asked for. */
export function shownStart(
	entries: Entry[],
	cards: Cards,
	actions: number[],
	keptIds: (string | undefined)[]
): number {
	const starts = [
		windowStart(entries, cards, entries.length, OPEN_ROWS),
		...actions.map((index) => windowStart(entries, cards, index + 1, 1))
	];
	const kept = entries.findIndex((entry) => entry.entry_id && keptIds.includes(entry.entry_id));
	if (kept >= 0) starts.push(kept);
	return Math.min(...starts);
}
