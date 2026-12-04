<script lang="ts">
	import '@xterm/xterm/css/xterm.css';
	import { onMount } from 'svelte';
	import { Terminal } from '@xterm/xterm';
	import { FitAddon } from '@xterm/addon-fit';
	import { WebLinksAddon } from '@xterm/addon-web-links';
	import { WebglAddon } from '@xterm/addon-webgl';
	import { X } from '@lucide/svelte';
	import { terminalWebSocketUrl } from '#lib/api/client.js';
	import { cn } from '#lib/utils.js';
	import { paneLabel, type CodePaneState } from './layout.js';
	import { joinLigatures, loadLigatureFont } from './ligatures.js';
	import { decideReconnect } from './reconnect.js';
	import { createReplayGate, type ReplaySize } from './replay-gate.js';
	import { observeTerminalTheme, readTerminalTheme } from './theme.js';
	import {
		terminalFontStack,
		terminalSettings,
		watchTerminalSettings
	} from './terminal-settings.svelte.js';

	let {
		pane,
		split,
		onclose,
		onexited,
		ondismissnotice
	}: {
		pane: CodePaneState;
		split: boolean;
		onclose: () => void;
		onexited?: (code: number | null) => void;
		ondismissnotice?: () => void;
	} = $props();

	let paneElement = $state<HTMLDivElement | null>(null);
	let host = $state<HTMLDivElement | null>(null);
	let terminal = $state.raw<Terminal>();
	let fitAddon = $state.raw<FitAddon>();
	let ready = $state(false);
	let socket = $state.raw<WebSocket>();
	let disconnected = $state(false);
	let reconnectRequests = $state(0);
	let ligatureAlias = $state<string | null>(null);
	let ligaturesJoined = $state(false);
	let renderer = $state<'dom' | 'webgl'>('dom');
	let replaying = false;
	const terminalId = $derived(pane.terminalId);

	function sendResize(term: Terminal, ws: WebSocket | undefined) {
		if (!ws || ws.readyState !== WebSocket.OPEN) return;
		ws.send(JSON.stringify({ type: 'resize', cols: term.cols, rows: term.rows }));
	}

	function replaySize(cols: unknown, rows: unknown): ReplaySize | undefined {
		return Number.isInteger(cols) && Number.isInteger(rows)
			? { cols: cols as number, rows: rows as number }
			: undefined;
	}

	function fitAndResize() {
		if (!host || !terminal || !fitAddon) return;
		if (replaying || host.clientWidth < 16 || host.clientHeight < 16) return;
		try {
			fitAddon.fit();
			sendResize(terminal, socket);
		} catch {
			/* Ignore transient zero-size layout measurements. */
		}
	}

	onMount(() => {
		if (!host) return;
		watchTerminalSettings();
		const term = new Terminal({
			scrollback: 10_000,
			theme: readTerminalTheme(terminalSettings.colors),
			fontFamily: terminalFontStack(terminalSettings.fontFamily),
			fontSize: terminalSettings.fontSize,
			cursorBlink: true,
			screenReaderMode: true,
			allowProposedApi: true
		});
		const fit = new FitAddon();
		term.loadAddon(fit);
		term.loadAddon(new WebLinksAddon());
		term.open(host);

		terminal = term;
		fitAddon = fit;
		fitAndResize();

		const resizeObserver = new ResizeObserver(() => fitAndResize());
		resizeObserver.observe(host);
		const keepKeys = (event: KeyboardEvent) => event.stopPropagation();
		const focusOnPress = () => term.focus();
		paneElement?.addEventListener('keydown', keepKeys);
		paneElement?.addEventListener('pointerdown', focusOnPress);
		const stopTheme = observeTerminalTheme(() => {
			term.options.theme = readTerminalTheme(terminalSettings.colors);
		});

		return () => {
			stopTheme();
			paneElement?.removeEventListener('keydown', keepKeys);
			paneElement?.removeEventListener('pointerdown', focusOnPress);
			resizeObserver.disconnect();
			term.dispose();
			terminal = undefined;
			fitAddon = undefined;
		};
	});

	$effect(() => {
		const term = terminal;
		if (term) term.options.theme = readTerminalTheme(terminalSettings.colors);
	});

	$effect(() => {
		const term = terminal;
		if (!term || !terminalSettings.gpuRendering) return;
		let webgl: WebglAddon | undefined;
		try {
			webgl = new WebglAddon();
			webgl.onContextLoss(() => {
				webgl?.dispose();
				webgl = undefined;
				renderer = 'dom';
			});
			term.loadAddon(webgl);
			renderer = 'webgl';
		} catch {
			webgl?.dispose();
			webgl = undefined;
		}
		return () => {
			webgl?.dispose();
			renderer = 'dom';
		};
	});

	$effect(() => {
		const term = terminal;
		if (!term) return;
		term.options.fontFamily = terminalFontStack(terminalSettings.fontFamily, ligatureAlias);
		term.options.fontSize = terminalSettings.fontSize;
		fitAndResize();
	});

	$effect(() => {
		const term = terminal;
		const family = terminalSettings.fontFamily;
		if (!term?.element) return;
		const on = terminalSettings.ligatures && family !== null;
		term.element.style.fontVariantLigatures = on ? '' : 'none';
		term.element.style.fontFeatureSettings = on ? '"calt" 1, "liga" 1' : '';
		if (!on) return;
		let cancelled = false;
		let undo: (() => void) | undefined;
		void loadLigatureFont(family!).then((font) => {
			if (cancelled || !font) return;
			ligatureAlias = font.alias;
			undo = joinLigatures(term, font);
			ligaturesJoined = true;
		});
		return () => {
			cancelled = true;
			undo?.();
			ligatureAlias = null;
			ligaturesJoined = false;
		};
	});

	$effect(() => {
		const term = terminal;
		const id = terminalId;
		void reconnectRequests;
		ready = false;
		disconnected = false;
		replaying = false;
		if (!term || !id) {
			socket = undefined;
			return;
		}

		const encoder = new TextEncoder();
		let disposed = false;
		let ws: WebSocket | undefined;
		let retryTimer: ReturnType<typeof setTimeout> | undefined;
		let attempt = 0;
		let lagCloses = 0;
		let everOpened = false;
		let exited = false;
		let gate = createReplayGate(term, () => undefined);

		const finishReplay = () => {
			replaying = false;
			fitAndResize();
			ready = true;
		};

		const connect = () => {
			replaying = false;
			term.reset();
			const next = new WebSocket(terminalWebSocketUrl(id));
			let closed = false;
			const current = () => !disposed && !closed && ws === next;
			gate = createReplayGate(term, () => {
				if (current()) finishReplay();
			});
			next.binaryType = 'arraybuffer';
			ws = next;
			socket = next;

			let openedAt: number | null = null;

			next.addEventListener('open', () => {
				if (disposed || ws !== next) {
					next.close();
					return;
				}
				openedAt = Date.now();
				everOpened = true;
				fitAndResize();
				sendResize(term, next);
			});

			next.addEventListener('message', (event) => {
				if (disposed || ws !== next) return;
				if (event.data instanceof ArrayBuffer) {
					term.write(new Uint8Array(event.data));
					return;
				}
				if (typeof event.data === 'string') {
					try {
						const payload = JSON.parse(event.data) as {
							type?: string;
							code?: unknown;
							cols?: unknown;
							rows?: unknown;
							undelivered?: unknown;
						};
						if (payload.type === 'replay-start') {
							replaying = true;
							gate.start(replaySize(payload.cols, payload.rows), payload.undelivered === true);
						} else if (payload.type === 'replay-end') gate.end();
						else if (payload.type === 'replay-settled') {
							gate.settle();
						} else if (payload.type === 'exit') {
							exited = true;
							term.options.cursorBlink = false;
							term.write('\x1b[?25l');
							onexited?.(typeof payload.code === 'number' ? payload.code : null);
						}
					} catch {
						/* Ignore malformed text control frames. */
					}
				}
			});

			next.addEventListener('close', (event) => {
				closed = true;
				if (disposed || ws !== next) return;
				ready = false;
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
					disconnected = true;
				}
			});
		};

		connect();

		const onData = term.onData((data) => {
			if (!disposed && gate.allowsInput && ws?.readyState === WebSocket.OPEN) {
				ws.send(encoder.encode(data));
			}
		});
		const onBinary = term.onBinary((data) => {
			if (!disposed && gate.allowsInput && ws?.readyState === WebSocket.OPEN) {
				ws.send(Uint8Array.from(data, (char) => char.charCodeAt(0)));
			}
		});

		return () => {
			disposed = true;
			ready = false;
			clearTimeout(retryTimer);
			if (socket === ws) socket = undefined;
			onData.dispose();
			onBinary.dispose();
			if (ws?.readyState === WebSocket.OPEN) ws.close();
		};
	});
</script>

<div
	class="group relative flex h-full min-h-0 min-w-0 flex-col overflow-hidden bg-background"
	style:background-color={terminalSettings.colors?.background}
	data-testid="code-pane"
>
	{#if pane.notice}
		<div
			role="status"
			data-testid="code-pane-notice"
			class="flex shrink-0 items-center justify-between gap-2 border-b bg-muted px-3 py-1 text-xs text-muted-foreground"
		>
			<span>{pane.notice}</span>
			<button
				type="button"
				data-testid="code-pane-notice-dismiss"
				aria-label="Dismiss notice"
				class="hover:text-foreground"
				onclick={ondismissnotice}
			>
				<X class="size-3.5" aria-hidden="true" />
			</button>
		</div>
	{/if}
	<div class="relative min-h-0 flex-1">
		<div
			class="h-full overflow-hidden p-1.5"
			bind:this={paneElement}
			data-terminal-pane
			data-pane-id={pane.id}
			data-terminal-ready={ready ? 'true' : undefined}
			data-terminal-ligatures={ligaturesJoined ? 'true' : undefined}
			data-terminal-renderer={renderer}
			aria-label={`${paneLabel(pane.kind)} terminal`}
		>
			<div bind:this={host} class="h-full w-full"></div>
		</div>
		{#if split || pane.exited}
			<button
				type="button"
				data-testid="code-pane-close"
				aria-label={`Close ${paneLabel(pane.kind)} pane`}
				class={cn(
					'absolute top-1.5 right-3 flex size-5 items-center justify-center rounded bg-muted/80 text-muted-foreground transition-opacity hover:bg-accent hover:text-foreground focus-visible:opacity-100',
					pane.exited
						? 'opacity-100'
						: 'opacity-0 group-focus-within:opacity-100 group-hover:opacity-100'
				)}
				onclick={onclose}
			>
				<X class="size-3.5" aria-hidden="true" />
			</button>
		{/if}
	</div>
	{#if pane.terminalId && !ready && !disconnected && !pane.exited}
		<span
			data-testid="code-pane-connecting"
			class="pointer-events-none absolute right-3 bottom-1.5 rounded bg-muted/80 px-1.5 py-0.5 text-[10px] text-muted-foreground"
		>
			Connecting…
		</span>
	{/if}
	{#if disconnected && !pane.exited}
		<div
			data-testid="code-pane-disconnected"
			class="absolute right-3 bottom-1.5 flex items-center gap-1.5 rounded bg-muted/90 px-1.5 py-0.5 text-[10px] text-muted-foreground"
		>
			<span>Disconnected</span>
			<button
				type="button"
				data-testid="code-pane-reconnect"
				class="underline hover:text-foreground"
				onclick={() => reconnectRequests++}
			>
				Reconnect
			</button>
		</div>
	{/if}
	{#if pane.exited}
		<span
			data-testid="code-pane-exited"
			class="pointer-events-none absolute right-3 bottom-1.5 rounded bg-muted/80 px-1.5 py-0.5 text-[10px] text-muted-foreground"
		>
			Exited{pane.exitCode !== null && pane.exitCode !== undefined ? ` (${pane.exitCode})` : ''}
		</span>
	{/if}
</div>
