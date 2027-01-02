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
import {
	terminalSettings,
	watchTerminalSettings,
	onTerminalSettingsLoaded
} from './terminal-settings.svelte.js';

vi.mock('#lib/api/client.js', async (importOriginal) => ({
	...(await importOriginal<typeof import('#lib/api/client.js')>()),
	getSettings: vi.fn(),
	reconcileCodeSession: vi.fn()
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

	constructor(readonly url: string) {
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

beforeEach(async () => {
	TestSocket.instances = [];
	vi.stubGlobal('WebSocket', TestSocket);
	vi.mocked(getSettings).mockResolvedValue({} as never);
	vi.mocked(reconcileCodeSession).mockReset().mockResolvedValue({ layout: {}, panes: [] });
	gpu.activate.mockClear();
	gpu.dispose.mockClear();
	watchTerminalSettings();
	await new Promise<void>(onTerminalSettingsLoaded);
});

afterEach(() => {
	for (const cleanup of cleanups.splice(0).reverse()) cleanup();
	terminalSettings.screenReader = false;
	terminalSettings.gpuRendering = false;
	terminalSettings.boldWeight = 700;
	terminalSettings.brightBold = true;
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

test('the_socket_connects_at_the_fitted_size_and_refits_after_replay_while_detached', async () => {
	const host = document.createElement('div');
	host.style.width = '400px';
	host.style.height = '300px';
	document.body.append(host);
	const live = new LiveXterm('narrow-pane', vi.fn());
	const resize = vi.spyOn(Terminal.prototype, 'resize');
	const detach = live.attach(host);
	cleanups.push(() => {
		live.dispose();
		host.remove();
	});

	const [cols, rows] = resize.mock.lastCall!;
	expect(cols).toBeLessThan(80);
	const socket = TestSocket.instances[0]!;
	const url = new URL(socket.url);
	expect(url.searchParams.get('cols')).toBe(String(cols));
	expect(url.searchParams.get('rows')).toBe(String(rows));

	detach();
	socket.open();
	expect(socket.send).not.toHaveBeenCalled();
	socket.receive({ type: 'replay-start', cols: 80, rows, undelivered: false });
	await vi.waitFor(() => expect(resize).toHaveBeenLastCalledWith(80, rows));
	socket.receive({ type: 'replay-end' });
	await vi.waitFor(() => expect(live.ready).toBe(true));
	expect(resize).toHaveBeenLastCalledWith(cols, rows);
	expect(socket.send).toHaveBeenCalledExactlyOnceWith(
		JSON.stringify({ type: 'resize', cols, rows })
	);
});

test('replayed_output_is_laid_out_at_the_size_it_was_written_for', async () => {
	const { live, element } = attachTerminal('s1', startSession().terminalId);
	const socket = TestSocket.instances[0]!;
	const send = (text: string) => socket.receive(new TextEncoder().encode(text).buffer);
	socket.open();
	socket.receive({ type: 'replay-start', cols: 60, rows: 24 });
	send('kept-output\r\n' + 'p'.repeat(30));
	socket.receive({ type: 'replay-size', cols: 20, rows: 24 });
	// A shell redrawing a prompt that takes two rows at this width: up one, clear, print it again.
	send('\r\n\x1b[A\r\x1b[J' + 'q'.repeat(30));
	socket.receive({ type: 'replay-end' });
	await vi.waitFor(() => expect(live.ready).toBe(true));
	await vi.waitFor(() => {
		const text = element.querySelector('.xterm-rows')?.textContent;
		expect(text).toContain('kept-output');
		expect(text).toContain('q'.repeat(20));
		expect(text).not.toContain('ppp');
	});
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

test('viewing_a_third_session_evicts_the_least_recently_viewed_unmounted_sessions_xterms', () => {
	const open = (id: string) => {
		const pane = startSession(id);
		const unmount = mountCodeSession(id);
		const { detach } = attachTerminal(id, pane.terminalId);
		return () => {
			detach();
			unmount();
		};
	};
	open('s1')();
	open('s2')();
	mountCodeSession('s1')();
	const unmountLast = open('s3');

	expectClosed(TestSocket.instances[1]!);
	expect(getLiveCodeSession('s2')).toBeDefined();
	for (const i of [0, 2]) {
		expect(TestSocket.instances[i]!.close).not.toHaveBeenCalled();
	}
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

test('bold_settings_change_the_color_of_bold_text_in_an_open_terminal', async () => {
	const { live, element } = attachTerminal('s1', startSession().terminalId);
	const socket = TestSocket.instances[0]!;
	socket.open();
	socket.receive({ type: 'replay-start', cols: 80, rows: 24 });
	socket.receive(new TextEncoder().encode('\x1b[1;31mbold red').buffer);
	socket.receive({ type: 'replay-end' });
	await vi.waitFor(() => expect(live.ready).toBe(true));
	await vi.waitFor(() =>
		expect(element.querySelector('.xterm-bold.xterm-fg-9')?.textContent).toBe('bold red')
	);
	terminalSettings.brightBold = false;
	terminalSettings.boldWeight = 600;
	await vi.waitFor(() => {
		const text = element.querySelector('.xterm-bold.xterm-fg-1');
		expect(text?.textContent).toBe('bold red');
		expect(getComputedStyle(text!).fontWeight).toBe('600');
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

async function solidPngBase64(color: string, size = 16): Promise<{ size: number; base64: string }> {
	const canvas = document.createElement('canvas');
	canvas.width = size;
	canvas.height = size;
	const ctx = canvas.getContext('2d')!;
	ctx.fillStyle = color;
	ctx.fillRect(0, 0, size, size);
	const blob = await new Promise<Blob>((resolve, reject) =>
		canvas.toBlob((value) => (value ? resolve(value) : reject(new Error('PNG export failed'))))
	);
	const bytes = new Uint8Array(await blob.arrayBuffer());
	let binary = '';
	for (const byte of bytes) binary += String.fromCharCode(byte);
	return { size: bytes.length, base64: btoa(binary) };
}

function imageLayerColors(element: Element) {
	const canvas = element.querySelector<HTMLCanvasElement>('.xterm-image-layer-top');
	const ctx = canvas?.getContext('2d');
	if (!canvas || !ctx || canvas.width === 0 || canvas.height === 0) {
		return { red: false, green: false, blue: false, anyOpaque: false };
	}
	const { data } = ctx.getImageData(0, 0, canvas.width, canvas.height);
	let red = false;
	let green = false;
	let blue = false;
	let anyOpaque = false;
	for (let i = 0; i < data.length; i += 4) {
		const r = data[i]!;
		const g = data[i + 1]!;
		const b = data[i + 2]!;
		const a = data[i + 3]!;
		if (a > 200) {
			anyOpaque = true;
			if (r > 180 && g < 80 && b < 80) red = true;
			if (g > 180 && r < 80 && b < 80) green = true;
			if (b > 180 && r < 80 && g < 80) blue = true;
		}
	}
	return { red, green, blue, anyOpaque };
}

function attachSizedTerminal(sessionId: string, terminalId: string) {
	const host = document.createElement('div');
	host.style.width = '800px';
	host.style.height = '600px';
	document.body.append(host);
	const live = getLiveXterm(sessionId, terminalId, LiveXterm);
	const detach = live.attach(host);
	cleanups.push(() => {
		detach();
		host.remove();
	});
	return { live, detach, host, element: host.querySelector('.xterm')! };
}

test('sixel_iip_and_kitty_direct_images_render_on_the_image_layer', async () => {
	const { live, element } = attachSizedTerminal('s1', startSession().terminalId);
	const socket = TestSocket.instances[0]!;
	const green = await solidPngBase64('#00ff00');
	const blue = await solidPngBase64('#0000ff');
	const encoder = new TextEncoder();
	socket.open();
	socket.receive({ type: 'replay-start', cols: 80, rows: 24 });
	socket.receive({ type: 'replay-end' });
	await vi.waitFor(() => expect(live.ready).toBe(true));

	const sixel = '\x1bP0;1;q"1;1;24;24#1;2;100;0;0#1!24~-!24~-!24~-!24~\x1b\\\r\n';
	const iip = `\x1b]1337;File=inline=1;size=${green.size}:${green.base64}\x07\r\n`;
	const kitty = `\x1b_Ga=T,f=100,i=1,q=2;${blue.base64}\x1b\\\r\n`;
	socket.receive(encoder.encode(sixel + iip + kitty).buffer);

	await vi.waitFor(() => {
		expect(imageLayerColors(element)).toMatchObject({ red: true, green: true, blue: true });
	});
});

test('image_protocol_queries_are_suppressed_during_replay_and_answered_when_live', async () => {
	const { live } = attachSizedTerminal('s1', startSession().terminalId);
	const socket = TestSocket.instances[0]!;
	const encoder = new TextEncoder();
	const binaryReplies = () =>
		socket.send.mock.calls
			.map(([data]) => data)
			.filter((data): data is Uint8Array => data instanceof Uint8Array)
			.map((data) => new TextDecoder().decode(data));

	socket.open();
	socket.receive({ type: 'replay-start', cols: 80, rows: 24 });
	socket.receive(encoder.encode('\x1b[c\x1b_Ga=q,i=7;\x1b\\').buffer);
	socket.receive({ type: 'replay-end' });
	await vi.waitFor(() => expect(live.ready).toBe(true));
	expect(binaryReplies()).toEqual([]);

	socket.receive(encoder.encode('\x1b[c\x1b_Ga=q,i=7;\x1b\\').buffer);
	await vi.waitFor(() => {
		const replies = binaryReplies();
		expect(replies).toContain('\x1b[?62;4;9;22c');
		expect(replies).toContain('\x1b_Gi=7;OK\x1b\\');
	});
});

test('rendered_images_survive_detach_and_reattach_and_clear_on_reconnect', async () => {
	const pane = startSession();
	const { live, detach, host, element } = attachSizedTerminal('s1', pane.terminalId);
	const socket = TestSocket.instances[0]!;
	const green = await solidPngBase64('#00ff00');
	socket.open();
	socket.receive({ type: 'replay-start', cols: 80, rows: 24 });
	socket.receive({ type: 'replay-end' });
	await vi.waitFor(() => expect(live.ready).toBe(true));
	socket.receive(
		new TextEncoder().encode(`\x1b]1337;File=inline=1;size=${green.size}:${green.base64}\x07`)
			.buffer
	);
	await vi.waitFor(() => expect(imageLayerColors(element).green).toBe(true));

	detach();
	const reattach = live.attach(host);
	cleanups.push(reattach);
	expect(imageLayerColors(element).green).toBe(true);

	live.reconnect();
	await vi.waitFor(() => expect(imageLayerColors(element).anyOpaque).toBe(false));
});

test('reconnect_clears_transmit_only_kitty_images', async () => {
	const pane = startSession();
	const { live, element } = attachSizedTerminal('s1', pane.terminalId);
	const firstSocket = TestSocket.instances[0]!;
	const blue = await solidPngBase64('#0000ff');
	const encoder = new TextEncoder();
	const binaryReplies = (socket: TestSocket) =>
		socket.send.mock.calls
			.map(([data]) => data)
			.filter((data): data is Uint8Array => data instanceof Uint8Array)
			.map((data) => new TextDecoder().decode(data));

	firstSocket.open();
	firstSocket.receive({ type: 'replay-start', cols: 80, rows: 24 });
	firstSocket.receive({ type: 'replay-end' });
	await vi.waitFor(() => expect(live.ready).toBe(true));

	firstSocket.receive(encoder.encode(`\x1b_Ga=t,f=100,i=42;${blue.base64}\x1b\\`).buffer);
	await vi.waitFor(() => expect(binaryReplies(firstSocket)).toContain('\x1b_Gi=42;OK\x1b\\'));

	live.reconnect();
	const secondSocket = TestSocket.instances[1]!;
	secondSocket.open();
	secondSocket.receive({ type: 'replay-start', cols: 80, rows: 24 });
	secondSocket.receive({ type: 'replay-end' });
	await vi.waitFor(() => expect(live.ready).toBe(true));

	secondSocket.receive(encoder.encode('\x1b_Ga=p,i=42;\x1b\\').buffer);
	await vi.waitFor(() =>
		expect(binaryReplies(secondSocket)).toContain('\x1b_Gi=42;ENOENT:image not found\x1b\\')
	);
	expect(imageLayerColors(element).anyOpaque).toBe(false);
});

test('reconnect_resets_an_interrupted_osc_image_so_the_next_prompt_is_visible', async () => {
	const pane = startSession();
	const { live, element } = attachSizedTerminal('s1', pane.terminalId);
	const firstSocket = TestSocket.instances[0]!;
	const encoder = new TextEncoder();
	firstSocket.open();
	firstSocket.receive({ type: 'replay-start', cols: 80, rows: 24 });
	firstSocket.receive({ type: 'replay-end' });
	await vi.waitFor(() => expect(live.ready).toBe(true));

	firstSocket.receive(encoder.encode('\x1b]1337;File=inline=1;size=100:AAAA').buffer);
	live.reconnect();
	const secondSocket = TestSocket.instances[1]!;
	secondSocket.open();
	secondSocket.receive({ type: 'replay-start', cols: 80, rows: 24 });
	secondSocket.receive(encoder.encode('prompt$ ').buffer);
	secondSocket.receive({ type: 'replay-end' });

	await vi.waitFor(() => expect(live.ready).toBe(true));
	await vi.waitFor(() =>
		expect(element.querySelector('.xterm-rows')?.textContent).toContain('prompt$ ')
	);
});

test('replay_resize_waits_for_async_image_decoding_before_resizing', async () => {
	const { live, element } = attachSizedTerminal('s1', startSession().terminalId);
	const socket = TestSocket.instances[0]!;
	const green = await solidPngBase64('#00ff00');
	const encoder = new TextEncoder();
	const resize = vi.spyOn(Terminal.prototype, 'resize');

	socket.open();
	socket.receive({ type: 'replay-start', cols: 60, rows: 24 });
	socket.receive(
		encoder.encode(
			`\x1b]1337;File=inline=1;size=${green.size}:${green.base64}\x07\r\n` + 'p'.repeat(30)
		).buffer
	);
	socket.receive({ type: 'replay-size', cols: 20, rows: 24 });
	expect(resize.mock.calls).not.toContainEqual([20, 24]);

	socket.receive(encoder.encode('\r\n\x1b[A\r\x1b[J' + 'q'.repeat(30)).buffer);
	socket.receive({ type: 'replay-end' });
	await vi.waitFor(() => expect(live.ready).toBe(true));
	expect(resize.mock.calls).toContainEqual([20, 24]);
	await vi.waitFor(() => {
		expect(imageLayerColors(element).green).toBe(true);
		const text = element.querySelector('.xterm-rows')?.textContent;
		expect(text).toContain('q'.repeat(20));
		expect(text).not.toContain('ppp');
	});
});

test('a_nonzero_exit_drains_queued_output_and_hides_the_cursor_after_close', async () => {
	const host = document.createElement('div');
	host.style.width = '800px';
	host.style.height = '600px';
	document.body.append(host);
	const onExit = vi.fn();
	const live = new LiveXterm('exit-drain', onExit);
	const detach = live.attach(host);
	cleanups.push(() => {
		detach();
		live.dispose();
		host.remove();
	});
	const element = host.querySelector('.xterm')!;
	const socket = TestSocket.instances[0]!;
	const green = await solidPngBase64('#00ff00');
	const encoder = new TextEncoder();

	const resize = vi.spyOn(Terminal.prototype, 'resize');
	socket.open();
	socket.receive({ type: 'replay-start', cols: 60, rows: 24 });
	socket.receive(
		encoder.encode(`\x1b]1337;File=inline=1;size=${green.size}:${green.base64}\x07`).buffer
	);
	socket.receive({ type: 'replay-size', cols: 20, rows: 24 });
	socket.receive(encoder.encode('fatal error\r\n').buffer);
	socket.receive({ type: 'replay-end' });
	socket.receive({ type: 'exit', code: 3 });
	socket.close();

	expect(onExit).toHaveBeenCalledWith(3);
	await vi.waitFor(() => {
		expect(element.querySelector('.xterm-rows')?.textContent).toContain('fatal error');
		expect(element.querySelectorAll('[class*="xterm-cursor"]')).toHaveLength(0);
		expect(resize.mock.lastCall?.[0]).toBeGreaterThan(20);
	});
	expect(live.ready).toBe(false);
});

function imageLayerBands(element: Element) {
	const canvas = element.querySelector<HTMLCanvasElement>('.xterm-image-layer-top');
	const ctx = canvas?.getContext('2d');
	type Band = { minY: number; maxY: number };
	const result: { red: Band | null; green: Band | null; blue: Band | null } = {
		red: null,
		green: null,
		blue: null
	};
	if (!canvas || !ctx || canvas.width === 0 || canvas.height === 0) return result;
	const { data, width, height } = ctx.getImageData(0, 0, canvas.width, canvas.height);
	const record = (key: keyof typeof result, y: number) => {
		const band = result[key];
		result[key] = band
			? { minY: Math.min(band.minY, y), maxY: Math.max(band.maxY, y) }
			: { minY: y, maxY: y };
	};
	for (let y = 0; y < height; y++) {
		for (let x = 0; x < width; x++) {
			const i = (y * width + x) * 4;
			if (data[i + 3]! <= 200) continue;
			const r = data[i]!;
			const g = data[i + 1]!;
			const b = data[i + 2]!;
			if (r > 180 && g < 80 && b < 80) record('red', y);
			else if (g > 180 && r < 80 && b < 80) record('green', y);
			else if (b > 180 && r < 80 && g < 80) record('blue', y);
		}
	}
	return result;
}

test('replaying_sixel_iip_and_kitty_immediately_after_connect_at_a_new_size_renders_all_three_in_order', async () => {
	const { live, element } = attachSizedTerminal('s1', startSession().terminalId);
	const socket = TestSocket.instances[0]!;
	const green = await solidPngBase64('#00ff00', 24);
	const blue = await solidPngBase64('#0000ff', 24);
	const encoder = new TextEncoder();

	socket.open();
	socket.receive({ type: 'replay-start', cols: 60, rows: 24 });
	const sixel = '\x1bP0;1;q"1;1;24;24#1;2;100;0;0#1!24~-!24~-!24~-!24~\x1b\\\r\n';
	const iip = `\x1b]1337;File=inline=1;size=${green.size}:${green.base64}\x07\r\n`;
	const kitty = `\x1b_Ga=T,f=100,i=1,q=2;${blue.base64}\x1b\\\r\n`;
	socket.receive(
		encoder.encode(`SIXEL\r\n${sixel}IIP\r\n${iip}KITTY\r\n${kitty}IMAGES-DONE\r\n`).buffer
	);
	socket.receive({ type: 'replay-end' });

	await vi.waitFor(() => expect(live.ready).toBe(true));
	await vi.waitFor(() => {
		const bands = imageLayerBands(element);
		expect(bands.red).not.toBeNull();
		expect(bands.green).not.toBeNull();
		expect(bands.blue).not.toBeNull();
		expect(bands.red!.maxY).toBeLessThan(bands.green!.minY);
		expect(bands.green!.maxY).toBeLessThan(bands.blue!.minY);
		const rows = Array.from(element.querySelectorAll('.xterm-rows > div'), (row) =>
			(row.textContent ?? '').trim()
		);
		const sixelRow = rows.indexOf('SIXEL');
		const iipRow = rows.indexOf('IIP');
		const kittyRow = rows.indexOf('KITTY');
		const doneRow = rows.indexOf('IMAGES-DONE');
		expect(sixelRow).toBeGreaterThanOrEqual(0);
		expect(iipRow - sixelRow).toBeGreaterThanOrEqual(3);
		expect(kittyRow - iipRow).toBeGreaterThanOrEqual(3);
		expect(doneRow - kittyRow).toBeGreaterThanOrEqual(3);
	});
});
