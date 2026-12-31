import type { Entry } from '#lib/api/client.js';
import { parseJson } from '#lib/questions/question-core.js';
import type { SavedToolCall } from './types.js';

/** The calls to these tools that have a result, oldest first, as the transcript saved them. */
export function savedToolCalls(entries: Entry[], toolNames: string[]): SavedToolCall[] {
	const results = new Map<string, SavedToolCall['result']>();
	for (const entry of entries)
		if (entry.kind === 'tool_result')
			results.set(entry.tool_call_id, {
				text: entry.text,
				details: entry.details,
				isError: entry.is_error ?? false
			});
	const calls: SavedToolCall[] = [];
	for (const entry of entries) {
		if (entry.kind !== 'assistant') continue;
		for (const part of entry.parts) {
			const result = part.type === 'tool_call' ? results.get(part.tool_call_id) : undefined;
			if (part.type === 'tool_call' && result && toolNames.includes(part.tool_name))
				calls.push({
					toolCallId: part.tool_call_id,
					toolName: part.tool_name,
					input: parseJson(part.arguments),
					result
				});
		}
	}
	return calls;
}
