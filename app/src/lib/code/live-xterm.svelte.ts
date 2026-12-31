import { Terminal } from '@xterm/xterm';
import { FitAddon } from '@xterm/addon-fit';
import { WebLinksAddon } from '@xterm/addon-web-links';
import { WebglAddon } from '@xterm/addon-webgl';
import { ImageAddon } from '@xterm/addon-image';
import { terminalWebSocketUrl } from '#lib/api/client.js';
import { joinLigatures, loadLigatureFont } from './ligatures.js';
import { decideReconnect } from './reconnect.js';
import { createReplayGate, type ReplaySize } from './replay-gate.js';
import { observeTerminalTheme, readTerminalTheme } from './theme.js';
import {
	onTerminalSettingsLoaded,
	terminalFontStack,
	terminalSettings,
	watchTerminalSettings
} from './terminal-settings.svelte.js';

function replaySize(cols: unknown, rows: unknown): ReplaySize | undefined {
	return Number.isInteger(cols) && Number.isInteger(rows)
		? { cols: cols as number, rows: rows as number }
		: undefined;
}

/** Owns one terminal's renderer and connection across pane mounts. */
export class LiveXterm {
	ready = $state(false);
	disconnected = $state(false);
	ligaturesJoined = $state(false);
	renderer = $state<'dom' | 'webgl'>('dom');

	#terminal: Terminal;
	#fit = new FitAddon();
	#image = new ImageAddon();
	#host: HTMLElement | undefined;
	#detach: (() => void) | undefined;
	#stopSettings: (() => void) | undefined;
	#stopConnection: (() => void) | undefined;
	#socket: WebSocket | undefined;
	#sentSize: ReplaySize | undefined;
	#lastFit: ReplaySize | undefined;
	#replaying = false;
	#disposed = false;
	#ligatureAlias = $state<string | null>(null);

	constructor(
		private readonly terminalId: string,
		private readonly onExit: (code: number | null) => void
	) {
		watchTerminalSettings();
		this.#terminal = new Terminal({
			scrollback: terminalSettings.scrollbackLines,
			theme: readTerminalTheme(terminalSettings.colors),
			fontFamily: terminalFontStack(terminalSettings.fontFamily),
			fontSize: terminalSettings.fontSize,
			fontWeightBold: terminalSettings.boldWeight,
			drawBoldTextInBrightColors: terminalSettings.brightBold,
			cursorBlink: true,
			screenReaderMode: terminalSettings.screenReader,
			allowProposedApi: true
		});
		this.#terminal.loadAddon(this.#fit);
		this.#terminal.loadAddon(new WebLinksAddon());
		this.#terminal.loadAddon(this.#image);
	}

	attach(host: HTMLElement): () => void {
		this.#detach?.();
		this.#host = host;
		const term = this.#terminal;
		const firstAttach = !term.element;
		if (term.element) {
			host.append(term.element);
			term.refresh(0, term.rows - 1);
		} else {
			term.open(host);
		}
		this.#fitAndResize();
		if (firstAttach) {
			this.#stopSettings = this.#watchSettings();
			onTerminalSettingsLoaded(() => this.#connectFirst());
		}
		const resizeObserver = new ResizeObserver(() => this.#fitAndResize());
		resizeObserver.observe(host);
		const stopRenderer = this.#watchRenderer();
		const detach = () => {
			if (this.#detach !== detach) return;
			this.#detach = undefined;
			this.#host = undefined;
			resizeObserver.disconnect();
			stopRenderer();
			term.element?.remove();
		};
		this.#detach = detach;
		return detach;
	}

	focus(): void {
		this.#terminal.focus();
	}

	dispose(): void {
		this.#disposed = true;
		this.#detach?.();
		this.#stopConnection?.();
		this.#stopSettings?.();
		this.#terminal.dispose();
	}

	/** The saved line limit must be set before the replay, which would drop older lines. */
	#connectFirst(): void {
		if (this.#disposed) return;
		this.#terminal.options.scrollback = terminalSettings.scrollbackLines;
		this.reconnect();
	}

	#sendResize(): void {
		const ws = this.#socket;
		if (ws?.readyState !== WebSocket.OPEN) return;
		const { cols, rows } = this.#terminal;
		if (this.#sentSize?.cols === cols && this.#sentSize.rows === rows) return;
		ws.send(JSON.stringify({ type: 'resize', cols, rows }));
		this.#sentSize = { cols, rows };
	}

	#fitAndResize(): void {
		const host = this.#host;
		if (!host || this.#replaying || host.clientWidth < 16 || host.clientHeight < 16) return;
		try {
			this.#fit.fit();
			this.#lastFit = { cols: this.#terminal.cols, rows: this.#terminal.rows };
			this.#sendResize();
		} catch {
			/* Ignore transient zero-size layout measurements. */
		}
	}

	#watchSettings(): () => void {
		const term = this.#terminal;
		const updateTheme = () => (term.options.theme = readTerminalTheme(terminalSettings.colors));
		const stopTheme = observeTerminalTheme(updateTheme);
		const stopEffects = $effect.root(() => {
			$effect(() => {
				updateTheme();
			});

			$effect(() => {
				term.options.fontFamily = terminalFontStack(
					terminalSettings.fontFamily,
					this.#ligatureAlias
				);
				term.options.fontSize = terminalSettings.fontSize;
				term.options.fontWeightBold = terminalSettings.boldWeight;
				this.#fitAndResize();
			});

			$effect(() => {
				term.options.drawBoldTextInBrightColors = terminalSettings.brightBold;
			});

			$effect(() => {
				term.options.scrollback = terminalSettings.scrollbackLines;
			});

			$effect(() => {
				term.options.screenReaderMode = terminalSettings.screenReader;
			});

			$effect(() => {
				const family = terminalSettings.fontFamily;
				const boldWeight = terminalSettings.boldWeight;
				const element = term.element!;
				const enabled = terminalSettings.ligatures && family !== null;
				element.style.fontVariantLigatures = enabled ? '' : 'none';
				element.style.fontFeatureSettings = enabled ? '"calt" 1, "liga" 1' : '';
				if (!enabled) return;
				let cancelled = false;
				let undo: (() => void) | undefined;
				void loadLigatureFont(family, boldWeight).then((font) => {
					if (cancelled || !font) return;
					this.#ligatureAlias = font.alias;
					undo = joinLigatures(term, font);
					this.ligaturesJoined = true;
				});
				return () => {
					cancelled = true;
					undo?.();
					this.#ligatureAlias = null;
					this.ligaturesJoined = false;
				};
			});
		});
		return () => {
			stopTheme();
			stopEffects();
		};
	}

	#watchRenderer(): () => void {
		return $effect.root(() => {
			$effect(() => {
				if (!terminalSettings.gpuRendering) return;
				let webgl: WebglAddon | undefined;
				const fallback = () => {
					webgl?.dispose();
					webgl = undefined;
					this.renderer = 'dom';
				};
				try {
					webgl = new WebglAddon();
					webgl.onContextLoss(fallback);
					this.#terminal.loadAddon(webgl);
					this.renderer = 'webgl';
				} catch {
					fallback();
				}
				return fallback;
			});
		});
	}

	reconnect(): void {
		this.#stopConnection?.();
		this.ready = false;
		this.disconnected = false;
		const term = this.#terminal;
		const encoder = new TextEncoder();
		let disposed = false;
		let retryTimer: ReturnType<typeof setTimeout> | undefined;
		let attempt = 0;
		let lagCloses = 0;
		let everOpened = false;
		let exited = false;
		let gate: ReturnType<typeof createReplayGate> | undefined;

		const connect = () => {
			gate?.dispose();
			this.#replaying = false;
			this.#sentSize = undefined;
			const ws = new WebSocket(terminalWebSocketUrl(this.terminalId, this.#lastFit));
			let closed = false;
			const current = () => !disposed && !closed && this.#socket === ws;
			gate = createReplayGate(term, () => {
				if (disposed || this.#socket !== ws) return;
				this.#replaying = false;
				if (this.#host) {
					this.#fitAndResize();
				} else if (this.#lastFit) {
					term.resize(this.#lastFit.cols, this.#lastFit.rows);
					this.#sendResize();
				}
				if (!closed) this.ready = true;
			});
			gate.reset(() => this.#image.reset());
			ws.binaryType = 'arraybuffer';
			this.#socket = ws;
			let openedAt: number | null = null;

			ws.addEventListener('open', () => {
				if (!current()) return;
				openedAt = Date.now();
				everOpened = true;
				this.#fitAndResize();
			});

			ws.addEventListener('message', (event) => {
				if (!current()) return;
				if (event.data instanceof ArrayBuffer) {
					gate?.write(new Uint8Array(event.data));
					return;
				}
				if (typeof event.data !== 'string') return;
				let payload: {
					type?: string;
					code?: unknown;
					cols?: unknown;
					rows?: unknown;
					undelivered?: unknown;
				} | null;
				try {
					payload = JSON.parse(event.data);
				} catch {
					return;
				}
				if (payload?.type === 'replay-start') {
					this.#replaying = true;
					gate?.start(replaySize(payload.cols, payload.rows), payload.undelivered === true);
				} else if (payload?.type === 'replay-size')
					gate?.resize(replaySize(payload.cols, payload.rows));
				else if (payload?.type === 'replay-end') gate?.end();
				else if (payload?.type === 'replay-settled') gate?.settle();
				else if (payload?.type === 'exit') {
					exited = true;
					term.options.cursorBlink = false;
					gate?.write('\x1b[?25l');
					this.onExit(typeof payload.code === 'number' ? payload.code : null);
				}
			});

			ws.addEventListener('close', (event) => {
				if (!current()) return;
				closed = true;
				if (!exited) gate?.dispose();
				this.ready = false;
				const decision = decideReconnect({
					exited,
					everOpened,
					attempt,
					openForMs: openedAt === null ? null : Date.now() - openedAt,
					closeCode: event.code,
					lagCloses
				});
				if (decision.kind === 'retry') {
					attempt = decision.attempt;
					lagCloses = decision.lagCloses;
					retryTimer = setTimeout(connect, decision.delayMs);
				} else if (decision.kind === 'disconnected') {
					this.disconnected = true;
				}
			});
		};

		connect();
		const sendInput = (encode: (data: string) => Uint8Array<ArrayBuffer>) => (data: string) => {
			const ws = this.#socket;
			if (!disposed && gate?.allowsInput && ws?.readyState === WebSocket.OPEN) {
				ws.send(encode(data));
			}
		};
		const onData = term.onData(sendInput((data) => encoder.encode(data)));
		const onBinary = term.onBinary(
			sendInput((data) => Uint8Array.from(data, (c) => c.charCodeAt(0)))
		);

		this.#stopConnection = () => {
			disposed = true;
			clearTimeout(retryTimer);
			gate?.dispose();
			onData.dispose();
			onBinary.dispose();
			const ws = this.#socket;
			this.#socket = undefined;
			if (ws && ws.readyState < WebSocket.CLOSING) ws.close();
		};
	}
}
