import { expect, test } from 'vitest';
import { isBuiltInTool } from './built-in-tools.js';

test('saved_session_evidence_tools_are_built_in', () => {
	expect(isBuiltInTool('query_sessions')).toBe(true);
	expect(isBuiltInTool('grep_sessions')).toBe(true);
	expect(isBuiltInTool('hello_greet')).toBe(false);
});

test('list_attached_files_is_built_in', () => {
	expect(isBuiltInTool('list_attached_files')).toBe(true);
});
