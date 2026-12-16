import type { Entry, ToolResult } from '#lib/api/client.js';
import { parseJson, questionKinds, stripModelValueDebris } from '#lib/questions/question-core.js';
import { asObject } from '#lib/questions/question-input.js';
import { responseResults, sendToUserText } from './delivery.js';

/** A prose block in the transcript: the entry and, when known, the part it starts at. */
export interface TeachingStep {
	entryId: string;
	part?: number;
}

function isProse(
	entry: Extract<Entry, { kind: 'assistant' }>,
	part: Extract<Entry, { kind: 'assistant' }>['parts'][number]
) {
	if (part.type === 'text') return part.text.trim().length > 0;
	return (
		part.type === 'tool_call' &&
		part.tool_name === 'send_to_user' &&
		entry.stop_reason !== 'aborted' &&
		entry.stop_reason !== 'error' &&
		sendToUserText(part.arguments, false) !== undefined
	);
}

function questionRole(value: unknown) {
	if (typeof value !== 'string') return;
	const role = stripModelValueDebris(value);
	if (role === 'predict' || role === 'check') return role;
}

/** A prediction introduces a passage; a check follows one. Stop at a new exchange or
 * assessment rather than borrowing unrelated tutor prose. A role-less question links to
 * its own reply once that shows in the transcript: answered, or with prose. */
export function firstTeachingStepByNode(entries: Entry[]): Map<string, TeachingStep> {
	const { results } = responseResults(entries);
	const steps = new Map<string, TeachingStep>();
	const legacy = new Map<string, TeachingStep>();
	const record = (nodeId: string, step: TeachingStep) => {
		if (!steps.has(nodeId)) steps.set(nodeId, step);
	};
	let preceding: TeachingStep | undefined;
	let predicting: string | undefined;
	for (const entry of entries) {
		if (entry.kind === 'tool_result') continue;
		if (entry.kind === 'marker' && (!entry.display || entry.marker_type === 'compaction')) continue;
		if (entry.kind !== 'assistant' || !entry.entry_id) {
			preceding = predicting = undefined;
			continue;
		}
		const entryId = entry.entry_id;
		for (const [index, part] of entry.parts.entries()) {
			if (isProse(entry, part)) {
				const step = { entryId, part: index };
				if (predicting) record(predicting, step);
				predicting = undefined;
				preceding = step;
				continue;
			}
			if (part.type !== 'tool_call' || !Object.hasOwn(questionKinds, part.tool_name)) continue;
			const result: ToolResult | undefined = results.get(entryId)?.get(part.tool_call_id);
			if (result?.is_error) continue;
			const args =
				part.tool_name === 'quiz' || part.tool_name === 'explain'
					? asObject(parseJson(part.arguments))
					: undefined;
			predicting = undefined;
			const nodeId = args?.nodeId;
			if (typeof nodeId === 'string' && nodeId) {
				const role = questionRole(args?.type);
				if (role === 'predict') predicting = nodeId;
				else if (role === 'check') {
					if (preceding) record(nodeId, preceding);
				} else if (!legacy.has(nodeId) && (result || entry.parts.some((p) => isProse(entry, p))))
					legacy.set(nodeId, { entryId });
			}
			preceding = undefined;
		}
	}
	for (const [nodeId, step] of legacy) record(nodeId, step);
	return steps;
}

/** The rendered prose block holding a step: the last block starting at or before its part. */
export function teachingStepElement(root: ParentNode, step: TeachingStep): HTMLElement | undefined {
	const rows = [
		...root.querySelectorAll<HTMLElement>(`[data-source-entry-id="${CSS.escape(step.entryId)}"]`)
	];
	const { part } = step;
	const prose =
		part === undefined
			? []
			: rows.filter(
					(row) => row.dataset.prosePart !== undefined && Number(row.dataset.prosePart) <= part
				);
	return withBox(prose.at(-1) ?? rows[0]);
}

/** The element itself, or its nearest ancestor that has a box to scroll to and highlight. */
function withBox(element: HTMLElement | undefined) {
	let boxed = element;
	while (boxed && getComputedStyle(boxed).display === 'contents')
		boxed = boxed.parentElement ?? undefined;
	return boxed;
}

export function flashJumpTarget(target: HTMLElement) {
	const clear = () => delete target.dataset.jumpHighlight;
	target.dataset.jumpHighlight = '';
	target
		.animate([{ backgroundColor: 'color-mix(in oklab, var(--primary) 16%, transparent)' }, {}], {
			duration: 1600,
			easing: 'ease-out'
		})
		.finished.then(clear, clear);
}
