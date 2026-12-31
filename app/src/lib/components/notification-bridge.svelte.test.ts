import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import type { Notification } from '#lib/api/client.js';
import { live } from '#lib/api/live.svelte.js';
import { forgetDemoNotices, hasUnseenDemo } from '#lib/code/demos.svelte.js';
import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';
import NotificationBridge from './notification-bridge.svelte';

const stream = vi.hoisted(() => ({
	receive: undefined as ((event: Notification) => void) | undefined
}));
vi.mock('#lib/plugins/plugins.svelte.js', () => ({
	plugins: { deliver: vi.fn(), resync: vi.fn(), sync: vi.fn(async () => {}) }
}));
vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof import('#lib/api/client.js')>()),
	streamNotifications: (
		receive: (event: Notification) => void,
		_: AbortSignal,
		opened?: () => void
	) => {
		stream.receive = receive;
		opened?.();
		return new Promise<void>(() => {});
	}
}));

let follow: { open: () => Promise<unknown>; reconnected: () => void };
const send = (event: Partial<Notification>) =>
	stream.receive!({ type: 'code-demos-changed', session_id: 's2', ...event } as Notification);

beforeEach(() => {
	vi.spyOn(live, 'follow').mockImplementation(async (open, reconnected, signal) => {
		follow = { open: () => open(signal, () => {}), reconnected };
		await follow.open();
	});
	sidePanelNotices.messages = [];
});
afterEach(() => {
	forgetDemoNotices('s2');
	vi.restoreAllMocks();
});

test('a_demo_that_passed_in_another_session_shows_a_message', () => {
	render(NotificationBridge);
	send({ demo: { id: 'd1', title: 'Slope' } });
	expect(sidePanelNotices.messages.map((message) => message.label)).toEqual(['New demo: Slope']);
	expect(hasUnseenDemo('s2')).toBe(true);
});

test('a_demo_that_failed_its_check_shows_no_message_and_no_row_mark', () => {
	render(NotificationBridge);
	send({});
	expect(sidePanelNotices.messages).toEqual([]);
	expect(hasUnseenDemo('s2')).toBe(false);
});

test('a_reconnect_never_replays_old_demos_as_new', () => {
	render(NotificationBridge);
	send({ demo: { id: 'd1', title: 'Slope' } });
	sidePanelNotices.messages = [];
	forgetDemoNotices('s2');

	follow.reconnected();
	void follow.open();

	expect(sidePanelNotices.messages).toEqual([]);
	expect(hasUnseenDemo('s2')).toBe(false);
});

test('a_deleted_session_loses_its_messages_dots_and_pending_open', () => {
	render(NotificationBridge);
	sidePanelNotices.arrivedOffScreen({
		sessionId: 's2',
		tab: 'plugin:nb:book',
		itemId: 'n1',
		label: 'New notebook'
	});
	sidePanelNotices.arrivedOffScreen({ sessionId: 's3', tab: 'demos', itemId: 'd', label: 'Demo' });
	sidePanelNotices.request = { sessionId: 's2', tab: 'plugin:nb:book', itemId: 'n1', label: '' };
	send({ type: 'session-deleted' });
	expect(sidePanelNotices.messages.map((item) => item.sessionId)).toEqual(['s3']);
	expect(sidePanelNotices.hasUnseen('s2')).toBe(false);
	expect(sidePanelNotices.request).toBeNull();
	sidePanelNotices.forget('s3');
});
