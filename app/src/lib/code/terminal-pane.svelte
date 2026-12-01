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
	import { observeTerminalTheme, readTerminalTheme } from './theme.js';
	import {
		terminalFontStack,
		terminalSettings,
		watchTerminalSettings
	} from './terminal-settings.svelte.js';

	/** The backend closes with this code when output outran the page; reattaching replays scrollback. */
	const LAGGED_CLOSE_CODE = 4001;

	let {
		pane,
		split,
		onclose,
		onexited
	}: {
		pane: CodePaneState;
		split: boolean;
		onclose: () => void;
		onexited?: (code: number | null) => void;
	} = $props();

	let paneElement = $state<HTMLDivElement | null>(null);
	let host = $state<HTMLDivElement | null>(null);
	let terminal = $state.raw<Terminal>();
	let fitAddon = $state.raw<FitAddon>();
	let ready = $state(false);
	let socket = $state.raw<WebSocket>();

	function sendResize(term: Terminal, ws: WebSocket | undefined) {
		if (!ws || ws.readyState !== WebSocket.OPEN) return;
		ws.send(JSON.stringify({ type: 'resize', cols: term.cols, rows: term.rows }));
	}

	function fitAndResize() {
		if (!host || !terminal || !fitAddon) return;
		if (host.clientWidth < 16 || host.clientHeight < 16) return;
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
			theme: readTerminalTheme(),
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

		let webgl: WebglAddon | null = null;
		try {
			webgl = new WebglAddon();
			webgl.onContextLoss(() => {
				webgl?.dispose();
				webgl = null;
			});
			term.loadAddon(webgl);
		} catch {
			webgl?.dispose();
			webgl = null;
		}

		terminal = term;
		fitAddon = fit;
		fitAndResize();

		const resizeObserver = new ResizeObserver(() => fitAndResize());
		resizeObserver.observe(host);
		const keepKeys = (event: KeyboardEvent) => event.stopPropagation();
		const focusOnPress = () => term.focus();
		paneElement?.addEventListener('keydown', keepKeys);
		paneElement?.addEventListener('pointerdown', focusOnPress);
		const stopTheme = observeTerminalTheme((theme) => {
			term.options.theme = theme;
		});

		return () => {
			stopTheme();
			paneElement?.removeEventListener('keydown', keepKeys);
			paneElement?.removeEventListener('pointerdown', focusOnPress);
			resizeObserver.disconnect();
			webgl?.dispose();
			term.dispose();
			terminal = undefined;
			fitAddon = undefined;
		};
	});

	$effect(() => {
		const term = terminal;
		if (!term) return;
		term.options.fontFamily = terminalFontStack(terminalSettings.fontFamily);
		term.options.fontSize = terminalSettings.fontSize;
		fitAndResize();
	});

	$effect(() => {
		const term = terminal;
		const terminalId = pane.terminalId;
		ready = false;
		if (!term || !terminalId) {
			socket = undefined;
			return;
		}

		const encoder = new TextEncoder();
		let disposed = false;
		let ws: WebSocket | undefined;

		const connect = () => {
			term.reset();
			const next = new WebSocket(terminalWebSocketUrl(terminalId));
			next.binaryType = 'arraybuffer';
			ws = next;
			socket = next;

			next.addEventListener('open', () => {
				if (disposed || ws !== next) {
					next.close();
					return;
				}
				fitAndResize();
				sendResize(term, next);
				ready = true;
			});

			next.addEventListener('message', (event) => {
				if (disposed || ws !== next) return;
				if (event.data instanceof ArrayBuffer) {
					term.write(new Uint8Array(event.data));
					return;
				}
				if (typeof event.data === 'string') {
					try {
						const payload = JSON.parse(event.data) as { type?: string; code?: unknown };
						if (payload.type === 'exit') {
							onexited?.(typeof payload.code === 'number' ? payload.code : null);
						}
					} catch {
						/* Ignore malformed text control frames. */
					}
				}
			});

			next.addEventListener('close', (event) => {
				if (disposed || ws !== next || event.code !== LAGGED_CLOSE_CODE) return;
				ready = false;
				connect();
			});
		};

		connect();

		const onData = term.onData((data) => {
			if (!disposed && ws?.readyState === WebSocket.OPEN) ws.send(encoder.encode(data));
		});
		const onBinary = term.onBinary((data) => {
			if (!disposed && ws?.readyState === WebSocket.OPEN) {
				ws.send(Uint8Array.from(data, (char) => char.charCodeAt(0)));
			}
		});

		return () => {
			disposed = true;
			ready = false;
			if (socket === ws) socket = undefined;
			onData.dispose();
			onBinary.dispose();
			if (ws?.readyState === WebSocket.OPEN) ws.close();
		};
	});
</script>

<div
	class="group relative h-full min-h-0 min-w-0 overflow-hidden bg-background"
	data-testid="code-pane"
>
	<div
		class="h-full min-h-0 overflow-hidden p-1.5"
		bind:this={paneElement}
		data-terminal-pane
		data-pane-id={pane.id}
		data-terminal-ready={ready ? 'true' : undefined}
		aria-label={`${paneLabel(pane.kind)} terminal`}
	>
		<div bind:this={host} class="h-full w-full"></div>
	</div>
	{#if pane.exited}
		<span
			data-testid="code-pane-exited"
			class="pointer-events-none absolute right-3 bottom-1.5 rounded bg-muted/80 px-1.5 py-0.5 text-[10px] text-muted-foreground"
		>
			Exited{pane.exitCode !== null && pane.exitCode !== undefined ? ` (${pane.exitCode})` : ''}
		</span>
	{/if}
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
