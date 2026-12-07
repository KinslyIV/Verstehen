<script lang="ts">
	import '@xterm/xterm/css/xterm.css';
	import { untrack } from 'svelte';
	import { X } from '@lucide/svelte';
	import { cn } from '#lib/utils.js';
	import { paneLabel, type CodePaneState } from './layout.js';
	import { getLiveXterm } from './live-terminals.svelte.js';
	import { LiveXterm } from './live-xterm.svelte.js';
	import { terminalSettings } from './terminal-settings.svelte.js';

	let {
		sessionId,
		pane,
		split,
		onclose,
		ondismissnotice
	}: {
		sessionId: string;
		pane: CodePaneState;
		split: boolean;
		onclose: () => void;
		ondismissnotice?: () => void;
	} = $props();

	let paneElement = $state<HTMLDivElement | null>(null);
	let host = $state<HTMLDivElement | null>(null);
	let terminal = $state.raw<LiveXterm>();
	const terminalId = $derived(pane.terminalId);

	$effect(() => {
		const container = paneElement;
		const target = host;
		const id = terminalId;
		const codeSessionId = sessionId;
		if (!container || !target || !id) {
			terminal = undefined;
			return;
		}
		return untrack(() => {
			const live = getLiveXterm(codeSessionId, id, LiveXterm);
			terminal = live;
			const detach = live.attach(target);
			const keepKeys = (event: KeyboardEvent) => event.stopPropagation();
			const focusOnPress = () => live.focus();
			container.addEventListener('keydown', keepKeys);
			container.addEventListener('pointerdown', focusOnPress);
			return () => {
				container.removeEventListener('keydown', keepKeys);
				container.removeEventListener('pointerdown', focusOnPress);
				detach();
			};
		});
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
			data-terminal-ready={terminal?.ready ? 'true' : undefined}
			data-terminal-ligatures={terminal?.ligaturesJoined ? 'true' : undefined}
			data-terminal-renderer={terminal?.renderer ?? 'dom'}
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
	{#if pane.terminalId && !terminal?.ready && !terminal?.disconnected && !pane.exited}
		<span
			data-testid="code-pane-connecting"
			class="pointer-events-none absolute right-3 bottom-1.5 rounded bg-muted/80 px-1.5 py-0.5 text-[10px] text-muted-foreground"
		>
			Connecting…
		</span>
	{/if}
	{#if terminal?.disconnected && !pane.exited}
		<div
			data-testid="code-pane-disconnected"
			class="absolute right-3 bottom-1.5 flex items-center gap-1.5 rounded bg-muted/90 px-1.5 py-0.5 text-[10px] text-muted-foreground"
		>
			<span>Disconnected</span>
			<button
				type="button"
				data-testid="code-pane-reconnect"
				class="underline hover:text-foreground"
				onclick={() => terminal?.reconnect()}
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
