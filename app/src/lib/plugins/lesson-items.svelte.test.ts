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
