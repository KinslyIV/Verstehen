import { afterEach, expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { lessonDemoPlacement } from '#lib/layout/lesson-demo-placement.svelte.js';
import { sidePanelHost } from '#lib/layout/side-panel-host.svelte.js';
import { createContext } from './context.js';
import { PluginRuntime } from './runtime.svelte.js';

afterEach(async () => {
	lessonDemoPlacement.set('conversation');
	sidePanelHost.sessionId = null;
	sidePanelHost.sessionKind = null;
	sidePanelHost.entries = [];
	await page.viewport(1280, 800);
});

function items() {
	const runtime = new PluginRuntime({ id: 'nb', name: 'Notebooks' } as never);
	runtime.registerPanel({
		id: 'book',
		name: 'Notebook',
		icon: '<svg></svg>',
		sessions: ['teaching'],
		mount: () => {}
	});
	const navigation = { openSession: vi.fn(), openHome: vi.fn(), openView: vi.fn() };
	const ctx = createContext(runtime, navigation as never, async () => ({}) as never);
	return ctx.app.lessonItems;
}

test('items_move_only_in_a_session_whose_kind_has_the_panel_and_stay_in_the_conversation_elsewhere', () => {
	const lessonItems = items();
	lessonDemoPlacement.set('panel');
	sidePanelHost.sessionId = 'lesson';
	sidePanelHost.sessionKind = 'teaching';
	expect(lessonItems.canMove('book', 'lesson')).toBe(true);
	expect(lessonItems.placement('book', 'lesson')).toBe('panel');

	sidePanelHost.sessionId = 'practice';
	sidePanelHost.sessionKind = 'practice';
	expect(lessonItems.canMove('book', 'practice')).toBe(false);
	expect(lessonItems.placement('book', 'practice')).toBe('conversation');
	expect(lessonItems.canMove('book', 'lesson')).toBe(false);
	expect(lessonItems.canMove('other', 'practice')).toBe(false);
});

test('a_phone_cannot_move_items_whatever_the_session', async () => {
	const lessonItems = items();
	lessonDemoPlacement.set('panel');
	sidePanelHost.sessionId = 'lesson';
	sidePanelHost.sessionKind = 'teaching';
	await page.viewport(400, 800);
	await expect.poll(() => lessonItems.canMove('book', 'lesson')).toBe(false);
	expect(lessonItems.placement('book', 'lesson')).toBe('conversation');
});

const assistant = (calls: [id: string, tool: string, args: string][]) =>
	({
		kind: 'assistant',
		entry_id: `a-${calls[0]![0]}`,
		parts: calls.map(([id, tool, args]) => ({
			type: 'tool_call',
			tool_call_id: id,
			tool_name: tool,
			arguments: args
		}))
	}) as never;
const toolResult = (id: string, tool: string, details: unknown) =>
	({
		kind: 'tool_result',
		entry_id: `r-${id}`,
		tool_call_id: id,
		tool_name: tool,
		text: 'ok',
		is_error: false,
		details
	}) as never;

test('a_plugin_watching_saved_calls_sees_every_one_of_the_open_lesson_including_old_messages', async () => {
	const lessonItems = items();
	const seen: [string | null, string[]][] = [];
	sidePanelHost.sessionId = 'lesson';
	sidePanelHost.entries = [
		assistant([['c1', 'book_show', '{"title":"One"}']]),
		toolResult('c1', 'book_show', { n: 1 }),
		assistant([
			['c2', 'other_tool', '{}'],
			['c3', 'book_show', '{"title":"Three"}']
		]),
		toolResult('c2', 'other_tool', {}),
		toolResult('c3', 'book_show', { n: 3 })
	];
	const stop = lessonItems.watchSaved(['book_show'], (sessionId, calls) =>
		seen.push([sessionId, calls.map((call) => call.toolCallId)])
	);
	expect(seen).toEqual([['lesson', ['c1', 'c3']]]);
	sidePanelHost.entries = [
		...sidePanelHost.entries,
		assistant([['c4', 'book_show', '{}']])
	];
	await Promise.resolve();
	expect(seen).toHaveLength(1);
	sidePanelHost.entries = [...sidePanelHost.entries, toolResult('c4', 'book_show', { n: 4 })];
	await expect.poll(() => seen.length).toBe(2);
	expect(seen[1]).toEqual(['lesson', ['c1', 'c3', 'c4']]);
	stop();
});
