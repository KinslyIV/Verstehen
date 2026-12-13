import { createRawSnippet } from 'svelte';
import { afterNavigate } from '$app/navigation';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { scheduleCleanup } from '#lib/layout/idle-cleanup.js';
import RootLayout from './+layout.svelte';

vi.mock('$app/navigation', () => ({ afterNavigate: vi.fn() }));
vi.mock('$app/state', () => ({ page: { route: { id: '/' } } }));
vi.mock('#lib/layout/idle-cleanup.js', () => ({ scheduleCleanup: vi.fn() }));
vi.mock('#lib/models/catalog.svelte.js', () => ({
	models: { start: vi.fn(async () => {}), reset: vi.fn() }
}));
vi.mock('#lib/api/connection.js', () => ({ clientMode: () => 'desktop' }));
vi.mock('#lib/session/android-back.js', () => ({ onAndroidBack: () => () => {} }));
vi.mock('#lib/components/notification-bridge.svelte', async () => ({
	default: () => {}
}));
vi.mock('#lib/components/system-bars.svelte', async () => ({
	default: () => {}
}));
vi.mock('mode-watcher', () => ({ ModeWatcher: () => {} }));

const originalVisibility = Object.getOwnPropertyDescriptor(Document.prototype, 'visibilityState');

function setVisibility(state: DocumentVisibilityState) {
	Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => state });
	document.dispatchEvent(new Event('visibilitychange'));
}

beforeEach(() => {
	vi.mocked(scheduleCleanup).mockReset();
});

afterEach(() => {
	if (originalVisibility) {
		Object.defineProperty(document, 'visibilityState', originalVisibility);
	} else {
		Reflect.deleteProperty(document, 'visibilityState');
	}
});

test('hiding_the_window_schedules_idle_cleanup_and_stops_after_unmount', async () => {
	const children = createRawSnippet(() => ({ render: () => '<div></div>' }));
	const screen = await render(RootLayout, { children, data: {} as never, params: {} as never });

	setVisibility('visible');
	expect(scheduleCleanup).not.toHaveBeenCalled();

	setVisibility('hidden');
	expect(scheduleCleanup).toHaveBeenCalledTimes(1);
	expect(scheduleCleanup).toHaveBeenCalledWith({ evictCaches: true });

	await screen.unmount();
	setVisibility('hidden');
	expect(scheduleCleanup).toHaveBeenCalledTimes(1);
	expect(scheduleCleanup).toHaveBeenCalledWith({ evictCaches: true });
});

test('navigation_schedules_quiet_cleanup_without_evicting_settled_caches', async () => {
	const children = createRawSnippet(() => ({ render: () => '<div></div>' }));
	await render(RootLayout, { children, data: {} as never, params: {} as never });
	const callback = vi.mocked(afterNavigate).mock.lastCall![0];
	callback({ to: null } as Parameters<typeof callback>[0]);
	expect(scheduleCleanup).toHaveBeenCalledExactlyOnceWith();
});
