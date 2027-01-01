import type { Entry, ToolResult } from '#lib/api/client.js';
import { isJobKind, type JobKind } from '#lib/jobs/jobs.js';
import { CONCLUDE_TOOL, PRACTICE_SUMMARY_TOOL, PROBLEM_TOOL } from '#lib/practice/state.js';
import { parseJson } from '#lib/questions/question-core.js';
import { asObject } from '#lib/questions/question-input.js';
import { isBuiltInTool } from './built-in-tools.js';
import { sendToUserText } from './delivery.js';

type Assistant = Extract<Entry, { kind: 'assistant' }>;
export type ResponseItem =
	| { kind: 'text'; text: string; part: number }
	| { kind: 'probe'; args: unknown; result?: ToolResult }
	| { kind: 'problem'; statement: string }
	| { kind: 'conclude'; args: unknown; toolCallId: string }
	| { kind: 'practice-summary'; args: unknown; toolCallId: string }
	| { kind: 'prepared-session'; result: ToolResult }
	| { kind: 'settings-proposal'; result: ToolResult }
	| { kind: 'graph-proposal'; result: ToolResult }
	| { kind: 'syllabus-proposal'; result: ToolResult }
	| { kind: 'syllabus-done'; result?: ToolResult }
	| { kind: 'tool-retry' }
	| { kind: 'image'; result?: ToolResult }
	| { kind: 'job'; jobKind: JobKind; toolCallId: string }
	| {
			kind: 'tool';
			name: string;
			args: unknown;
			result?: ToolResult;
			stopped: boolean;
			toolCallId: string;
	  };

export function responseProse(
	entry: Assistant,
	results: Map<string, ToolResult> | undefined,
	streaming: boolean
) {
	const items: ResponseItem[] = [];
	let text = '';
	let start = 0;
	function flushText() {
		if (text) items.push({ kind: 'text', text, part: start });
		text = '';
	}
	for (const [index, part] of entry.parts.entries()) {
		if (part.type === 'text') {
			if (!text) start = index;
			text += part.text;
		}
		if (part.type !== 'tool_call') continue;
		const result = results?.get(part.tool_call_id);
		if (!isBuiltInTool(part.tool_name)) {
			flushText();
			const stopped = entry.stop_reason === 'aborted' || entry.stop_reason === 'error';
			items.push({
				kind: 'tool',
				name: part.tool_name,
				args: part.arguments,
				result,
				stopped,
				toolCallId: part.tool_call_id
			});
		} else if (result?.is_error) {
			if (result.text !== 'Operation aborted' && entry.stop_reason !== 'aborted') {
				flushText();
				items.push({ kind: 'tool-retry' });
			}
		} else if (part.tool_name === 'invalidate_assessment' && result) {
			flushText();
			const details = asObject(result.details);
			if (typeof details?.reason === 'string' && typeof details.correction === 'string') {
				items.push({
					kind: 'text',
					text: '**Assessment withdrawn**\n\n' + details.reason + '\n\n' + details.correction,
					part: index
				});
			}
		} else if (part.tool_name === 'show_image') {
			flushText();
			items.push({ kind: 'image', result });
		} else if (result && isJobKind(part.tool_name)) {
			flushText();
			items.push({ kind: 'job', jobKind: part.tool_name, toolCallId: part.tool_call_id });
		} else if (result && part.tool_name === PROBLEM_TOOL) {
			flushText();
			const statement = asObject(parseJson(part.arguments))?.statement;
			items.push({ kind: 'problem', statement: typeof statement === 'string' ? statement : '' });
		} else if (result && part.tool_name === CONCLUDE_TOOL) {
			flushText();
			items.push({ kind: 'conclude', args: part.arguments, toolCallId: part.tool_call_id });
		} else if (result && part.tool_name === PRACTICE_SUMMARY_TOOL) {
			flushText();
			items.push({
				kind: 'practice-summary',
				args: part.arguments,
				toolCallId: part.tool_call_id
			});
		} else if (part.tool_name === 'probe_done') {
			flushText();
			items.push({ kind: 'probe', args: part.arguments, result });
		} else if (result && part.tool_name === 'prepare_session') {
			flushText();
			items.push({ kind: 'prepared-session', result });
		} else if (result && part.tool_name === 'propose_graph_changes') {
			flushText();
			items.push({ kind: 'graph-proposal', result });
		} else if (result && part.tool_name === 'propose_settings_change') {
			flushText();
			items.push({ kind: 'settings-proposal', result });
		} else if (result && part.tool_name === 'propose_syllabus') {
			flushText();
			items.push({ kind: 'syllabus-proposal', result });
		} else if (result && part.tool_name === 'mark_syllabus_block_done') {
			flushText();
			items.push({ kind: 'syllabus-done', result });
		} else if (
			part.tool_name === 'send_to_user' &&
			entry.stop_reason !== 'aborted' &&
			entry.stop_reason !== 'error'
		) {
			flushText();
			const delivered = sendToUserText(part.arguments, streaming);
			if (delivered) items.push({ kind: 'text', text: delivered, part: index });
		}
	}
	flushText();
	return items;
}
