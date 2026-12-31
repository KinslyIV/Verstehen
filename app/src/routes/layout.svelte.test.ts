import { mount, tick, unmount, type Component } from 'svelte';
import { afterEach, beforeEach, expect, onTestFinished, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { cdp, page, userEvent, server, type Locator } from 'vitest/browser';
import Root from './(lesson)/+page.svelte';
import PluginActions from '#lib/plugins/plugin-actions.svelte';
import Lesson from './lesson-test-harness.svelte';
import SessionThreadPage from './session-thread-test-page.svelte';
import CompactLeftFramePage from './compact-left-frame-page.svelte';
import TopBarEdgePage from './top-bar-edge-page.svelte';
import TopBarFramePage from './top-bar-frame-page.svelte';
import TopBarOverlayPage from './top-bar-overlay-page.svelte';
import TopBarScrolledFramePage from './top-bar-scrolled-frame-page.svelte';
import TopBarSelectionPage from './top-bar-selection-page.svelte';
import TopBarSelectionThreadPage from './top-bar-selection-thread-page.svelte';
import './layout.css';
import { scheduleCleanup } from '#lib/layout/idle-cleanup.js';
import type { Notification } from '#lib/api/client.js';
import { forgetDemoNotices, hasUnseenDemo } from '#lib/code/demos.svelte.js';
import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';
import { announcedDemos } from '#lib/jobs/lesson-demos.svelte.js';
import { returnPath } from '#lib/layout/return-path.svelte.js';
import { settingsOverlay } from '#lib/layout/settings-overlay.svelte.js';
import { compactMode } from '#lib/layout/compact-mode.svelte.js';
import { lessonDemoPlacement } from '#lib/layout/lesson-demo-placement.svelte.js';
import { EDGE_PX } from '#lib/layout/hiding-edge.svelte.js';
import { plugins } from '#lib/plugins/plugins.svelte.js';
import { PluginRuntime } from '#lib/plugins/runtime.svelte.js';
import type { PanelMountContext, PanelSession } from '#lib/plugins/types.js';
import { questionBatch } from '#lib/questions/question-fixtures.js';
import appHtml from '../app.html?raw';

const {
	gotoCalls,
	renameRequests,
	sessionRequests,
	itemRequests,
	sessionFilesRequests,
	subscribers,
	navigated,
	codeDetails,
	lessonEntries,
	lessonKinds,
	lessonRewinds,
	clientModeMock
} = vi.hoisted(() => ({
	codeDetails: { gate: undefined as Promise<void> | undefined },
	lessonEntries: new Map<string, unknown[]>(),
	lessonKinds: new Map<string, string>(),
	lessonRewinds: new Map<string, number>(),
	clientModeMock: vi.fn(() => 'sidecar'),
	gotoCalls: vi.fn(),
	renameRequests: vi.fn(async (id: string, title: string) => ({ id, title })),
	sessionRequests: vi.fn(async () => []),
	itemRequests: vi.fn(async (id: string) => ({
		id,
		title: 'Algebra',
		kind: 'teach',
		updated_at: '2026-01-01T00:00:00Z',
		busy: false
	})),
	sessionFilesRequests: vi.fn(async () => ({
		attachments: [],
		inherited: [],
		viewer_state: { tabs: [], active_path: null, tree_open: true }
	})),
	subscribers: new Set<(event: Notification) => void>(),
	navigated: new Set<(navigation: unknown) => void>()
}));

vi.mock('#lib/layout/idle-cleanup.js', async (original) => ({
	...(await original<typeof import('#lib/layout/idle-cleanup.js')>()),
	scheduleCleanup: vi.fn()
}));
vi.mock('#lib/api/connection.js', async (original) => ({
	...(await original<typeof import('#lib/api/connection.js')>()),
	clientMode: clientModeMock
}));
vi.mock('$app/navigation', () => ({
	beforeNavigate: vi.fn(),
	goto: async (...args: unknown[]) => {
		gotoCalls(...args);
	},
	afterNavigate: (callback: (navigation: unknown) => void) => {
		navigated.add(callback);
	}
}));
vi.mock('#lib/api/client.js', async (original) => {
	const actual = await original<typeof import('#lib/api/client.js')>();
	return {
		...actual,
		getSession: async (id: string) => ({
			id,
			title: id === 'two' ? 'Geometry' : id.startsWith('code-') ? 'Code App' : 'Algebra',
			kind: lessonKinds.get(id) ?? (id.startsWith('code-') ? 'code' : 'teach'),
			turn_in_flight: false,
			turn_error: null,
			rewinds: lessonRewinds.get(id) ?? 0,
			side_segments: id.startsWith('code-')
				? { by_entry: {}, entry_points: {}, current: null }
				: { by_entry: { a: 'a' }, entry_points: { a: 'a' }, current: 'a' },
			entries: lessonEntries.has(id)
				? lessonEntries.get(id)
				: id.startsWith('code-')
					? []
					: id === 'with-question'
						? [questionBatch('q1')]
						: [
								{
									kind: 'assistant',
									entry_id: 'a',
									stop_reason: 'stop',
									parts: [{ type: 'text', text: 'Slope is rise over run.' }]
								}
							]
		}),
		getCodeSession: async (id: string) => {
			await codeDetails.gate;
			if (id === 'code-remote')
				throw new actual.ApiError(
					409,
					'code_session_not_local',
					'This Code session runs on another device'
				);
			return { id, title: 'Code App', folder: '/work/app', layout: null, terminals: [] };
		},
		restoreCodeSession: async () => ({ layout: { tabs: [], activeTabId: null }, panes: [] }),
		listTerminalAgents: async () => [{ kind: 'shell', label: 'Shell' }],
		getSessionCoverage: async () => ({ covered: 0, total: 0, running: false }),
		getSessionFiles: sessionFilesRequests,
		listCodeDemos: async () => [
			{ id: 'd1', title: 'Slope', state: 'checked', error: null, updated_at: '1' },
			{ id: 'd2', title: 'Orbit', state: 'checked', error: null, updated_at: '1' }
		],
		getCodeDemo: async (_session: string, id: string) => ({
			id,
			title: id === 'd2' ? 'Orbit' : 'Slope',
			state: 'checked',
			error: null,
			updated_at: '1',
			html: `<p>${id}</p>`
		}),
		getJobs: async () => ({ jobs: [], turn_in_flight: false }),
		getExtractionStatus: async () => [],
		getSideChats: async () => ({ threads: [], answering: {} }),
		getModels: async () => ({ accounts: [], slots: {} }),
		refreshModels: async () => {},
		listChatGPTAccounts: async () => [],
		getClaudeCode: async () => ({ state: 'not_installed', tested_version: '2.1.327' }),
		getCodexStatus: async () => ({ state: 'not_installed', installed: false, signed_in: false }),
		getSettings: async () => ({
			models: {},
			background: { chatgpt: true, claude_code: true, antigravity: true, codex: true, custom: true }
		}),
		getSyncStatus: async () => ({
			enabled: false,
			device_id: 'dev-1',
			server_url: null,
			status: 'disabled',
			last_pushed_seq: 0,
			last_pulled_seq: 0,
			last_error: null,
			last_sync_at: null,
			pending_changes: 0,
			deferred_sessions: [],
			ssh_user: null,
			ssh_port: null,
			server_device_id: null,
			device_identity_missing: false
		}),
		getServerInstallStatus: async () => ({
			state: 'idle',
			mode: 'install',
			steps: [],
			logs: [],
			host_key: null,
			error: null,
			error_code: null
		}),
		listSessions: sessionRequests,
		getSessionItem: itemRequests,
		renameSession: renameRequests,
		streamNotifications: (
			receive: (event: Notification) => void,
			signal: AbortSignal,
			opened?: () => void
		) =>
			new Promise<void>((resolve) => {
				subscribers.add(receive);
				opened?.();
				signal.addEventListener('abort', () => {
					subscribers.delete(receive);
					resolve();
				});
			})
	};
});

declare module 'vitest/browser' {
	interface BrowserCommands {
		setColorScheme: (colorScheme: 'dark' | 'light') => Promise<void>;
	}
}

afterEach(async () => {
	await page.viewport(1280, 800);
});

beforeEach(() => {
	announcedDemos.clear();
	lessonEntries.clear();
	lessonRewinds.clear();
	lessonKinds.clear();
	clientModeMock.mockReturnValue('sidecar');
	gotoCalls.mockClear();
	renameRequests
		.mockReset()
		.mockImplementation(async (id: string, title: string) => ({ id, title }));
	settingsOverlay.close();
	sidePanelNotices.messages = [];
	sidePanelNotices.request = null;
	forgetDemoNotices('code-other');
	compactMode.set(false);
	lessonDemoPlacement.set('conversation');
	sessionStorage.clear();
	returnPath.reset();
	sessionRequests.mockClear();
	itemRequests.mockClear();
	sessionFilesRequests.mockClear();
	navigated.clear();
	localStorage.clear();
	document.cookie = 'sidebar_state=; path=/; max-age=0';
});

test('new_session_opens_chat_and_its_menu_offers_every_kind', async () => {
	const screen = await render(Lesson);
	await expect
		.element(screen.getByRole('link', { name: 'New session', exact: true }))
		.toHaveAttribute('href', '/session/new?mode=chat');
	await screen.getByRole('button', { name: 'Choose session type' }).click();
	const kinds = {
		Teaching: '/session/new',
		Practice: '/session/new?mode=practice',
		Chat: '/session/new?mode=chat',
		Code: '/session/new?mode=code'
	};
	for (const [name, href] of Object.entries(kinds))
		await expect
			.element(screen.getByRole('menuitem', { name, exact: true }))
			.toHaveAttribute('href', href);
	await expect.element(screen.getByRole('heading', { name: 'New session' })).toBeVisible();
});

test('navigating_to_another_lesson_leaves_the_phone_panel_screen', async () => {
	await page.viewport(360, 780);
	const screen = await render(Lesson, { page: SessionThreadPage });
	await screen.getByRole('button', { name: 'Plan', exact: true }).click();
	await expect.element(screen.getByTestId('phone-tab-screen')).toBeVisible();
	const go = (from: string, to: string) =>
		navigated.forEach((callback) =>
			callback({
				from: { url: new URL(from, location.href) },
				to: { url: new URL(to, location.href) }
			})
		);
	go('/session/one', '/session/one');
	await expect.element(screen.getByTestId('phone-tab-screen')).toBeVisible();
	go('/session/one', '/session/two');
	await expect.element(screen.getByTestId('phone-tab-screen')).not.toBeInTheDocument();
	await screen.getByRole('button', { name: 'Jobs', exact: true }).click();
	go('/session/two', '/session/new');
	await expect.element(screen.getByTestId('phone-tab-screen')).not.toBeInTheDocument();
});

test('a_session_event_reads_one_sidebar_row_and_other_events_read_none', async () => {
	await render(Lesson);
	await expect.poll(() => sessionRequests.mock.calls.length).toBeGreaterThan(0);
	await new Promise((resolve) => setTimeout(resolve, 50));
	const fullReads = sessionRequests.mock.calls.length;

	for (const receive of subscribers) receive({ type: 'sync-status-changed', session_id: '' });
	expect(sessionRequests).toHaveBeenCalledTimes(fullReads);
	expect(itemRequests).not.toHaveBeenCalled();

	for (const receive of subscribers) receive({ type: 'chats-changed', session_id: 'one' });
	await expect.poll(() => itemRequests.mock.calls.length).toBe(1);
	expect(itemRequests).toHaveBeenCalledWith('one', expect.any(AbortSignal));
	expect(sessionRequests).toHaveBeenCalledTimes(fullReads);
});

test('root_shows_new_session_screen', async () => {
	const screen = await render(Lesson, { page: Root });
	await expect.element(screen.getByRole('heading', { name: 'New session' })).toBeVisible();
	await expect
		.element(
			screen.getByText(
				'Start with a topic. Your tutor will ask what you already know, then build a lesson.'
			)
		)
		.toBeVisible();
});

test('right_panel_starts_closed', async () => {
	const screen = await render(Lesson, { page: SessionThreadPage });
	await expect
		.element(screen.getByRole('button', { name: 'Toggle right panel' }))
		.toHaveAttribute('aria-expanded', 'false');
	await expect.element(screen.getByRole('complementary')).not.toBeInTheDocument();
});

test('switching_and_closing_a_panel_tab_schedule_a_memory_cleanup', async () => {
	const screen = await render(Lesson, { page: SessionThreadPage });
	const toggle = screen.getByRole('button', { name: 'Toggle right panel' });
	await toggle.click();
	await expect.element(screen.getByRole('tab', { name: 'Plan' })).toBeVisible();
	for (const change of [
		() => screen.getByRole('tab', { name: 'Jobs' }).click(),
		() => toggle.click()
	]) {
		vi.mocked(scheduleCleanup).mockClear();
		await change();
		await expect.poll(() => vi.mocked(scheduleCleanup).mock.calls.length).toBeGreaterThan(0);
	}
});

/** Paneforge saves the layout 100 ms after the last drag or key; true once the save caught up. */
function savedLayoutMatchesPanel(panel: HTMLElement): boolean {
	const saved = JSON.parse(localStorage.getItem('paneforge:verstehen-lesson') ?? '{}');
	const layout = Object.values<{ layout: number[] }>(saved).find(
		(value) => value.layout.length === 2
	);
	const live = (panel.getBoundingClientRect().width / panel.parentElement!.clientWidth) * 100;
	return !!layout && layout.layout[1]! > 25 && Math.abs(layout.layout[1]! - live) < 1.5;
}

test('right_panel_open_state_and_width_are_remembered', async () => {
	let screen = await render(Lesson, { page: SessionThreadPage });
	await screen.getByRole('button', { name: 'Toggle right panel' }).click();
	await expect.element(screen.getByRole('tab', { name: 'Plan' })).toBeVisible();
	const panel = () => document.querySelector<HTMLElement>('[data-pane-id="right-panel"]')!;
	await expect.poll(() => panel()?.getBoundingClientRect().width).toBeGreaterThan(0);
	const initialWidth = panel().getBoundingClientRect().width;
	screen.getByRole('separator').element().focus();
	await userEvent.keyboard('{ArrowLeft}{ArrowLeft}{ArrowLeft}');
	await expect.poll(() => panel().getBoundingClientRect().width).toBeGreaterThan(initialWidth);
	const resizedWidth = panel().getBoundingClientRect().width;
	await expect.poll(() => savedLayoutMatchesPanel(panel())).toBe(true);
	await screen.unmount();
	screen = await render(Lesson, { page: Root });
	await expect.element(screen.getByRole('heading', { name: 'New session' })).toBeVisible();
	await expect
		.element(screen.getByRole('button', { name: 'Toggle right panel' }))
		.not.toBeInTheDocument();
	await expect.element(screen.getByRole('complementary')).not.toBeInTheDocument();
	await screen.unmount();
	screen = await render(Lesson, { page: SessionThreadPage });
	await expect
		.element(screen.getByRole('button', { name: 'Toggle right panel' }))
		.toHaveAttribute('aria-expanded', 'true');
	await expect
		.poll(() => Math.abs(panel().getBoundingClientRect().width - resizedWidth))
		.toBeLessThan(2);
	await screen.getByRole('button', { name: 'Toggle right panel' }).click();
	await screen.unmount();
	screen = await render(Lesson, { page: SessionThreadPage });
	await expect
		.element(screen.getByRole('button', { name: 'Toggle right panel' }))
		.toHaveAttribute('aria-expanded', 'false');
	await screen.getByRole('button', { name: 'Toggle right panel' }).click();
	await expect
		.poll(() => Math.abs(panel().getBoundingClientRect().width - resizedWidth))
		.toBeLessThan(2);
});

test('sidebar_toggles_with_ctrl_b', async () => {
	let screen = await render(Lesson);
	await expect
		.poll(
			() =>
				document.querySelectorAll('[data-slot="sidebar-header"] [data-slot="sidebar-trigger"]')
					.length
		)
		.toBe(1);
	await expect
		.poll(() => document.querySelectorAll('main header [data-slot="sidebar-trigger"]').length)
		.toBe(0);
	await expect
		.poll(
			() =>
				document.querySelectorAll('[data-slot="sidebar-footer"] [data-testid="sidebar-graph"]')
					.length
		)
		.toBe(1);
	await userEvent.keyboard('{Control>}b{/Control}');
	await expect
		.poll(() => document.querySelector('[data-slot="sidebar"]')?.getAttribute('data-state'))
		.toBe('collapsed');
	await expect
		.poll(() => document.querySelectorAll('main header [data-slot="sidebar-trigger"]').length)
		.toBe(1);
	await screen.unmount();
	screen = await render(Lesson);
	await expect
		.poll(() => document.querySelector('[data-slot="sidebar"]')?.getAttribute('data-state'))
		.toBe('collapsed');
	await screen.getByRole('button', { name: 'Toggle Sidebar' }).click();
	await expect
		.poll(() => document.querySelector('[data-slot="sidebar"]')?.getAttribute('data-state'))
		.toBe('expanded');
});

test('ctrl_j_opens_the_side_chat_on_the_current_thread_and_a_second_press_closes_the_panel', async () => {
	const screen = await render(Lesson, { page: SessionThreadPage });
	await expect.element(screen.getByText('Slope is rise over run.')).toBeVisible();
	await userEvent.keyboard('{Control>}j{/Control}');
	await expect
		.element(screen.getByRole('tab', { name: 'Side chat' }))
		.toHaveAttribute('aria-selected', 'true');
	await expect.element(screen.getByRole('textbox', { name: 'Side question' })).toHaveFocus();
	await userEvent.keyboard('{Control>}j{/Control}');
	await expect
		.element(screen.getByRole('button', { name: 'Toggle right panel' }))
		.toHaveAttribute('aria-expanded', 'false');
	await expect.element(screen.getByRole('tab', { name: 'Side chat' })).not.toBeInTheDocument();
});

test('theme_defaults_to_dark', async () => {
	await server.commands.setColorScheme('light');
	const source = new DOMParser().parseFromString(appHtml, 'text/html');
	const script = document.createElement('script');
	script.textContent = source.querySelector('script')!.textContent;
	document.head.append(script);
	script.remove();
	expect(document.documentElement.classList.contains('dark')).toBe(true);
	expect(localStorage.getItem('mode-watcher-mode')).toBe('dark');
	const { ModeWatcher } = await import('mode-watcher');
	await render(ModeWatcher, { defaultMode: 'dark' });
	await expect.poll(() => document.documentElement.classList.contains('dark')).toBe(true);
});

test('theme_choice_is_remembered', async () => {
	const { default: Settings } = await import('#lib/components/settings.svelte');
	const { ModeWatcher } = await import('mode-watcher');
	const watcher = await render(ModeWatcher, { defaultMode: 'dark' });
	let screen = await render(Settings);
	await screen.getByRole('button', { name: 'Light', exact: true }).click();
	await expect.poll(() => document.documentElement.classList.contains('dark')).toBe(false);
	await expect.poll(() => localStorage.getItem('mode-watcher-mode')).toBe('light');
	await screen.unmount();
	await watcher.unmount();
	await render(ModeWatcher, { defaultMode: 'dark' });
	screen = await render(Settings);
	await expect
		.element(screen.getByRole('button', { name: 'Light', exact: true }))
		.toHaveAttribute('aria-pressed', 'true');
	await expect.poll(() => document.documentElement.classList.contains('dark')).toBe(false);
});

test('adapt_question_layout_switch_defaults_on_and_is_remembered_per_device', async () => {
	const { default: Settings } = await import('#lib/components/settings.svelte');
	const { adaptiveQuestionLayout } = await import('#lib/layout/adaptive-question-layout.svelte.js');
	adaptiveQuestionLayout.set(true);
	const screen = await render(Settings);
	const toggle = screen.getByRole('switch', { name: 'Adapt question layout' });
	await expect.element(toggle).toBeChecked();
	await toggle.click();
	await expect.element(toggle).not.toBeChecked();
	expect(adaptiveQuestionLayout.enabled).toBe(false);
	expect(localStorage.getItem('verstehen-adaptive-question-layout')).toBe('off');
	await toggle.click();
	expect(adaptiveQuestionLayout.enabled).toBe(true);
	expect(localStorage.getItem('verstehen-adaptive-question-layout')).toBeNull();
});

test('system_theme_follows_os', async () => {
	const { default: Settings } = await import('#lib/components/settings.svelte');
	const { ModeWatcher } = await import('mode-watcher');
	await render(ModeWatcher, { defaultMode: 'dark' });
	const screen = await render(Settings);
	await screen.getByRole('button', { name: 'System', exact: true }).click();
	await server.commands.setColorScheme('light');
	await expect.poll(() => document.documentElement.classList.contains('dark')).toBe(false);
	await server.commands.setColorScheme('dark');
	await expect.poll(() => document.documentElement.classList.contains('dark')).toBe(true);
});

test('settings_shows_models_and_accounts', async () => {
	const { default: Settings } = await import('#lib/components/settings.svelte');
	const screen = await render(Settings);
	for (const name of ['Models', 'Accounts']) {
		await screen.getByRole('button', { name, exact: true }).click();
		await expect.element(screen.getByRole('heading', { name })).toBeVisible();
		await expect
			.element(screen.getByText(name === 'Models' ? 'Main' : 'Claude Code', { exact: true }))
			.toBeVisible();
	}
	await expect
		.element(page.getByRole('button', { name: 'Toggle right panel' }))
		.not.toBeInTheDocument();
	await expect.element(screen.getByRole('link', { name: 'Back' })).toHaveAttribute('href', '/');
});

test('desktop_settings_opens_as_overlay_without_navigation_and_closes_on_escape', async () => {
	await render(Lesson, { page: SessionThreadPage });
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();

	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	const dialog = page.getByTestId('settings-dialog');
	await expect.element(dialog).toBeVisible();
	expect(gotoCalls).not.toHaveBeenCalled();

	await dialog.getByRole('button', { name: 'Models', exact: true }).click();
	await expect.element(dialog.getByRole('heading', { name: 'Models', exact: true })).toBeVisible();
	expect(gotoCalls).not.toHaveBeenCalled();

	await userEvent.keyboard('{Escape}');
	await expect.element(dialog).not.toBeInTheDocument();
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();
});

test('desktop_session_header_owns_single_title_and_phase_badge', async () => {
	await render(Lesson, { page: SessionThreadPage });
	const header = page.getByTestId('session-header');
	await expect.element(header.getByRole('button', { name: 'Algebra', exact: true })).toBeVisible();
	await expect.element(header.getByTestId('phase-chip')).toBeVisible();
	await expect
		.poll(() => page.getByRole('button', { name: 'Algebra', exact: true }).elements().length)
		.toBe(1);
});

test('phone_session_shows_single_title_in_top_bar', async () => {
	await page.viewport(360, 780);
	await render(Lesson, { page: SessionThreadPage });
	await expect
		.element(
			page.getByTestId('phone-heading').getByRole('button', { name: 'Algebra', exact: true })
		)
		.toBeVisible();
	await expect
		.poll(() => page.getByRole('button', { name: 'Algebra', exact: true }).elements().length)
		.toBe(1);
});

test('delayed_rename_does_not_overwrite_next_sessions_header_title', async () => {
	const deferred = Promise.withResolvers<{ id: string; title: string }>();
	renameRequests.mockImplementationOnce(() => deferred.promise);

	const screen = await render(Lesson, { sessionId: 'one' });
	const header = page.getByTestId('session-header');
	await header.getByRole('button', { name: 'Algebra', exact: true }).click();
	const input = header.getByRole('textbox');
	await input.fill('Calculus');
	await userEvent.keyboard('{Enter}');
	expect(renameRequests).toHaveBeenCalledWith('one', 'Calculus');

	await screen.rerender({ sessionId: 'two' });
	await expect.element(header.getByRole('button', { name: 'Geometry', exact: true })).toBeVisible();

	deferred.resolve({ id: 'one', title: 'Calculus' });
	await deferred.promise;
	await tick();
	await expect.element(header.getByRole('button', { name: 'Geometry', exact: true })).toBeVisible();
	await expect
		.element(header.getByRole('button', { name: 'Calculus', exact: true }))
		.not.toBeInTheDocument();
});

test('settings_dialog_closes_on_escape_when_opened_above_an_existing_dialog', async () => {
	const underlying = document.createElement('div');
	underlying.setAttribute('data-slot', 'dialog-content');
	underlying.setAttribute('data-state', 'open');
	document.body.append(underlying);
	try {
		await render(Lesson, { page: SessionThreadPage });
		settingsOverlay.show('plugins');
		const dialog = page.getByTestId('settings-dialog');
		await expect.element(dialog).toBeVisible();

		await userEvent.keyboard('{Escape}');
		await expect.element(dialog).not.toBeInTheDocument();
	} finally {
		underlying.remove();
	}
});

test('code_session_shows_files_and_notes_and_ignores_ctrl_j', async () => {
	await render(Lesson, { sessionId: 'code-local' });
	const toggle = page.getByRole('button', { name: 'Toggle right panel' });
	await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');

	await userEvent.keyboard('{Control>}j{/Control}');
	await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');

	await toggle.click();
	await expect.element(toggle).toHaveAttribute('aria-expanded', 'true');
	const panel = page.getByRole('complementary', { name: 'Files' });
	await expect.element(panel).toBeVisible();
	await expect.element(panel.getByRole('tab', { name: 'Files', exact: true })).toBeVisible();
	await expect.element(panel.getByRole('tab', { name: 'Notes', exact: true })).toBeVisible();
	for (const label of ['Plan', 'Jobs', 'Side chat', 'Activity'])
		await expect
			.element(panel.getByRole('tab', { name: label, exact: true }))
			.not.toBeInTheDocument();
	await expect
		.element(panel.getByText('Attach a folder or file to read it here beside your terminals.'))
		.toBeVisible();
});

test('non_local_code_session_hides_the_files_panel_and_toggle', async () => {
	localStorage.setItem('verstehen-right-panel-open', 'true');
	await render(Lesson, { sessionId: 'code-remote' });
	await expect.element(page.getByText(/Open on the laptop/)).toBeVisible();
	expect(sessionFilesRequests).not.toHaveBeenCalled();
	await expect
		.element(page.getByRole('button', { name: 'Toggle right panel' }))
		.not.toBeInTheDocument();
	await expect.element(page.getByRole('complementary')).not.toBeInTheDocument();
});

test('moving_a_right_panel_tab_to_main_pairs_it_with_a_companion_and_swaps_cleanly', async () => {
	await render(Lesson, { page: SessionThreadPage });
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();

	await page.getByRole('button', { name: 'Open Files', exact: true }).click();
	const panel = page.getByRole('complementary', { name: 'Session tools' });
	await expect
		.element(panel.getByRole('tab', { name: 'Files' }))
		.toHaveAttribute('aria-selected', 'true');

	await panel.getByTestId('move-to-main').click();
	const mainScreen = page.getByTestId('main-tab-screen');
	await expect.element(mainScreen).toBeVisible();
	await expect.element(page.getByTestId('main-tab-badge')).toHaveTextContent('Files');
	await expect.element(page.getByTestId('main-return-lesson')).toHaveTextContent('Lesson');
	await expect.element(mainScreen.getByTestId('files-empty')).toBeVisible();
	await expect.element(panel.getByRole('tab', { name: 'Files' })).not.toBeInTheDocument();
	await expect
		.element(panel.getByRole('tab', { name: 'Notes' }))
		.toHaveAttribute('aria-selected', 'true');

	// Swapping Side chat into main returns Files to the right panel.
	await panel.getByRole('tab', { name: 'Side chat' }).click();
	await panel.getByTestId('move-to-main').click();
	await expect.element(page.getByTestId('main-tab-badge')).toHaveTextContent('Side chat');
	await expect
		.element(panel.getByRole('tab', { name: 'Files' }))
		.toHaveAttribute('aria-selected', 'true');
	await expect.element(panel.getByRole('tab', { name: 'Side chat' })).not.toBeInTheDocument();

	// Ctrl+J when Side chat is in main returns to the lesson.
	await userEvent.keyboard('{Control>}j{/Control}');
	await expect.element(page.getByTestId('main-tab-screen')).not.toBeInTheDocument();
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();
	await expect.element(panel.getByRole('tab', { name: 'Side chat' })).toBeVisible();
});

test('returning_to_lesson_or_navigating_resets_main_tab_and_keeps_full_width_when_panel_closes', async () => {
	await render(Lesson, { page: SessionThreadPage });

	await page.getByRole('button', { name: 'Open Files', exact: true }).click();
	const panel = page.getByRole('complementary', { name: 'Session tools' });
	await panel.getByTestId('move-to-main').click();

	// Closing the right panel leaves Files full-width in the main pane and hides Open Files from header shortcuts.
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await expect.element(panel).not.toBeInTheDocument();
	await expect.element(page.getByTestId('main-tab-screen')).toBeVisible();
	await expect
		.element(page.getByRole('button', { name: 'Open Files', exact: true }))
		.not.toBeInTheDocument();
	await expect.element(page.getByRole('button', { name: 'Open Notes', exact: true })).toBeVisible();

	// Ctrl+J opens Side chat in the right panel beside Files in main.
	await userEvent.keyboard('{Control>}j{/Control}');
	await expect.element(panel).toBeVisible();
	await expect
		.element(panel.getByRole('tab', { name: 'Side chat' }))
		.toHaveAttribute('aria-selected', 'true');
	await expect.element(page.getByTestId('main-tab-badge')).toHaveTextContent('Files');

	// Navigating to another session returns the main pane to the lesson.
	for (const callback of navigated)
		callback({
			from: { url: new URL('http://localhost/session/one') },
			to: { url: new URL('http://localhost/session/two') }
		});
	await tick();
	await expect.element(page.getByTestId('main-tab-screen')).not.toBeInTheDocument();
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();
});

test('hidden_lesson_does_not_intercept_question_shortcuts_or_escape_while_tool_is_in_main', async () => {
	await render(Lesson, { page: SessionThreadPage, sessionId: 'with-question' });
	const optionTwo = page.getByRole('radio', { name: /^[A-Z]\. Two$/ });
	const optionThree = page.getByRole('radio', { name: /^[A-Z]\. Three$/ });
	await expect.element(optionTwo).toBeVisible();
	await expect.element(optionTwo).toHaveAttribute('aria-checked', 'false');
	await expect.element(optionThree).toHaveAttribute('aria-checked', 'false');

	await page.getByRole('button', { name: 'Open Files', exact: true }).click();
	const panel = page.getByRole('complementary', { name: 'Session tools' });
	await panel.getByTestId('move-to-main').click();
	await expect.element(page.getByTestId('main-tab-screen')).toBeVisible();

	// Tab, ArrowDown, Space, Enter, Ctrl+K, and Escape must not affect the hidden question or open menus/dialogs.
	await userEvent.keyboard('{Tab}{ArrowDown} {Enter}{Control>}k{/Control}{Escape}');
	await expect.element(page.getByText('Dismiss this question?')).not.toBeInTheDocument();
	await expect.element(page.getByRole('group', { name: 'Model menu' })).not.toBeInTheDocument();

	// Returning to Lesson leaves the question untouched and restores shortcuts.
	await page.getByTestId('main-return-lesson').click();
	await expect.element(optionTwo).toBeVisible();
	await expect.element(optionTwo).toHaveAttribute('aria-checked', 'false');
	await expect.element(optionThree).toHaveAttribute('aria-checked', 'false');
	await userEvent.keyboard('{Escape}');
	await expect.element(page.getByText('Dismiss this question?')).toBeVisible();
});

test('phone_side_chat_is_not_covered_by_the_lesson_composer_or_question_dock', async () => {
	await page.viewport(360, 780);
	for (const sessionId of ['one', 'with-question']) {
		const screen = await render(Lesson, { page: SessionThreadPage, sessionId });
		if (sessionId === 'with-question')
			await expect.element(page.getByTestId('question-dock')).toBeVisible();
		else await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();

		await page.getByRole('button', { name: 'Side chat', exact: true }).click();
		const phoneScreen = page.getByTestId('phone-tab-screen');
		const input = page.getByTestId('side-thread-input');
		await expect.element(phoneScreen).toBeVisible();
		await expect.element(input).toBeVisible();

		const box = input.element().getBoundingClientRect();
		const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
		expect(phoneScreen.element().contains(hit)).toBe(true);
		await input.click();
		await expect.element(input).toHaveFocus();

		await page.getByTestId('phone-lesson').click();
		await expect.element(phoneScreen).not.toBeInTheDocument();
		await screen.unmount();
	}
});

test('tablet_drawer_keeps_toggle_sidebar_available_regardless_of_desktop_cookie', async () => {
	await page.viewport(800, 1280);
	for (const cookieValue of ['true', 'false'] as const) {
		document.cookie = `sidebar_state=${cookieValue}; path=/`;
		const screen = await render(Lesson);
		const headerTrigger = () =>
			document.querySelector<HTMLElement>('main header [data-slot="sidebar-trigger"]');
		await expect.poll(() => headerTrigger() !== null).toBe(true);
		expect(headerTrigger()!.hasAttribute('aria-expanded')).toBe(false);

		headerTrigger()!.click();
		await expect
			.poll(() =>
				document.querySelector('[data-slot="sidebar"][data-mobile="true"][data-state="open"]')
			)
			.not.toBeNull();
		const drawerTrigger = () =>
			document.querySelector<HTMLElement>(
				'[data-slot="sidebar"][data-mobile="true"] [data-slot="sidebar-header"] [data-slot="sidebar-trigger"]'
			);
		await expect.poll(() => drawerTrigger() !== null).toBe(true);
		expect(drawerTrigger()!.hasAttribute('aria-expanded')).toBe(false);

		drawerTrigger()!.click();
		await expect
			.poll(() =>
				document.querySelector('[data-slot="sidebar"][data-mobile="true"][data-state="open"]')
			)
			.toBeNull();
		await screen.unmount();
	}
});

/** The area under the top bar: the bar's column ends with it. */
const contentArea = () =>
	document.querySelector('[data-testid="top-bar"]')!.parentElement!.parentElement!.parentElement!
		.parentElement!.lastElementChild!;
const barBox = () => page.getByTestId('top-bar').first().element().getBoundingClientRect();

/** Moves the pointer to a point of the window, with or without a button held. */
function pointerAt(y: number, buttons = 0) {
	window.dispatchEvent(
		new PointerEvent('pointermove', { clientX: 600, clientY: y, buttons, bubbles: true })
	);
}

test('the_top_bar_is_36px_on_desktop_and_48px_on_a_phone', async () => {
	await render(Lesson, { page: SessionThreadPage });
	await expect.poll(() => barBox().height).toBe(36);
	await page.viewport(360, 780);
	await expect.poll(() => barBox().height).toBe(48);
});

test('a_hidden_top_bar_gives_the_content_its_height_and_revealing_it_resizes_nothing', async () => {
	compactMode.set(true);
	await render(Lesson, { page: SessionThreadPage });
	const header = page.getByTestId('top-bar').first();
	const column = contentArea().parentElement!;
	await expect.poll(() => barBox().bottom).toBeLessThanOrEqual(0);
	expect(contentArea().getBoundingClientRect().top).toBe(0);
	const before = contentArea().getBoundingClientRect().toJSON();

	pointerAt(1);
	await expect.element(header).not.toHaveAttribute('data-hidden');
	await expect.poll(() => barBox().top).toBe(0);
	expect(contentArea().getBoundingClientRect().toJSON()).toEqual(before);
	expect(column.getBoundingClientRect().height).toBe(before.height);

	pointerAt(400);
	await expect.element(header).toHaveAttribute('data-hidden');
	expect(contentArea().getBoundingClientRect().toJSON()).toEqual(before);
});

test('hidden_top_bar_controls_stay_reachable_by_keyboard', async () => {
	compactMode.set(true);
	await render(Lesson, { page: SessionThreadPage });
	const header = page.getByTestId('top-bar').first();
	await expect.element(header).toHaveAttribute('data-hidden');
	await userEvent.tab();
	for (let step = 0; step < 12 && !header.element().contains(document.activeElement); step++)
		await userEvent.tab();
	expect(header.element().contains(document.activeElement)).toBe(true);
	await expect.element(header).not.toHaveAttribute('data-hidden');
	expect(contentArea().getBoundingClientRect().top).toBe(0);
});

test('the_pin_button_shows_only_in_compact_mode_and_turns_it_off', async () => {
	const { default: Settings } = await import('#lib/components/settings.svelte');
	await render(Lesson, { page: SessionThreadPage });
	const header = page.getByTestId('top-bar').first();
	const pin = page.getByTestId('top-bar-pin');
	await expect.element(header).toBeVisible();
	await expect.element(pin).not.toBeInTheDocument();

	const screen = await render(Settings);
	const hide = screen.getByRole('switch', { name: 'Compact mode' });
	await hide.click();
	expect(localStorage.getItem('verstehen-top-bar-auto-hide')).toBe('on');
	await expect.element(header).toHaveAttribute('data-hidden');
	await expect.element(pin).toBeInTheDocument();

	(pin.element() as HTMLElement).click();
	expect(compactMode.on).toBe(false);
	expect(localStorage.getItem('verstehen-top-bar-auto-hide')).toBeNull();
	await expect.element(hide).not.toBeChecked();
	await expect.element(header).not.toHaveAttribute('data-hidden');
	await expect.element(pin).not.toBeInTheDocument();
});

test('compact_mode_is_offered_only_on_the_desktop_tier', async () => {
	const { default: Settings } = await import('#lib/components/settings.svelte');
	await page.viewport(900, 800);
	const screen = await render(Settings);
	await expect.element(screen.getByRole('switch', { name: 'Adapt question layout' })).toBeVisible();
	await expect
		.element(screen.getByRole('switch', { name: 'Compact mode' }))
		.not.toBeInTheDocument();
});

test('a_revealed_bar_floats_below_a_notice_and_nothing_moves', async () => {
	compactMode.set(true);
	plugins.actionFailure = { plugin: 'Hello', action: 'Greet', message: 'broke' };
	try {
		await render(Lesson, { page: SessionThreadPage });
		const notice = page.getByTestId('plugin-action-failure');
		const header = page.getByTestId('top-bar').first();
		await expect.element(notice).toBeVisible();
		const noticeBox = () => notice.element().getBoundingClientRect().toJSON();
		const before = { notice: noticeBox(), content: contentArea().getBoundingClientRect().toJSON() };
		expect(before.notice.top).toBe(0);

		pointerAt(1);
		await expect.element(header).not.toHaveAttribute('data-hidden');
		await expect.poll(() => barBox().top).toBe(before.notice.bottom);
		expect(noticeBox()).toEqual(before.notice);
		expect(contentArea().getBoundingClientRect().toJSON()).toEqual(before.content);
		expect(document.elementFromPoint(600, 5)).toBe(notice.element());
		expect(document.elementFromPoint(600, barBox().top + 5)?.closest('header')).toBe(
			header.element()
		);

		pointerAt(600);
		await expect.element(header).toHaveAttribute('data-hidden');
		expect(noticeBox()).toEqual(before.notice);

		// While it slides, the bar is clipped to the space below the notice.
		pointerAt(1);
		const covered: Element[] = [];
		const stop = performance.now() + 450;
		while (performance.now() < stop) {
			covered.push(document.elementFromPoint(600, before.notice.bottom - 4)!);
			await new Promise((resolve) => requestAnimationFrame(resolve));
		}
		expect(covered.length).toBeGreaterThan(10);
		expect(covered.every((element) => notice.element().contains(element))).toBe(true);
	} finally {
		plugins.actionFailure = null;
	}
});

test('the_revealed_bar_stays_above_a_full_width_overlay_and_below_dialogs', async () => {
	compactMode.set(true);
	await render(Lesson, { page: TopBarOverlayPage });
	const header = page.getByTestId('top-bar').first();
	expect(document.elementFromPoint(600, 200)).toBe(page.getByTestId('overlay-40').element());
	pointerAt(1);
	await expect.element(header).not.toHaveAttribute('data-hidden');
	await expect.poll(() => barBox().top).toBe(0);
	expect(document.elementFromPoint(600, 10)?.closest('header')).toBe(header.element());
	const dialog = document.body.appendChild(document.createElement('div'));
	dialog.style.cssText = 'position:fixed;inset:0;z-index:50';
	expect(document.elementFromPoint(600, 10)).toBe(dialog);
	dialog.remove();
});

test('the_top_edge_never_swallows_pointer_events_meant_for_the_content', async () => {
	compactMode.set(true);
	await render(Lesson, { page: TopBarEdgePage });
	const header = page.getByTestId('top-bar').first();
	const button = page.getByTestId('edge-button').element();
	expect(document.querySelector('[data-testid="top-bar-edge"]')).toBeNull();
	expect(document.elementFromPoint(600, 0)).toBe(button);
	expect(document.elementFromPoint(600, 1)).toBe(button);

	pointerAt(1, 1);
	await new Promise((resolve) => setTimeout(resolve, 500));
	await expect.element(header).toHaveAttribute('data-hidden');
	pointerAt(1);
	await expect.element(header).not.toHaveAttribute('data-hidden');
	await expect
		.poll(() => document.elementFromPoint(600, 1)?.closest('header'))
		.toBe(header.element());
});

const selectOnTopEdge = async (left: number) => {
	const text = page.getByTestId('selectable').element() as HTMLElement;
	text.style.left = `${left}px`;
	const range = document.createRange();
	range.selectNodeContents(text.firstChild!);
	window.getSelection()!.removeAllRanges();
	window.getSelection()!.addRange(range);
	document.dispatchEvent(new Event('selectionchange'));
	const toolbar = page.getByTestId('selection-toolbar');
	await expect.element(toolbar).toBeVisible();
	return toolbar.element() as HTMLElement;
};

test.each([
	['lesson', false],
	['panel', true]
])('the_selection_toolbar_stays_above_a_revealed_bar_in_the_%s', async (_, inPanel) => {
	const screen = await render(Lesson, {
		page: inPanel ? SessionThreadPage : TopBarSelectionPage
	});
	if (inPanel) {
		await screen.getByRole('button', { name: 'Toggle right panel' }).click();
		const host = document.body.appendChild(document.createElement('div'));
		const selection = mount(TopBarSelectionPage, { target: host });
		onTestFinished(() => {
			void unmount(selection);
			host.remove();
		});
	}
	compactMode.set(true);
	const bars = page.getByTestId('top-bar');
	const owner = inPanel ? bars.nth(1) : bars.first();
	const column = owner
		.element()
		.parentElement!.parentElement!.parentElement!.getBoundingClientRect().left;
	const toolbar = await selectOnTopEdge(inPanel ? column + 16 : 16);
	expect(toolbar.parentElement).toBe(document.body);

	pointerAt(1);
	await expect.element(owner).not.toHaveAttribute('data-hidden');
	const box = toolbar.getBoundingClientRect();
	expect(box.top).toBeLessThan(36);
	expect(document.elementFromPoint(box.left + 8, box.top + 2)?.closest('[role=toolbar]')).toBe(
		toolbar
	);

	document.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
	await expect.element(page.getByTestId('selection-toolbar')).not.toBeInTheDocument();
	window.getSelection()!.removeAllRanges();
});

test('the_top_edge_of_a_frame_reveals_the_bar_with_a_strip_of_the_hosts_own', async () => {
	compactMode.set(true);
	await render(Lesson, { page: TopBarFramePage });
	const header = page.getByTestId('top-bar').first();
	const strip = page.getByTestId('top-bar-frame-edge');
	await expect.element(strip).not.toBeInTheDocument();

	await userEvent.hover(page.getByTestId('frame'));
	await expect.element(strip).toBeInTheDocument();
	const box = strip.element().getBoundingClientRect();
	expect(box.height).toBe(EDGE_PX);
	expect(box.width).toBe(page.getByTestId('frame').element().getBoundingClientRect().width);
	await expect.element(header).toHaveAttribute('data-hidden');

	await userEvent.hover(strip);
	await expect.element(header).not.toHaveAttribute('data-hidden');
	await userEvent.hover(document.body);
	await expect.element(header).toHaveAttribute('data-hidden');
	await expect.element(strip).not.toBeInTheDocument();
});

test('a_frame_scrolled_up_to_the_edge_under_a_still_pointer_gets_the_strip', async () => {
	compactMode.set(true);
	await render(Lesson, { page: TopBarScrolledFramePage });
	const header = page.getByTestId('top-bar').first();
	const strip = page.getByTestId('top-bar-frame-edge');
	const frame = page.getByTestId('frame');
	(frame.element().previousElementSibling as HTMLElement).style.height = '100px';
	frame.element().style.height = '300px';
	expect(frame.element().getBoundingClientRect().top).toBeGreaterThan(EDGE_PX);

	await userEvent.hover(frame);
	await expect.element(strip).not.toBeInTheDocument();
	const at = frame.element().getBoundingClientRect();
	// The test page sits inside the runner's frame, and the browser wants top-level coordinates.
	const runner = window.frameElement!.getBoundingClientRect();
	const scale = runner.width / window.innerWidth;
	const point = {
		x: runner.left + (at.left + at.width / 2) * scale,
		y: runner.top + (at.top + 50) * scale
	};
	const wheel = (deltaY: number) =>
		cdp().send('Input.dispatchMouseEvent', { type: 'mouseWheel', ...point, deltaX: 0, deltaY });
	await wheel(frame.element().getBoundingClientRect().top * scale);
	await expect.element(strip).toBeInTheDocument();
	expect(strip.element().getBoundingClientRect().top).toBe(0);

	await userEvent.hover(strip);
	await expect.element(header).not.toHaveAttribute('data-hidden');

	// Scrolled away again, the strip goes with the frame's edge.
	await userEvent.hover(document.body);
	await expect.element(header).toHaveAttribute('data-hidden');
	await userEvent.hover(frame);
	await wheel(-200);
	await expect.element(strip).not.toBeInTheDocument();
});

test('a_frame_resized_to_the_edge_under_a_still_pointer_gets_the_strip', async () => {
	compactMode.set(true);
	await render(Lesson, { page: TopBarScrolledFramePage });
	const strip = page.getByTestId('top-bar-frame-edge');
	const pane = page.getByTestId('frame-scroller').element() as HTMLElement;
	const fullHeight = pane.clientHeight;
	const resizePane = (height: number) => (pane.style.bottom = `${fullHeight - height}px`);

	// The frame starts 300 px above the pane's end: at 100 px here, then at the edge, under the pointer both times.
	resizePane(400);
	await userEvent.hover(page.getByTestId('frame'), { position: { x: 100, y: 40 } });
	await expect.element(strip).not.toBeInTheDocument();
	resizePane(300);
	await expect.element(strip).toBeInTheDocument();
});

const pressSideChatShortcut = () => userEvent.keyboard('{Control>}j{/Control}');

test('the_selection_toolbar_goes_when_side_chat_takes_over_a_phone_screen', async () => {
	await page.viewport(360, 780);
	await render(Lesson, { page: TopBarSelectionThreadPage });
	await selectOnTopEdge(16);
	await pressSideChatShortcut();
	await expect.element(page.getByTestId('phone-tab-screen')).toBeVisible();
	await expect.element(page.getByTestId('selection-toolbar')).not.toBeInTheDocument();

	// A selection made in the pane that is now inert offers nothing.
	const text = page.getByTestId('selectable').element();
	const range = document.createRange();
	range.selectNodeContents(text.firstChild!);
	window.getSelection()!.removeAllRanges();
	window.getSelection()!.addRange(range);
	document.dispatchEvent(new Event('selectionchange'));
	await new Promise((resolve) => setTimeout(resolve, 100));
	await expect.element(page.getByTestId('selection-toolbar')).not.toBeInTheDocument();
	window.getSelection()!.removeAllRanges();
});

test('the_selection_toolbar_goes_when_a_tool_moves_into_the_main_pane', async () => {
	const screen = await render(Lesson, { page: TopBarSelectionThreadPage });
	await screen.getByRole('button', { name: 'Toggle right panel' }).click();
	await selectOnTopEdge(16);
	const move = page.getByRole('button', { name: /^Move .* to main pane$/ });
	await expect.element(move).toBeVisible();
	(move.element() as HTMLElement).click();
	await expect.element(page.getByTestId('main-tab-screen')).toBeVisible();
	await expect.element(page.getByTestId('selection-toolbar')).not.toBeInTheDocument();
	window.getSelection()!.removeAllRanges();
});

async function failRename(header: Locator) {
	renameRequests.mockRejectedValueOnce(new Error('That title is already taken.'));
	pointerAt(1);
	await expect.element(header).not.toHaveAttribute('data-hidden');
	await header.getByRole('button', { name: 'Algebra', exact: true }).click();
	await header.getByRole('textbox').fill('Calculus');
	await userEvent.keyboard('{Enter}');
	await expect.element(page.getByRole('alert')).toHaveTextContent('That title is already taken.');
}

test('a_failed_rename_shows_its_whole_reason_under_even_a_very_narrow_bar', async () => {
	await render(Lesson, { sessionId: 'one' });
	compactMode.set(true);
	await tick();
	const header = page.getByTestId('top-bar').first();
	(header.element() as HTMLElement).style.width = '180px';
	const before = contentArea().getBoundingClientRect().toJSON();
	await failRename(header);

	const input = header.getByRole('textbox').element();
	const alert = page.getByRole('alert').element();
	const box = alert.getBoundingClientRect();
	expect(box.top).toBeGreaterThanOrEqual(input.getBoundingClientRect().bottom);
	expect(box.width).toBeGreaterThan(100);
	expect(document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)).toBe(alert);
	expect(contentArea().getBoundingClientRect().toJSON()).toEqual(before);
	expect(document.activeElement).not.toBe(alert);

	// The open field holds the bar until the title is fixed.
	await userEvent.hover(document.body);
	await new Promise((resolve) => setTimeout(resolve, 600));
	await expect.element(header).not.toHaveAttribute('data-hidden');
});

test.each([
	['a saved title', 'Calculus II'],
	['the unchanged title', 'Algebra'],
	['an empty title', '']
])('a_failed_rename_ended_by_%s_clears_its_reason_and_lets_the_bar_hide', async (_, title) => {
	await render(Lesson, { sessionId: 'one' });
	compactMode.set(true);
	const header = page.getByTestId('top-bar').first();
	await failRename(header);
	await header.getByRole('textbox').fill(title);
	await userEvent.keyboard('{Enter}');
	await expect.element(header.getByRole('textbox')).not.toBeInTheDocument();
	await expect.element(page.getByRole('alert')).not.toBeInTheDocument();
	await userEvent.hover(document.body);
	await expect.element(header).toHaveAttribute('data-hidden');
});

test('turning_compact_mode_off_stops_measuring_the_hovered_frame', async () => {
	compactMode.set(true);
	await render(Lesson, { page: TopBarScrolledFramePage });
	const frame = page.getByTestId('frame');
	await userEvent.hover(frame);
	const measured = vi.spyOn(frame.element(), 'getBoundingClientRect');
	document.dispatchEvent(new Event('scroll'));
	expect(measured).toHaveBeenCalled();
	compactMode.set(false);
	await tick();
	measured.mockClear();
	document.dispatchEvent(new Event('scroll'));
	expect(measured).not.toHaveBeenCalled();
});

test.each(['one', 'code-local'])(
	'nothing_in_a_hiding_bar_is_taller_than_the_bar_in_%s',
	async (sessionId) => {
		const screen = await render(Lesson, { sessionId });
		await screen.getByRole('button', { name: 'Toggle right panel' }).click();
		compactMode.set(true);
		pointerAt(1);
		const bars = page.getByTestId('top-bar');
		await expect.poll(() => bars.elements().length).toBe(2);
		await expect.element(bars.first()).not.toHaveAttribute('data-hidden');
		const tall: string[] = [];
		for (const bar of bars.elements()) {
			const frame = bar.getBoundingClientRect();
			for (const element of bar.querySelectorAll('*')) {
				const box = element.getBoundingClientRect();
				if (box.height > 0 && (box.top < frame.top - 0.5 || box.bottom > frame.bottom + 0.5))
					tall.push(
						`${element.tagName} ${element.getAttribute('data-testid') ?? ''} ${box.height}`
					);
			}
		}
		expect(tall).toEqual([]);
	}
);

const fakePlugin = {
	info: { id: 'fake' },
	revision: 0,
	actions: [
		{ id: 'text', name: 'Fake text action', run: () => {} },
		{ id: 'icon', name: 'Fake icon action', icon: '<svg viewBox="0 0 8 8"></svg>', run: () => {} }
	],
	placements: ['text', 'icon'].map((actionId) => ({
		id: `place-${actionId}`,
		actionId,
		location: 'top-bar',
		sessions: ['teaching', 'practice', 'chat']
	}))
};

test('plugin_actions_in_a_compact_bar_leave_room_for_their_focus_ring', async () => {
	plugins.runtimes.set('fake', fakePlugin as never);
	onTestFinished(() => void plugins.runtimes.delete('fake'));
	await render(PluginActions, {
		surface: { kind: 'session', sessionId: 'one', sessionKind: 'chat' }
	});
	const heights = ['place-text', 'place-icon'].map(
		(id) => page.getByTestId(`plugin-action-fake:${id}`).element().getBoundingClientRect().height
	);
	// A 36 px bar holds a button and its 3 px focus ring up to 30 px.
	expect(heights.every((height) => height <= 30)).toBe(true);
});

test.each([
	['one', true],
	['one', false],
	['code-local', true],
	['code-local', false]
])(
	'focus_rings_in_a_hiding_bar_are_not_clipped_in_%s_with_panel_open_%s',
	async (sessionId, open) => {
		const screen = await render(Lesson, { sessionId });
		if (open) await screen.getByRole('button', { name: 'Toggle right panel' }).click();
		compactMode.set(true);
		const bars = page.getByTestId('top-bar');
		await expect.poll(() => bars.elements().length).toBe(open ? 2 : 1);
		const clipped: string[] = [];
		const checked: string[] = [];
		await userEvent.keyboard('{Shift}');
		for (const bar of bars.elements()) {
			const frame = bar.getBoundingClientRect();
			for (const control of bar.querySelectorAll<HTMLElement>('button, a, input, [tabindex]')) {
				control.focus();
				const box = control.getBoundingClientRect();
				if (box.height === 0 || !control.matches(':focus-visible')) continue;
				const ring = Math.max(
					0,
					...[...getComputedStyle(control).boxShadow.matchAll(/0px 0px 0px (\d+)px/g)].map(
						(match) => Number(match[1])
					)
				);
				const name = `${control.tagName} ${control.getAttribute('aria-label') ?? control.textContent?.trim()}`;
				checked.push(name);
				if (box.top - ring < frame.top - 0.5 || box.bottom + ring > frame.bottom + 0.5)
					clipped.push(`${name} ${box.height} ring ${ring}`);
			}
		}
		expect(checked.length).toBeGreaterThan(2);
		expect(clipped).toEqual([]);
	}
);

test('closing_the_right_panel_while_its_bar_is_hovered_lets_the_bars_hide', async () => {
	const screen = await render(Lesson, { page: SessionThreadPage });
	const toggle = screen.getByRole('button', { name: 'Toggle right panel' });
	await toggle.click();
	compactMode.set(true);
	const bars = page.getByTestId('top-bar');
	await expect.poll(() => bars.elements().length).toBe(2);
	pointerAt(1);
	await expect.element(bars.first()).not.toHaveAttribute('data-hidden');
	await userEvent.hover(bars.nth(1));
	(toggle.element() as HTMLElement).click();
	await expect.poll(() => bars.elements().length).toBe(1);
	await userEvent.hover(document.body);
	await expect.element(bars.first()).toHaveAttribute('data-hidden');
});

test('the_pointer_handler_reads_no_layout_for_a_held_button_or_a_pointer_off_the_edge', async () => {
	compactMode.set(true);
	await render(Lesson, { page: SessionThreadPage });
	const header = page.getByTestId('top-bar').first();
	const root = header.element().parentElement!.parentElement!.parentElement!;
	const reads = vi.spyOn(root, 'getBoundingClientRect');
	pointerAt(400);
	pointerAt(1, 1);
	expect(reads).not.toHaveBeenCalled();
	pointerAt(1);
	expect(reads).toHaveBeenCalled();

	// A pending reveal is cancelled when a button goes down on the edge.
	await expect.element(header).not.toHaveAttribute('data-hidden');
	pointerAt(400);
	await expect.element(header).toHaveAttribute('data-hidden');
	pointerAt(1);
	pointerAt(1, 1);
	await new Promise((resolve) => setTimeout(resolve, 400));
	await expect.element(header).toHaveAttribute('data-hidden');
});

test('the_phone_tab_screen_stays_above_the_lesson', async () => {
	await page.viewport(360, 780);
	const screen = await render(Lesson, { page: SessionThreadPage });
	await screen.getByRole('button', { name: 'Plan', exact: true }).click();
	const tab = screen.getByTestId('phone-tab-screen');
	await expect.element(tab).toBeVisible();
	const box = tab.element().getBoundingClientRect();
	expect(
		document.elementFromPoint(box.left + box.width / 2, box.top + 100)?.closest('section')
	).toBe(tab.element());
});

const sidebarContainer = () =>
	document.querySelector<HTMLElement>('[data-slot="sidebar-container"]')!;
const sidebarRegion = () => document.querySelector<HTMLElement>('[data-slot="sidebar"]')!;
const floating = () => sidebarRegion().dataset.floating;
const bars = () => page.getByTestId('top-bar');
const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** A pointer move to a point of the window, seen by the element under it as a real move is. */
function pointerTo(x: number, y: number, buttons = 0) {
	const target = document.elementFromPoint(x, y) ?? document.body;
	target.dispatchEvent(
		new PointerEvent('pointermove', { clientX: x, clientY: y, buttons, bubbles: true })
	);
}

/** Starts in compact mode with the lesson rendered, the sidebar hidden and the real pointer off it. */
async function renderCompact(pageToRender: Component = SessionThreadPage) {
	compactMode.set(true);
	const screen = await render(Lesson, { page: pageToRender });
	await expect.poll(floating).toBe('hidden');
	await userEvent.hover(document.body);
	return screen;
}

const pressCtrlB = () => userEvent.keyboard('{Control>}b{/Control}');

test('compact_mode_takes_the_sidebar_and_the_bars_out_of_the_layout_and_keeps_the_saved_state', async () => {
	await renderCompact();
	await expect.poll(() => sidebarContainer().getBoundingClientRect().right).toBeLessThanOrEqual(0);
	await expect.poll(() => barBox().bottom).toBeLessThanOrEqual(0);
	const content = contentArea().getBoundingClientRect();
	expect(content.left).toBe(0);
	expect(content.top).toBe(0);
	expect(sidebarRegion().dataset.state).toBe('expanded');

	await pressCtrlB();
	await expect.poll(floating).toBe('revealed');
	expect(sidebarRegion().dataset.state).toBe('expanded');
	expect(document.cookie).not.toContain('sidebar_state');
	await pressCtrlB();
	await expect.poll(floating).toBe('hidden');
	expect(document.cookie).not.toContain('sidebar_state');
});

test('the_left_edge_reveals_only_the_sidebar_and_the_top_edge_only_the_bars', async () => {
	await renderCompact();
	const header = bars().first();
	const before = contentArea().getBoundingClientRect().toJSON();

	pointerTo(1, 400);
	await expect.poll(floating).toBe('revealed');
	await expect.poll(() => sidebarContainer().getBoundingClientRect().left).toBe(0);
	await expect.element(header).toHaveAttribute('data-hidden');
	expect(contentArea().getBoundingClientRect().toJSON()).toEqual(before);

	pointerTo(900, 400);
	await expect.poll(floating).toBe('hidden');
	pointerTo(900, 1);
	await expect.element(header).not.toHaveAttribute('data-hidden');
	expect(floating()).toBe('hidden');
	expect(contentArea().getBoundingClientRect().toJSON()).toEqual(before);
});

test('the_top_left_corner_reveals_the_bars_and_not_the_sidebar', async () => {
	await renderCompact();
	pointerTo(1, 1);
	await expect.element(bars().first()).not.toHaveAttribute('data-hidden');
	await pause(400);
	expect(floating()).toBe('hidden');
});

test('the_top_edge_does_not_reveal_the_bars_while_the_pointer_is_over_the_floating_sidebar', async () => {
	await renderCompact();
	await pressCtrlB();
	await expect.poll(() => sidebarContainer().getBoundingClientRect().left).toBe(0);
	pointerTo(100, 1);
	await pause(400);
	await expect.element(bars().first()).toHaveAttribute('data-hidden');
	pointerTo(700, 1);
	await expect.element(bars().first()).not.toHaveAttribute('data-hidden');
});

test('the_left_edge_never_reveals_while_a_button_is_held', async () => {
	await renderCompact();
	pointerTo(1, 400, 1);
	await pause(400);
	expect(floating()).toBe('hidden');
});

test('the_floating_sidebar_stays_above_the_content_and_below_dialogs', async () => {
	await renderCompact(TopBarOverlayPage);
	pointerTo(1, 400);
	await expect.poll(() => sidebarContainer().getBoundingClientRect().left).toBe(0);
	expect(document.elementFromPoint(100, 400)?.closest('[data-slot="sidebar-container"]')).toBe(
		sidebarContainer()
	);
	const dialog = document.body.appendChild(document.createElement('div'));
	dialog.style.cssText = 'position:fixed;inset:0;z-index:50';
	expect(document.elementFromPoint(100, 400)).toBe(dialog);
	dialog.remove();
});

test('the_pointer_on_the_sidebar_holds_it_open_until_it_leaves', async () => {
	await renderCompact();
	pointerTo(1, 400);
	await expect.poll(floating).toBe('revealed');
	await userEvent.hover(sidebarContainer());
	await pause(500);
	expect(floating()).toBe('revealed');
	await userEvent.hover(document.body);
	await expect.poll(floating).toBe('hidden');
});

test('a_menu_the_sidebar_opened_holds_it_open_while_the_pointer_is_elsewhere', async () => {
	const screen = await renderCompact();
	pointerTo(1, 400);
	await expect.poll(floating).toBe('revealed');
	await screen.getByRole('button', { name: 'Choose session type' }).click();
	await expect.element(screen.getByRole('menuitem', { name: 'Chat' })).toBeVisible();
	sidebarRegion().dispatchEvent(new PointerEvent('pointerleave'));
	await pause(600);
	expect(floating()).toBe('revealed');

	await userEvent.keyboard('{Escape}');
	await expect.element(screen.getByRole('menuitem', { name: 'Chat' })).not.toBeInTheDocument();
	(document.activeElement as HTMLElement).blur();
	await userEvent.click(document.body);
	await expect.poll(floating).toBe('hidden');
});

test('a_dialog_the_sidebar_launched_holds_it_open_until_it_closes', async () => {
	await renderCompact();
	pointerTo(1, 400);
	await expect.poll(floating).toBe('revealed');
	const dialog = document.body.appendChild(document.createElement('div'));
	dialog.dataset.slot = 'dialog-content';
	dialog.dataset.state = 'open';
	await userEvent.hover(document.body);
	await pause(600);
	expect(floating()).toBe('revealed');
	dialog.remove();
	await expect.poll(floating).toBe('hidden');
});

test('a_field_being_edited_in_the_sidebar_holds_it_open_but_a_mouse_click_on_a_link_does_not', async () => {
	const screen = await renderCompact();
	pointerTo(1, 400);
	await expect.poll(floating).toBe('revealed');
	const search = screen.getByRole('textbox', { name: 'Search sessions' });
	await search.click();
	await userEvent.hover(document.body);
	await pause(600);
	expect(floating()).toBe('revealed');
	(search.element() as HTMLElement).blur();
	await expect.poll(floating).toBe('hidden');

	pointerTo(1, 400);
	await expect.poll(floating).toBe('revealed');
	const link = screen.getByRole('link', { name: 'Knowledge graph' });
	(link.element() as HTMLElement).addEventListener('click', (event) => event.preventDefault());
	await link.click();
	await userEvent.hover(document.body);
	await expect.poll(floating).toBe('hidden');
});

test('a_drag_in_the_sidebar_holds_it_open_until_it_ends', async () => {
	await renderCompact();
	await pressCtrlB();
	await expect.poll(floating).toBe('revealed');
	sidebarContainer().dispatchEvent(new DragEvent('dragstart', { bubbles: true }));
	await pause(600);
	expect(floating()).toBe('revealed');
	sidebarContainer().dispatchEvent(new DragEvent('dragend', { bubbles: true }));
	await expect.poll(floating).toBe('hidden');
});

test('ctrl_b_keeps_the_sidebar_open_until_ctrl_b_a_click_outside_escape_or_the_pointer_passing_over_it', async () => {
	await renderCompact();
	const open = async () => {
		await pressCtrlB();
		await expect.poll(floating).toBe('revealed');
	};
	await open();
	pointerTo(900, 400);
	await pause(600);
	expect(floating()).toBe('revealed');

	await pressCtrlB();
	await expect.poll(floating).toBe('hidden');

	await open();
	await userEvent.click(document.body);
	await expect.poll(floating).toBe('hidden');

	await open();
	await userEvent.keyboard('{Escape}');
	await expect.poll(floating).toBe('hidden');

	await open();
	await userEvent.hover(sidebarContainer());
	await userEvent.hover(document.body);
	await expect.poll(floating).toBe('hidden');
});

test('ctrl_shift_f_reveals_the_sidebar_with_the_search_field_focused', async () => {
	const screen = await renderCompact();
	await userEvent.keyboard('{Control>}{Shift>}f{/Shift}{/Control}');
	await expect.poll(floating).toBe('revealed');
	await expect.element(screen.getByRole('textbox', { name: 'Search sessions' })).toHaveFocus();
});

test('tab_reaches_the_hidden_sidebar_and_reveals_it', async () => {
	await renderCompact();
	await userEvent.tab();
	expect(sidebarContainer().contains(document.activeElement)).toBe(true);
	await expect.poll(floating).toBe('revealed');
});

test.each(['true', 'false'])(
	'the_sidebar_buttons_in_the_bar_and_the_sidebar_do_what_ctrl_b_does_when_it_was_saved_open_%s',
	async (saved) => {
		document.cookie = `sidebar_state=${saved}; path=/`;
		onTestFinished(() => {
			document.cookie = 'sidebar_state=; path=/; max-age=0';
		});
		await renderCompact();
		const trigger = (within: Element) =>
			within.querySelector<HTMLElement>('[data-slot="sidebar-trigger"]')!;
		const inBar = trigger(bars().first().element());
		const inSidebar = trigger(sidebarContainer());
		inBar.click();
		await expect.poll(floating).toBe('revealed');
		expect(inBar.getAttribute('aria-expanded')).toBe('true');
		inSidebar.click();
		await expect.poll(floating).toBe('hidden');
		expect(inSidebar.getAttribute('aria-expanded')).toBe('false');
	}
);

test('escape_closes_the_sidebar_without_reaching_the_lesson_but_stays_with_a_terminal', async () => {
	await renderCompact();
	const reached = vi.fn();
	document.body.addEventListener('keydown', reached);
	const terminal = document.body.appendChild(document.createElement('div'));
	terminal.className = 'xterm';
	const field = terminal.appendChild(document.createElement('textarea'));
	onTestFinished(() => {
		document.body.removeEventListener('keydown', reached);
		terminal.remove();
	});
	const escape = (target: HTMLElement) =>
		target.dispatchEvent(
			new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })
		);
	await pressCtrlB();
	await expect.poll(floating).toBe('revealed');
	reached.mockClear();
	escape(field);
	expect(reached).toHaveBeenCalledOnce();
	expect(floating()).toBe('revealed');
	escape(document.body);
	expect(reached).toHaveBeenCalledOnce();
	await expect.poll(floating).toBe('hidden');
});

test.each([
	['compact', true],
	['pinned', false]
])('ctrl_b_never_toggles_the_sidebar_from_an_editor_or_a_terminal_when_%s', async (_, compact) => {
	compactMode.set(compact);
	await render(Lesson, { page: SessionThreadPage });
	const state = () => (compact ? floating() : sidebarRegion().dataset.state);
	const initial = state();

	const editor = document.body.appendChild(document.createElement('div'));
	editor.contentEditable = 'true';
	const terminal = document.body.appendChild(document.createElement('div'));
	terminal.className = 'xterm';
	const field = terminal.appendChild(document.createElement('textarea'));
	onTestFinished(() => {
		editor.remove();
		terminal.remove();
	});
	for (const target of [editor, field]) {
		target.focus();
		await pressCtrlB();
		await pause(300);
		expect(state()).toBe(initial);
	}
	(document.activeElement as HTMLElement).blur();
	await pressCtrlB();
	await expect.poll(state).not.toBe(initial);
});

test('the_left_edge_of_a_frame_reveals_the_sidebar_with_a_strip_of_the_hosts_own', async () => {
	await renderCompact(CompactLeftFramePage);
	const strip = page.getByTestId('sidebar-frame-edge');
	await expect.element(strip).not.toBeInTheDocument();

	await userEvent.hover(page.getByTestId('frame'));
	await expect.element(strip).toBeInTheDocument();
	const box = strip.element().getBoundingClientRect();
	expect(box.width).toBe(EDGE_PX);
	expect(box.left).toBe(0);
	expect(floating()).toBe('hidden');

	await userEvent.hover(strip);
	strip.element().dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, buttons: 1 }));
	await pause(400);
	expect(floating()).toBe('hidden');

	await userEvent.hover(document.body);
	await expect.element(strip).not.toBeInTheDocument();
	await userEvent.hover(page.getByTestId('frame'));
	await userEvent.hover(strip);
	await expect.poll(floating).toBe('revealed');
	await userEvent.hover(document.body);
	await expect.poll(floating).toBe('hidden');
	await expect.element(strip).not.toBeInTheDocument();
});

test('compact_mode_does_not_apply_to_a_tablet_and_shows_no_pin', async () => {
	compactMode.set(true);
	await page.viewport(900, 800);
	await render(Lesson, { page: SessionThreadPage });
	await expect.poll(() => barBox().height).toBe(48);
	expect(sidebarRegion()?.dataset.floating).toBeUndefined();
	expect(document.querySelector('[data-testid="top-bar-pin"]')).toBeNull();
});

const demoArrival = (sessionId: string) => ({
	type: 'code-demos-changed' as const,
	session_id: sessionId,
	demo: { id: 'd2', title: 'Orbit' }
});
const requestDemos = () =>
	(sidePanelNotices.request = {
		sessionId: 'code-local',
		tab: 'demos',
		itemId: 'd2',
		label: 'New demo: Orbit'
	});

test('a_demo_message_for_another_session_opens_it_and_marks_its_row_until_seen', async () => {
	await render(Lesson, { sessionId: 'one' });
	await expect.poll(() => subscribers.size).toBeGreaterThan(0);
	for (const receive of subscribers) receive(demoArrival('code-other'));
	const message = page.getByTestId('side-panel-notice');
	await expect.element(message.getByText('New demo: Orbit')).toBeVisible();
	expect(hasUnseenDemo('code-other')).toBe(true);

	await message.getByRole('button', { name: 'Open', exact: true }).click();
	expect(gotoCalls).toHaveBeenCalledWith('/session/code-other');
	await expect.element(message).not.toBeInTheDocument();
	expect(sidePanelNotices.request).toMatchObject({ sessionId: 'code-other', itemId: 'd2' });
});

test('a_pending_open_for_another_session_is_dropped_when_navigation_ends_elsewhere', async () => {
	await render(Lesson, { sessionId: 'one' });
	sidePanelNotices.request = { sessionId: 'code-other', tab: 'demos', itemId: 'd2', label: '' };
	const arrive = (id: string) =>
		navigated.forEach((callback) =>
			callback({
				from: null,
				to: { url: new URL(`/session/${id}`, location.href), params: { id } }
			})
		);
	arrive('code-other');
	expect(sidePanelNotices.request).not.toBeNull();
	arrive('one');
	expect(sidePanelNotices.request).toBeNull();
});

test('open_shows_the_named_demo_from_a_closed_panel', async () => {
	await render(Lesson, { sessionId: 'code-local' });
	const toggle = page.getByRole('button', { name: 'Toggle right panel' });
	await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');

	requestDemos();

	await expect.element(toggle).toHaveAttribute('aria-expanded', 'true');
	const panel = page.getByRole('complementary', { name: 'Files' });
	await expect
		.element(panel.getByRole('tab', { name: 'Demos', exact: true }))
		.toHaveAttribute('aria-selected', 'true');
	await expect.element(panel.getByTestId('demo-chooser')).toHaveTextContent('Orbit');
	expect(sidePanelNotices.request).toBeNull();
});

test('open_shows_the_named_demo_when_the_panel_is_on_another_tab', async () => {
	await render(Lesson, { sessionId: 'code-local' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	const panel = page.getByRole('complementary', { name: 'Files' });
	await expect
		.element(panel.getByRole('tab', { name: 'Files', exact: true }))
		.toHaveAttribute('aria-selected', 'true');

	requestDemos();

	await expect
		.element(panel.getByRole('tab', { name: 'Demos', exact: true }))
		.toHaveAttribute('aria-selected', 'true');
	await expect.element(panel.getByTestId('demo-chooser')).toHaveTextContent('Orbit');
});

test('open_shows_the_named_demo_when_demos_sits_in_the_main_pane', async () => {
	await render(Lesson, { sessionId: 'code-local' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	const panel = page.getByRole('complementary', { name: 'Files' });
	await panel.getByRole('tab', { name: 'Demos', exact: true }).click();
	await panel.getByTestId('move-to-main').click();
	const main = page.getByTestId('main-tab-screen');
	await expect.element(main.getByTestId('demo-chooser')).toHaveTextContent('Slope');

	requestDemos();

	await expect.element(main.getByTestId('demo-chooser')).toHaveTextContent('Orbit');
	await expect.element(page.getByTestId('main-tab-badge')).toHaveTextContent('Demos');
});

test('a_demo_passing_in_the_session_on_screen_behaves_as_before_and_shows_no_message', async () => {
	await render(Lesson, { sessionId: 'code-local' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await page
		.getByRole('complementary', { name: 'Files' })
		.getByRole('tab', { name: 'Demos', exact: true })
		.click();
	await expect.element(page.getByTestId('demo-chooser')).toBeVisible();

	for (const receive of subscribers) receive(demoArrival('code-local'));

	await expect.element(page.getByTestId('side-panel-notice')).not.toBeInTheDocument();
	expect(hasUnseenDemo('code-local')).toBe(false);
});

test('a_message_leaves_the_composer_the_question_dock_and_the_bars_uncovered', async () => {
	const covered = (message: Element, others: Element[]) =>
		others.some((other) => {
			const a = message.getBoundingClientRect();
			const b = other.getBoundingClientRect();
			return (
				b.width > 0 && a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top
			);
		});
	for (const [width, height, compact] of [
		[1280, 800, false],
		[1280, 800, true],
		[800, 1280, false],
		[360, 780, false]
	] as const) {
		await page.viewport(width, height);
		compactMode.set(compact);
		const screen = await render(Lesson, { page: SessionThreadPage, sessionId: 'with-question' });
		await expect.element(page.getByTestId('question-dock')).toBeVisible();
		for (const receive of subscribers) receive(demoArrival('code-other'));
		const message = page.getByTestId('side-panel-notice');
		await expect.element(message).toBeVisible();
		if (compact) pointerAt(1);
		const box = message.element().getBoundingClientRect();
		expect(box.left).toBeGreaterThanOrEqual(0);
		expect(box.right).toBeLessThanOrEqual(width);
		const others = [
			...page.getByTestId('top-bar').elements(),
			...page.getByTestId('question-dock').elements(),
			...page.getByRole('textbox').elements()
		];
		expect(covered(message.element(), others), `${width}x${height} compact ${compact}`).toBe(false);
		sidePanelNotices.messages = [];
		await screen.unmount();
	}
});

const NOTEBOOK_ICON =
	'<svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="6" data-plugin-icon /></svg>';

/** An enabled plugin with one panel; `mounts` and `selected` record what its panel was told. */
function installNotebooks(sessions: PanelSession[], mountFails = false, onDemand = false) {
	const runtime = new PluginRuntime({ id: 'nb', name: 'Notebooks' } as never);
	const mounts: PanelMountContext[] = [];
	const selected: string[] = [];
	const counts = { cleanups: 0 };
	runtime.registerPanel({
		id: 'book',
		name: 'Notebook',
		icon: NOTEBOOK_ICON,
		sessions,
		onDemand,
		mount(container, context) {
			if (mountFails) throw new Error('the notebook could not start');
			mounts.push(context);
			container.textContent = `notebook of ${context.sessionId} ${context.itemId ?? ''}`;
			context.onSelectItem((itemId) => selected.push(itemId));
			return () => void counts.cleanups++;
		}
	});
	plugins.runtimes.set('nb', runtime);
	onTestFinished(() => {
		runtime.retire();
		plugins.runtimes.delete('nb');
		sidePanelNotices.forget('code-local');
		sidePanelNotices.forget('code-other');
		sidePanelNotices.arrivals = [];
	});
	return { runtime, mounts, selected, counts };
}
const codePanel = () => page.getByRole('complementary', { name: 'Files' });
const notebookTab = () => codePanel().getByRole('tab', { name: 'Notebook', exact: true });

test('a_plugin_panel_is_a_tab_of_a_local_code_session_and_mounts_with_its_session', async () => {
	const { mounts } = installNotebooks(['code']);
	await render(Lesson, { sessionId: 'code-local' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	const tabs = codePanel().getByRole('tab').elements();
	expect(tabs.map((tab) => tab.getAttribute('aria-label'))).toEqual([
		'Files',
		'Notes',
		'Demos',
		'Notebook'
	]);
	expect(
		codePanel().getByRole('tab', { name: 'Notebook' }).element().querySelector('[data-plugin-icon]')
	).not.toBeNull();
	await notebookTab().click();
	await expect.element(codePanel().getByText('notebook of code-local')).toBeVisible();
	expect(mounts.map((mount) => mount.sessionId)).toEqual(['code-local']);
});

test('a_plugin_panel_for_one_session_kind_shows_nowhere_else', async () => {
	installNotebooks(['teaching']);
	await render(Lesson, { sessionId: 'code-local' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await expect.element(notebookTab()).not.toBeInTheDocument();
});

test('a_plugin_panel_for_teaching_sessions_is_a_tab_beside_the_core_ones', async () => {
	installNotebooks(['teaching']);
	await render(Lesson, { sessionId: 'one' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	const panel = page.getByRole('complementary', { name: 'Session tools' });
	await expect.element(panel.getByRole('tab', { name: 'Notebook', exact: true })).toBeVisible();
	await expect.element(panel.getByRole('tab', { name: 'Plan', exact: true })).toBeVisible();
});

test('a_non_local_code_session_gets_no_plugin_tab', async () => {
	installNotebooks(['code']);
	localStorage.setItem('verstehen-right-panel-open', 'true');
	await render(Lesson, { sessionId: 'code-remote' });
	await expect.element(page.getByText(/Open on the laptop/)).toBeVisible();
	await expect.element(page.getByRole('tab', { name: 'Notebook' })).not.toBeInTheDocument();
});

test('a_plugin_panel_moves_to_the_main_pane_and_back_like_a_core_tab', async () => {
	const { counts } = installNotebooks(['code']);
	await render(Lesson, { sessionId: 'code-local' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await notebookTab().click();
	await codePanel().getByTestId('move-to-main').click();
	const main = page.getByTestId('main-tab-screen');
	await expect.element(main.getByText('notebook of code-local')).toBeVisible();
	await expect.element(page.getByTestId('main-tab-badge')).toHaveTextContent('Notebook');
	expect(counts.cleanups).toBe(1);
	await page.getByTestId('main-return-lesson').click();
	await expect.element(main).not.toBeInTheDocument();
});

test('a_plugin_panel_is_a_phone_tab_screen', async () => {
	installNotebooks(['code']);
	await page.viewport(360, 780);
	await render(Lesson, { sessionId: 'code-local' });
	await page.getByRole('button', { name: 'Notebook', exact: true }).click();
	await expect
		.element(page.getByTestId('phone-tab-screen').getByText('notebook of code-local'))
		.toBeVisible();
	await expect.element(page.getByTestId('phone-heading')).toHaveTextContent('Notebook');
});

test('a_panel_whose_mount_throws_shows_a_contained_error_and_the_other_tabs_still_work', async () => {
	installNotebooks(['code'], true);
	await render(Lesson, { sessionId: 'code-local' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await notebookTab().click();
	await expect
		.element(codePanel().getByTestId('plugin-panel-failure'))
		.toHaveTextContent('the notebook could not start');
	await codePanel().getByRole('tab', { name: 'Files', exact: true }).click();
	await expect
		.element(codePanel().getByRole('tab', { name: 'Files', exact: true }))
		.toHaveAttribute('aria-selected', 'true');
	await expect.element(codePanel().getByTestId('plugin-panel-failure')).not.toBeVisible();
});

test('disabling_the_plugin_removes_its_tab_unmounts_the_panel_and_never_leaves_a_stale_tab', async () => {
	const { runtime, counts } = installNotebooks(['code']);
	await render(Lesson, { sessionId: 'code-local' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await notebookTab().click();
	await expect.element(codePanel().getByText('notebook of code-local')).toBeVisible();

	runtime.retire();
	plugins.runtimes.delete('nb');

	await expect.element(notebookTab()).not.toBeInTheDocument();
	await expect.element(codePanel().getByText('notebook of code-local')).not.toBeInTheDocument();
	expect(counts.cleanups).toBe(1);
	await expect
		.element(codePanel().getByRole('tab', { name: 'Files', exact: true }))
		.toHaveAttribute('aria-selected', 'true');
});

test('an_item_arriving_in_the_session_on_screen_opens_a_closed_panel_on_its_tab_and_selects_it', async () => {
	const { runtime, mounts } = installNotebooks(['code']);
	await render(Lesson, { sessionId: 'code-local' });
	const toggle = page.getByRole('button', { name: 'Toggle right panel' });
	await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');

	runtime.announceItem({
		panelId: 'book',
		sessionId: 'code-local',
		itemId: 'n1',
		label: 'New notebook: Orbits'
	});

	await expect.element(toggle).toHaveAttribute('aria-expanded', 'true');
	await expect.element(notebookTab()).toHaveAttribute('aria-selected', 'true');
	await expect.element(codePanel().getByText('notebook of code-local n1')).toBeVisible();
	expect(mounts.at(-1)?.itemId).toBe('n1');
	await expect.element(page.getByTestId('side-panel-notice')).not.toBeInTheDocument();
});

test('an_item_arriving_before_the_code_details_load_waits_and_then_opens_the_panel_on_its_tab', async () => {
	let release!: () => void;
	codeDetails.gate = new Promise<void>((resolve) => (release = resolve));
	onTestFinished(() => (codeDetails.gate = undefined));
	const { runtime } = installNotebooks(['code']);
	await render(Lesson, { sessionId: 'code-other' });
	runtime.announceItem({ panelId: 'book', sessionId: 'code-other', itemId: 'n1', label: 'New' });
	expect(sidePanelNotices.arrivals).toHaveLength(1);
	release();
	await expect
		.element(page.getByRole('button', { name: 'Toggle right panel' }))
		.toHaveAttribute('aria-expanded', 'true');
	await expect.element(notebookTab()).toHaveAttribute('aria-selected', 'true');
	expect(sidePanelNotices.arrivals).toEqual([]);
});

test('an_item_for_a_tab_the_known_session_does_not_have_is_dropped_without_a_dot', async () => {
	const { runtime } = installNotebooks(['chat']);
	await render(Lesson, { sessionId: 'one' });
	runtime.announceItem({ panelId: 'book', sessionId: 'one', itemId: 'n1', label: 'New' });
	await expect.poll(() => sidePanelNotices.arrivals.length).toBe(0);
	expect(sidePanelNotices.hasUnseen('one')).toBe(false);
});

test('an_item_arriving_while_the_panel_is_open_elsewhere_only_dots_the_tab_and_never_moves_focus', async () => {
	const { runtime } = installNotebooks(['code']);
	await render(Lesson, { sessionId: 'code-local' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	const files = codePanel().getByRole('tab', { name: 'Files', exact: true });
	await files.click();
	files.element().focus();

	runtime.announceItem({ panelId: 'book', sessionId: 'code-local', itemId: 'n1', label: 'New' });

	await expect.element(codePanel().getByTestId('tab-dot')).toHaveAccessibleName('New in Notebook');
	await expect.element(files).toHaveAttribute('aria-selected', 'true');
	expect(document.activeElement).toBe(files.element());
	await notebookTab().click();
	await expect.element(codePanel().getByTestId('tab-dot')).not.toBeInTheDocument();
	expect(sidePanelNotices.hasUnseen('code-local')).toBe(false);
});

test('an_item_in_the_tab_already_in_front_changes_nothing_and_leaves_no_dot', async () => {
	const { runtime } = installNotebooks(['code']);
	await render(Lesson, { sessionId: 'code-local' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await notebookTab().click();
	runtime.announceItem({ panelId: 'book', sessionId: 'code-local', itemId: 'n1', label: 'New' });
	await expect.element(codePanel().getByTestId('tab-dot')).not.toBeInTheDocument();
	expect(sidePanelNotices.hasUnseen('code-local')).toBe(false);
});

test('an_item_for_a_session_off_screen_shows_the_message_and_open_lands_on_the_item', async () => {
	const { runtime, mounts, selected } = installNotebooks(['code']);
	await render(Lesson, { sessionId: 'one' });

	runtime.announceItem({
		panelId: 'book',
		sessionId: 'code-local',
		itemId: 'n7',
		label: 'New notebook: Orbits'
	});

	const message = page.getByTestId('side-panel-notice');
	await expect.element(message.getByText('New notebook: Orbits')).toBeVisible();
	expect(sidePanelNotices.hasUnseen('code-local', 'plugin:nb:book')).toBe(true);
	expect(sidePanelNotices.unseenLabel('code-local')).toBe('New in Notebook');
	await message.getByRole('button', { name: 'Open', exact: true }).click();
	expect(gotoCalls).toHaveBeenCalledWith('/session/code-local');
	expect(sidePanelNotices.request).toMatchObject({ itemId: 'n7', tab: 'plugin:nb:book' });
	expect(mounts).toHaveLength(0);
	expect(selected).toEqual([]);
});

test('open_lands_on_the_item_of_a_plugin_panel_that_is_already_mounted', async () => {
	const { selected } = installNotebooks(['code']);
	await render(Lesson, { sessionId: 'code-local' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await notebookTab().click();
	await expect.element(codePanel().getByText('notebook of code-local')).toBeVisible();

	sidePanelNotices.request = {
		sessionId: 'code-local',
		tab: 'plugin:nb:book',
		itemId: 'n9',
		label: ''
	};

	await expect.poll(() => selected).toEqual(['n9']);
	expect(sidePanelNotices.request).toBeNull();
});

test('open_from_a_closed_panel_mounts_the_plugin_panel_on_the_item', async () => {
	const { mounts } = installNotebooks(['code']);
	await render(Lesson, { sessionId: 'code-local' });
	sidePanelNotices.request = {
		sessionId: 'code-local',
		tab: 'plugin:nb:book',
		itemId: 'n9',
		label: ''
	};
	await expect.element(codePanel().getByText('notebook of code-local n9')).toBeVisible();
	expect(mounts.at(-1)?.itemId).toBe('n9');
});

test('a_plugin_that_stops_takes_its_messages_and_dots_with_it', async () => {
	const { runtime } = installNotebooks(['code']);
	await render(Lesson, { sessionId: 'one' });
	runtime.announceItem({
		panelId: 'book',
		sessionId: 'code-other',
		itemId: 'n1',
		label: 'New one'
	});
	await expect.element(page.getByTestId('side-panel-notice')).toBeVisible();
	runtime.retire();
	await expect.element(page.getByTestId('side-panel-notice')).not.toBeInTheDocument();
	expect(sidePanelNotices.hasUnseen('code-other')).toBe(false);
});

const lessonReply = {
	kind: 'assistant',
	entry_id: 'a',
	stop_reason: 'stop',
	parts: [{ type: 'text', text: 'Slope is rise over run.' }]
};
const demoMarker = (id: string, title: string, html = `<p>${title}</p>`) => ({
	kind: 'marker',
	entry_id: id,
	marker_type: 'subagent-steer',
	content: 'Model-facing note',
	display: true,
	details: { kind: 'demo', job_id: id, tool_call_id: `call-${id}`, result: { title, html } }
});
const lessonWithDemos = (id: string, ...titles: string[]) =>
	lessonEntries.set(id, [
		lessonReply,
		...titles.map((title, index) => demoMarker(`demo-${index + 1}`, title))
	]);
const sessionTools = () => page.getByRole('complementary', { name: 'Session tools' });
const demosTab = () => sessionTools().getByRole('tab', { name: 'Demos', exact: true });
const announceChange = (sessionId: string) => {
	for (const receive of subscribers) receive({ type: 'chats-changed', session_id: sessionId });
};

test('a_lesson_with_a_built_demo_lists_it_in_a_demos_tab_after_notes', async () => {
	lessonWithDemos('one', 'Slope', 'Orbit');
	await render(Lesson, { sessionId: 'one' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await expect.element(demosTab()).toBeVisible();
	const names = sessionTools()
		.getByRole('tab')
		.elements()
		.map((tab) => tab.getAttribute('aria-label'));
	expect(names).toEqual(['Plan', 'Jobs', 'Side chat', 'Files', 'Notes', 'Demos']);
	await demosTab().click();
	await expect.element(sessionTools().getByTestId('demo-chooser')).toHaveTextContent('Orbit');
});

test('a_lesson_with_no_built_demo_has_no_demos_tab', async () => {
	const failed = demoMarker('demo-1', 'Failed', '');
	lessonEntries.set('one', [lessonReply, failed]);
	await render(Lesson, { sessionId: 'one' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await expect
		.element(sessionTools().getByRole('tab', { name: 'Plan', exact: true }))
		.toBeVisible();
	await expect.element(demosTab()).not.toBeInTheDocument();
});

test.each(['practice', 'chat'])('a_%s_session_never_gets_the_demos_tab', async (kind) => {
	lessonKinds.set('other-kind', kind);
	lessonWithDemos('other-kind', 'Slope');
	await render(Lesson, { sessionId: 'other-kind' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await expect
		.element(sessionTools().getByRole('tab', { name: 'Plan', exact: true }))
		.toBeVisible();
	await expect.element(demosTab()).not.toBeInTheDocument();
	await expect.element(page.getByTestId('header-demos-dot')).not.toBeInTheDocument();
});

test('opening_an_old_lesson_makes_no_dot_and_no_message', async () => {
	lessonWithDemos('one', 'Slope', 'Orbit');
	await render(Lesson, { sessionId: 'one' });
	await expect.poll(() => subscribers.size).toBeGreaterThan(0);
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();
	await expect.element(page.getByTestId('header-demos-dot')).not.toBeInTheDocument();
	await expect.element(page.getByTestId('panel-toggle-dot')).not.toBeInTheDocument();
	expect(sidePanelNotices.hasUnseen('one')).toBe(false);
	expect(sidePanelNotices.messages).toEqual([]);
});

test('a_demo_arriving_while_the_learner_watches_only_dots_the_tab_and_never_opens_the_panel', async () => {
	await render(Lesson, { sessionId: 'one' });
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();
	const toggle = page.getByRole('button', { name: 'Toggle right panel' });
	await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');

	lessonWithDemos('one', 'Slope');
	announceChange('one');

	await expect.element(page.getByTestId('header-demos-dot')).toHaveAccessibleName('New demo');
	await expect.element(page.getByTestId('panel-toggle-dot')).toBeVisible();
	await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');
	expect(sidePanelNotices.hasRowDot('one')).toBe(false);
	expect(sidePanelNotices.messages).toEqual([]);
	await expect.element(page.getByTestId('side-panel-notice')).not.toBeInTheDocument();

	await toggle.click();
	await expect.element(sessionTools().getByTestId('demos-dot')).toBeVisible();
	await expect
		.element(sessionTools().getByRole('tab', { name: 'Plan', exact: true }))
		.toHaveAttribute('aria-selected', 'true');
	await demosTab().click();
	await expect.element(sessionTools().getByTestId('demos-dot')).not.toBeInTheDocument();
	expect(sidePanelNotices.hasUnseen('one')).toBe(false);
});

test('a_rewind_past_an_unseen_demo_takes_its_dot_away', async () => {
	lessonWithDemos('one', 'Slope');
	await render(Lesson, { sessionId: 'one' });
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();
	await expect.poll(() => subscribers.size).toBeGreaterThan(0);
	lessonWithDemos('one', 'Slope', 'Orbit');
	announceChange('one');
	await expect.element(page.getByTestId('panel-toggle-dot')).toBeVisible();
	lessonWithDemos('one', 'Slope');
	lessonRewinds.set('one', 1);
	announceChange('one');
	await expect.element(page.getByTestId('panel-toggle-dot')).not.toBeInTheDocument();
});

test('a_demo_arriving_with_the_panel_open_elsewhere_dots_the_tab_and_keeps_focus_and_tab', async () => {
	await render(Lesson, { sessionId: 'one' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	const files = sessionTools().getByRole('tab', { name: 'Files', exact: true });
	await files.click();
	files.element().focus();

	lessonWithDemos('one', 'Slope');
	announceChange('one');

	await expect.element(sessionTools().getByTestId('demos-dot')).toHaveAccessibleName('New demo');
	await expect.element(files).toHaveAttribute('aria-selected', 'true');
	expect(document.activeElement).toBe(files.element());
	expect(sidePanelNotices.hasRowDot('one')).toBe(false);
});

test('a_demo_arriving_while_demos_is_in_front_leaves_no_dot', async () => {
	lessonWithDemos('one', 'Slope');
	await render(Lesson, { sessionId: 'one' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await demosTab().click();

	lessonEntries.set('one', [
		lessonReply,
		demoMarker('demo-1', 'Slope'),
		demoMarker('demo-2', 'Orbit')
	]);
	announceChange('one');

	await expect
		.poll(() => sessionTools().getByTestId('demo-chooser').element().textContent)
		.toContain('Slope');
	await expect.element(sessionTools().getByTestId('demos-dot')).not.toBeInTheDocument();
	expect(sidePanelNotices.hasUnseen('one')).toBe(false);
	await sessionTools().getByTestId('demo-chooser').click();
	await expect.element(page.getByTestId('demo-choice').first()).toHaveTextContent('Orbit');
});

test('a_demo_arriving_while_the_learner_is_away_from_demos_keeps_the_docked_demo_and_only_dots_the_tab', async () => {
	lessonWithDemos('one', 'Slope', 'Orbit');
	await render(Lesson, { sessionId: 'one' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await demosTab().click();
	await sessionTools().getByTestId('demo-chooser').click();
	await page.getByTestId('demo-choice').last().click();
	await expect.element(sessionTools().getByTestId('demo-chooser')).toHaveTextContent('Slope');
	await sessionTools().getByRole('tab', { name: 'Plan', exact: true }).click();

	lessonWithDemos('one', 'Slope', 'Orbit', 'Pendulum');
	announceChange('one');
	await expect.element(sessionTools().getByTestId('demos-dot')).toBeVisible();
	await demosTab().click();

	await expect.element(sessionTools().getByTestId('demo-chooser')).toHaveTextContent('Slope');
	await sessionTools().getByTestId('demo-chooser').click();
	await expect.element(page.getByTestId('demo-choice').first()).toHaveTextContent('Pendulum');
	await expect.element(sessionTools().getByTestId('demos-dot')).not.toBeInTheDocument();
});

test('a_demos_choice_left_by_another_session_does_not_jump_to_a_lessons_first_demo', async () => {
	localStorage.setItem('verstehen-right-panel-open', 'true');
	const screen = await render(Lesson, { sessionId: 'code-local' });
	await page
		.getByRole('complementary', { name: 'Files' })
		.getByRole('tab', { name: 'Demos', exact: true })
		.click();
	await screen.rerender({ sessionId: 'one' });
	await expect
		.element(sessionTools().getByRole('tab', { name: 'Plan', exact: true }))
		.toBeVisible();

	lessonWithDemos('one', 'Slope');
	announceChange('one');

	await expect.element(sessionTools().getByTestId('demos-dot')).toBeVisible();
	await expect
		.element(sessionTools().getByRole('tab', { name: 'Plan', exact: true }))
		.toHaveAttribute('aria-selected', 'true');
});

test('the_demos_frame_exists_only_while_the_tab_is_shown_and_the_card_keeps_its_own', async () => {
	lessonWithDemos('one', 'Slope');
	await render(Lesson, { sessionId: 'one' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await expect.element(page.getByTestId('demo-card')).toBeInTheDocument();
	await expect.element(sessionTools().getByTestId('demo-iframe')).not.toBeInTheDocument();

	await demosTab().click();
	await expect.element(sessionTools().getByTestId('demo-iframe')).toBeInTheDocument();
	await expect.element(page.getByTestId('demo-card')).toBeInTheDocument();

	await sessionTools().getByRole('tab', { name: 'Plan', exact: true }).click();
	await expect.element(sessionTools().getByTestId('demo-iframe')).not.toBeInTheDocument();
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await expect.element(page.getByTestId('lesson-demos-panel')).not.toBeInTheDocument();
});

test('the_demos_tab_moves_to_the_main_pane_and_back_and_mounts_its_frame_only_there', async () => {
	lessonWithDemos('one', 'Slope');
	await render(Lesson, { sessionId: 'one' });
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await demosTab().click();
	await sessionTools().getByTestId('move-to-main').click();
	const main = page.getByTestId('main-tab-screen');
	await expect.element(page.getByTestId('main-tab-badge')).toHaveTextContent('Demos');
	await expect.element(main.getByTestId('demo-iframe')).toBeInTheDocument();
	await expect.element(sessionTools().getByRole('tab', { name: 'Demos' })).not.toBeInTheDocument();

	await page.getByTestId('main-return-lesson').click();
	await expect.element(main).not.toBeInTheDocument();
	await expect.element(demosTab()).toBeVisible();
});

test('the_demos_tab_is_a_phone_tab_screen_that_dots_until_it_is_opened', async () => {
	await page.viewport(360, 780);
	await render(Lesson, { sessionId: 'one' });
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();
	lessonWithDemos('one', 'Slope');
	announceChange('one');

	const group = page.getByRole('group', { name: 'Right panel' });
	await expect.element(group.getByTestId('demos-dot')).toBeVisible();
	await expect.element(page.getByTestId('phone-tab-screen')).not.toBeInTheDocument();
	await group.getByRole('button', { name: 'Demos', exact: true }).click();
	const screen = page.getByTestId('phone-tab-screen');
	await expect.element(screen.getByTestId('demo-chooser')).toHaveTextContent('Slope');
	await expect.element(screen.getByTestId('demo-iframe')).toBeInTheDocument();
	await expect.element(group.getByTestId('demos-dot')).not.toBeInTheDocument();
});

test('a_narrow_panel_labels_the_demos_tab_like_the_others_and_compact_mode_keeps_it', async () => {
	lessonWithDemos('one', 'Slope');
	localStorage.setItem('verstehen-right-panel-open', 'true');
	compactMode.set(true);
	await render(Lesson, { sessionId: 'one' });
	await expect.element(demosTab()).toHaveAttribute('title', 'Demos');
	await expect.element(demosTab()).toHaveAccessibleName('Demos');
	const names = sessionTools().getByRole('tab').elements();
	expect(names.map((tab) => tab.getAttribute('aria-label'))).toContain('Demos');
});

test('a_remote_client_gets_the_demos_tab_and_its_dot_without_files_or_notes', async () => {
	clientModeMock.mockReturnValue('remote');
	await render(Lesson, { sessionId: 'one' });
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();
	lessonWithDemos('one', 'Slope');
	announceChange('one');
	await expect.element(page.getByTestId('header-demos-dot')).toBeVisible();
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	const names = sessionTools()
		.getByRole('tab')
		.elements()
		.map((tab) => tab.getAttribute('aria-label'));
	expect(names).toEqual(['Plan', 'Jobs', 'Side chat', 'Demos']);
	expect(sidePanelNotices.hasRowDot('one')).toBe(false);
	expect(sidePanelNotices.messages).toEqual([]);
});

const toggleRightPanel = () => page.getByRole('button', { name: 'Toggle right panel' });

test('with_the_side_panel_setting_a_new_demo_opens_the_closed_panel_on_the_demos_tab', async () => {
	lessonDemoPlacement.set('panel');
	await render(Lesson, { sessionId: 'one' });
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();
	await expect.element(toggleRightPanel()).toHaveAttribute('aria-expanded', 'false');

	lessonWithDemos('one', 'Slope');
	announceChange('one');

	await expect.element(toggleRightPanel()).toHaveAttribute('aria-expanded', 'true');
	await expect.element(demosTab()).toHaveAttribute('aria-selected', 'true');
});

test('with_the_conversation_setting_a_new_demo_leaves_the_panel_closed_and_dots_the_tab', async () => {
	await render(Lesson, { sessionId: 'one' });
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();

	lessonWithDemos('one', 'Slope');
	announceChange('one');

	await expect.element(page.getByTestId('header-demos-dot')).toBeVisible();
	await expect.element(toggleRightPanel()).toHaveAttribute('aria-expanded', 'false');
});

test('with_the_side_panel_setting_opening_an_old_lesson_opens_nothing', async () => {
	lessonDemoPlacement.set('panel');
	lessonWithDemos('one', 'Slope', 'Orbit');
	await render(Lesson, { sessionId: 'one' });
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();
	await expect.element(toggleRightPanel()).toHaveAttribute('aria-expanded', 'false');
	await expect.element(page.getByTestId('header-demos-dot')).not.toBeInTheDocument();
});

test('with_the_side_panel_setting_a_demo_arriving_while_another_tab_is_open_only_dots_the_tab', async () => {
	lessonDemoPlacement.set('panel');
	await render(Lesson, { sessionId: 'one' });
	await toggleRightPanel().click();
	await expect
		.element(sessionTools().getByRole('tab', { name: 'Plan', exact: true }))
		.toHaveAttribute('aria-selected', 'true');

	lessonWithDemos('one', 'Slope');
	announceChange('one');

	await expect.element(sessionTools().getByTestId('demos-dot')).toBeVisible();
	await expect
		.element(sessionTools().getByRole('tab', { name: 'Plan', exact: true }))
		.toHaveAttribute('aria-selected', 'true');
});

test('on_a_phone_the_side_panel_setting_opens_nothing_and_dots_the_tab', async () => {
	lessonDemoPlacement.set('panel');
	await page.viewport(360, 780);
	await render(Lesson, { sessionId: 'one' });
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();

	lessonWithDemos('one', 'Slope');
	announceChange('one');

	const group = page.getByRole('group', { name: 'Right panel' });
	await expect.element(group.getByTestId('demos-dot')).toBeVisible();
	await expect.element(page.getByTestId('phone-tab-screen')).not.toBeInTheDocument();
});

test('an_on_demand_plugin_panel_is_a_tab_only_while_the_plugin_has_something_to_show_in_it', async () => {
	const { runtime } = installNotebooks(['teaching'], false, true);
	await render(Lesson, { sessionId: 'one' });
	await toggleRightPanel().click();
	await expect
		.element(sessionTools().getByRole('tab', { name: 'Plan', exact: true }))
		.toBeVisible();
	await expect
		.element(sessionTools().getByRole('tab', { name: 'Notebook', exact: true }))
		.not.toBeInTheDocument();

	runtime.setPanelAvailable('book', 'one', true);
	await expect
		.element(sessionTools().getByRole('tab', { name: 'Notebook', exact: true }))
		.toBeVisible();

	runtime.setPanelAvailable('book', 'two', true);
	runtime.setPanelAvailable('book', 'one', false);
	await expect
		.element(sessionTools().getByRole('tab', { name: 'Notebook', exact: true }))
		.not.toBeInTheDocument();
});

test('an_item_that_asks_not_to_open_the_panel_only_dots_its_tab', async () => {
	const { runtime } = installNotebooks(['teaching']);
	await render(Lesson, { sessionId: 'one' });
	await expect.element(page.getByText('Slope is rise over run.')).toBeVisible();

	runtime.announceItem({
		panelId: 'book',
		sessionId: 'one',
		itemId: 'n1',
		label: 'New notebook',
		opens: false
	});

	await expect.element(page.getByTestId('panel-toggle-dot')).toBeVisible();
	await expect.element(toggleRightPanel()).toHaveAttribute('aria-expanded', 'false');
});

test('the_lesson_demos_setting_defaults_to_conversation_is_remembered_and_is_not_offered_on_a_phone', async () => {
	const { default: Settings } = await import('#lib/components/settings.svelte');
	const screen = await render(Settings);
	const conversation = screen.getByRole('button', { name: 'Conversation', exact: true });
	const sidePanel = screen.getByRole('button', { name: 'Side panel', exact: true });
	await expect.element(screen.getByText('Show lesson demos in')).toBeVisible();
	await expect.element(conversation).toHaveAttribute('aria-pressed', 'true');
	await sidePanel.click();
	await expect.element(sidePanel).toHaveAttribute('aria-pressed', 'true');
	expect(localStorage.getItem('verstehen-lesson-demos-in')).toBe('panel');
	await conversation.click();
	expect(localStorage.getItem('verstehen-lesson-demos-in')).toBeNull();
	await screen.unmount();
	await page.viewport(400, 800);
	const phone = await render(Settings);
	await expect.element(phone.getByText('Show lesson demos in')).not.toBeInTheDocument();
});

test('moving_a_demo_back_from_the_demos_tab_in_the_main_pane_brings_the_conversation_back', async () => {
	lessonWithDemos('one', 'Slope');
	await render(Lesson, { sessionId: 'one' });
	await toggleRightPanel().click();
	await demosTab().click();
	await sessionTools().getByTestId('move-to-main').click();
	const main = page.getByTestId('main-tab-screen');
	await expect.element(main.getByTestId('demo-iframe')).toBeInTheDocument();

	await main.getByRole('button', { name: 'Move back to conversation' }).click();

	await expect.element(main).not.toBeInTheDocument();
	await expect.element(page.getByTestId('demo-card')).toBeVisible();
	await expect.element(page.getByTestId('demo-docked-row')).not.toBeInTheDocument();
	await expect.element(page.getByTestId('demo-iframe')).toBeInTheDocument();
});

test('a_keyboard_move_back_from_the_main_pane_focuses_the_cards_move_button_once_it_is_back', async () => {
	lessonWithDemos('one', 'Slope');
	await render(Lesson, { sessionId: 'one' });
	await toggleRightPanel().click();
	await demosTab().click();
	await sessionTools().getByTestId('move-to-main').click();
	const main = page.getByTestId('main-tab-screen');
	const back = main.getByRole('button', { name: 'Move back to conversation' });
	await expect.element(back).toBeVisible();
	back.element().focus();
	await userEvent.keyboard('{Enter}');

	await expect.element(main).not.toBeInTheDocument();
	await expect
		.poll(() => document.activeElement?.getAttribute('data-testid'))
		.toBe('demo-move-to-panel');
});
