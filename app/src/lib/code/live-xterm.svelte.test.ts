import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { Terminal } from '@xterm/xterm';
import { getSettings, reconcileCodeSession } from '#lib/api/client.js';
import {
	closePaneById,
	createTab,
	emptyLayout,
	setPaneTerminal,
	splitPane,
	type CodeLayoutState
} from './layout.js';
import {
	editLayout,
	forgetCodeSession,
	getLiveCodeSession,
	getLiveXterm,
	mountCodeSession,
	startLiveCodeSession
} from './live-terminals.svelte.js';
import { LiveXterm } from './live-xterm.svelte.js';
import TerminalPane from './terminal-pane.svelte';
import { terminalSettings } from './terminal-settings.svelte.js';

vi.mock('#lib/api/client.js', () => ({
	getSettings: vi.fn(),
	reconcileCodeSession: vi.fn(),
	terminalWebSocketUrl: (id: string) => `ws://localhost/${id}`
}));

const gpu = vi.hoisted(() => ({ activate: vi.fn(), dispose: vi.fn() }));
vi.mock('@xterm/addon-webgl', () => ({
	WebglAddon: class {
		activate = () => gpu.activate();
		dispose = () => gpu.dispose();
		onContextLoss = vi.fn();
	}
}));

class TestSocket extends EventTarget {
	static OPEN = 1;
	static CLOSING = 2;
	static instances: TestSocket[] = [];
	readyState = 0;
	send = vi.fn();

	constructor() {
		super();
		TestSocket.instances.push(this);
	}

	open() {
		this.readyState = TestSocket.OPEN;
		this.dispatchEvent(new Event('open'));
	}

	close = vi.fn(() => {
		this.readyState = 3;
		this.dispatchEvent(new CloseEvent('close', { code: 1000 }));
	});

	receive(data: unknown) {
		this.dispatchEvent(
			new MessageEvent('message', {
				data: data instanceof ArrayBuffer ? data : JSON.stringify(data)
			})
		);
	}
}

const cleanups: (() => void)[] = [];

beforeEach(() => {
	TestSocket.instances = [];
	vi.stubGlobal('WebSocket', TestSocket);
	vi.mocked(getSettings).mockResolvedValue({} as never);
	vi.mocked(reconcileCodeSession).mockReset().mockResolvedValue({ layout: {}, panes: [] });
	gpu.activate.mockClear();
	gpu.dispose.mockClear();
});

afterEach(() => {
	for (const cleanup of cleanups.splice(0).reverse()) cleanup();
	terminalSettings.screenReader = false;
	terminalSettings.gpuRendering = false;
	vi.restoreAllMocks();
	vi.unstubAllGlobals();
});

function startSession(sessionId = 's1') {
	const layout = createTab(emptyLayout(), 'shell');
	const pane = layout.tabs[0]!.panes[0]!;
	const terminalId = `terminal-${sessionId}`;
	startLiveCodeSession(sessionId, '/p', setPaneTerminal(layout, pane.id, terminalId));
	cleanups.push(() => forgetCodeSession(sessionId));
	return { ...pane, terminalId };
}

function attachTerminal(sessionId: string, terminalId: string) {
	const host = document.createElement('div');
	document.body.append(host);
	const live = getLiveXterm(sessionId, terminalId, LiveXterm);
	const detach = live.attach(host);
	cleanups.push(() => {
		detach();
		host.remove();
	});
	return { live, detach, element: host.querySelector('.xterm')! };
}

function expectClosed(socket: TestSocket) {
	expect(socket.close).toHaveBeenCalledOnce();
}

test('remounting_a_pane_uses_the_same_xterm_and_socket_and_shows_output_received_while_hidden', async () => {
	const pane = startSession();
	const props = { sessionId: 's1', pane, split: false, onclose: vi.fn() };
	const first = await render(TerminalPane, props);
	const element = first.container.querySelector('.xterm');
	expect(element).not.toBeNull();
	const socket = TestSocket.instances[0]!;
	socket.open();
	socket.receive({ type: 'replay-start', cols: 80, rows: 24 });
	socket.receive({ type: 'replay-end' });
	await expect
		.element(first.getByLabelText('Shell terminal'))
		.toHaveAttribute('data-terminal-ready', 'true');
	await first.unmount();
	expect(element?.isConnected).toBe(false);
	expect(socket.close).not.toHaveBeenCalled();
	socket.receive(new TextEncoder().encode('output while hidden').buffer);

	const second = await render(TerminalPane, props);
	expect(second.container.querySelector('.xterm')).toBe(element);
	expect(TestSocket.instances).toEqual([socket]);
	await expect
		.element(second.getByLabelText('Shell terminal'))
		.toHaveAttribute('data-terminal-ready', 'true');
	await vi.waitFor(() =>
		expect(element?.querySelector('.xterm-rows')?.textContent).toContain('output while hidden')
	);
});

test('first_live_output_after_an_empty_replay_is_parsed_before_narrowing', async () => {
	const host = document.createElement('div');
	host.style.width = '400px';
	host.style.height = '300px';
	document.body.append(host);
	const live = new LiveXterm('narrow-pane', vi.fn());
	live.attach(host);
	cleanups.push(() => {
		live.dispose();
		host.remove();
	});

	const resize = vi.spyOn(Terminal.prototype, 'resize');
	const socket = TestSocket.instances[0]!;
	socket.open();
	const fitted = JSON.parse(socket.send.mock.calls[0]![0]);
	expect(fitted.cols).toBeLessThan(80);

	socket.receive({ type: 'replay-start', cols: 80, rows: 24, undelivered: false });
	socket.receive({ type: 'replay-end' });
	await vi.waitFor(() => expect(live.ready).toBe(true));
	expect(resize).toHaveBeenLastCalledWith(80, 24);

	const prompt = `\x1b[7m%\x1b[0m${' '.repeat(79)}\r \rproject % \x1b[K`;
	socket.receive(new TextEncoder().encode(prompt).buffer);
	await vi.waitFor(() => {
		expect(resize).toHaveBeenLastCalledWith(fitted.cols, fitted.rows);
		const rows = Array.from(host.querySelectorAll('.xterm-rows > div'), (row) =>
			row.textContent?.trim()
		);
		expect(rows).toContain('project %');
		expect(rows).not.toContain('%');
	});
	expect(socket.send).toHaveBeenCalledOnce();
});

test.each([
	['closing the pane', (layout: CodeLayoutState, paneId: string) => closePaneById(layout, paneId)],
	[
		'replacing the terminal id',
		(layout: CodeLayoutState, paneId: string) => setPaneTerminal(layout, paneId, 'replacement')
	]
] as const)('%s disposes its xterm and socket', (_description, update) => {
	const pane = startSession();
	const dispose = vi.spyOn(Terminal.prototype, 'dispose');
	attachTerminal('s1', pane.terminalId);
	editLayout('s1', (layout) => update(layout, pane.id));
	expect(dispose).toHaveBeenCalledOnce();
	expectClosed(TestSocket.instances[0]!);
});

test('forgetting_the_session_disposes_its_xterm_and_socket', () => {
	const pane = startSession();
	const dispose = vi.spyOn(Terminal.prototype, 'dispose');
	attachTerminal('s1', pane.terminalId);
	forgetCodeSession('s1');
	expect(dispose).toHaveBeenCalledOnce();
	expectClosed(TestSocket.instances[0]!);
});

test('a_clean_exit_while_its_session_is_hidden_closes_the_pane_and_saves_the_collapsed_split', () => {
	const pane = startSession();
	editLayout('s1', (layout) => splitPane(layout, layout.tabs[0]!.id, 'right', 'shell'));
	const unmount = mountCodeSession('s1');
	const { detach } = attachTerminal('s1', pane.terminalId);
	const socket = TestSocket.instances[0]!;
	detach();
	unmount();
	socket.receive({ type: 'exit', code: 0 });

	const [tab] = getLiveCodeSession('s1')!.layout.tabs;
	expect(tab?.panes).toHaveLength(1);
	expect(tab?.panes[0]?.id).not.toBe(pane.id);
	expect(reconcileCodeSession).toHaveBeenCalledOnce();
	expect(reconcileCodeSession).toHaveBeenCalledWith(
		's1',
		expect.objectContaining({
			tabs: [
				expect.objectContaining({
					direction: null,
					panes: [{ id: tab?.panes[0]?.id, kind: 'shell' }]
				})
			]
		})
	);
	expectClosed(socket);
});

test('a_nonzero_exit_while_its_session_is_hidden_marks_the_pane_without_saving', () => {
	const pane = startSession();
	const unmount = mountCodeSession('s1');
	const { detach } = attachTerminal('s1', pane.terminalId);
	detach();
	unmount();
	TestSocket.instances[0]!.receive({ type: 'exit', code: 3 });

	expect(getLiveCodeSession('s1')!.layout.tabs[0]!.panes[0]).toMatchObject({
		id: pane.id,
		exited: true,
		exitCode: 3
	});
	expect(reconcileCodeSession).not.toHaveBeenCalled();
});

test('viewing_a_sixth_session_evicts_the_least_recently_viewed_unmounted_sessions_xterms', () => {
	const open = (id: string) => {
		const pane = startSession(id);
		const unmount = mountCodeSession(id);
		const { detach } = attachTerminal(id, pane.terminalId);
		return () => {
			detach();
			unmount();
		};
	};
	const unmountFirst = open('s1');
	for (const id of ['s2', 's3', 's4', 's5']) open(id)();
	mountCodeSession('s2')();
	const unmountLast = open('s6');

	expectClosed(TestSocket.instances[2]!);
	expect(getLiveCodeSession('s3')).toBeDefined();
	for (const i of [0, 1, 3, 4, 5]) {
		expect(TestSocket.instances[i]!.close).not.toHaveBeenCalled();
	}
	unmountFirst();
	unmountLast();
});

test('screen_reader_setting_updates_attached_and_hidden_xterms', async () => {
	const first = attachTerminal('s1', startSession().terminalId);
	const second = attachTerminal('s2', startSession('s2').terminalId);
	second.detach();
	expect(first.element.querySelector('.xterm-accessibility')).toBeNull();
	expect(second.element.querySelector('.xterm-accessibility')).toBeNull();

	function setScreenReader(enabled: boolean) {
		window.dispatchEvent(
			new CustomEvent('verstehen:settings-changed', {
				detail: { terminal: { screen_reader: enabled } }
			})
		);
	}
	await Promise.resolve();
	setScreenReader(true);
	await vi.waitFor(() => {
		expect(first.element.querySelector('.xterm-accessibility')).not.toBeNull();
		expect(second.element.querySelector('.xterm-accessibility')).not.toBeNull();
	});
	setScreenReader(false);
	await vi.waitFor(() => {
		expect(first.element.querySelector('.xterm-accessibility')).toBeNull();
		expect(second.element.querySelector('.xterm-accessibility')).toBeNull();
	});
});

test('gpu_rendering_is_loaded_only_while_attached', async () => {
	const pane = startSession();
	const { live, detach } = attachTerminal('s1', pane.terminalId);
	await Promise.resolve();
	terminalSettings.gpuRendering = true;
	await vi.waitFor(() => expect(live.renderer).toBe('webgl'));
	expect(gpu.activate).toHaveBeenCalledOnce();

	detach();
	expect(gpu.dispose).toHaveBeenCalledOnce();
	expect(live.renderer).toBe('dom');
	terminalSettings.gpuRendering = false;
	terminalSettings.gpuRendering = true;
	await Promise.resolve();
	expect(gpu.activate).toHaveBeenCalledOnce();

	attachTerminal('s1', pane.terminalId);
	await vi.waitFor(() => expect(live.renderer).toBe('webgl'));
	expect(gpu.activate).toHaveBeenCalledTimes(2);
});
