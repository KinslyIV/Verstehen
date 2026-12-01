<script lang="ts">
	import { onMount } from 'svelte';
	import { Popover } from 'bits-ui';
	import { Columns2, Plus, Rows2, Terminal, X } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import {
		closePaneTerminal,
		closeTerminal,
		getCodeSession,
		listSessionTerminals,
		listTerminalAgents,
		openTerminal,
		saveCodeLayout,
		type PaneKind,
		type TerminalAgent
	} from '#lib/api/client.js';
	import { getPlanPanel } from '#lib/teaching/plan-panel.js';
	import { cn } from '#lib/utils.js';
	import {
		closePane,
		closeTab,
		createTab,
		emptyLayout,
		fromPersistedLayout,
		hasPane,
		hasSavedLayout,
		markPaneExited,
		selectTab,
		setPaneTerminal,
		setSplitRatio,
		splitPane,
		tabLabel,
		type CodeLayoutState,
		type SplitDirection
	} from './layout.js';
	import {
		closePaneTerminals,
		PaneCloseFailed,
		getLiveCodeSession,
		openPaneTerminal,
		saveLayout,
		setLiveCodeSession
	} from './live-terminals.svelte.js';
	import TerminalPane from './terminal-pane.svelte';

	let { id }: { id: string } = $props();
	const panel = getPlanPanel();

	let layout = $state<CodeLayoutState>(emptyLayout());
	let folder = $state<string | null>(null);
	let agents = $state<TerminalAgent[]>([{ kind: 'shell', label: 'Shell' }]);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let restoreFailed = $state(false);
	let openFailed = $state(false);
	let closeRetry = $state.raw<(() => void) | null>(null);
	let addMenuOpen = $state(false);
	let splitContainer = $state<HTMLDivElement | null>(null);
	let dragging = $state(false);
	let disposed = false;

	const folderName = (path: string) => path.split('/').filter(Boolean).at(-1) ?? path;
	const activeTab = $derived(layout.tabs.find((tab) => tab.id === layout.activeTabId));
	const canSplit = $derived(activeTab !== undefined && activeTab.panes.length < 2);

	function syncLive() {
		if (folder !== null) {
			setLiveCodeSession(id, { folder, layout });
		}
	}

	function reportFailure(cause: unknown, fallback: string) {
		if (disposed) return;
		error = cause instanceof Error ? cause.message : fallback;
	}

	async function persistLayout() {
		try {
			await saveLayout(id, saveCodeLayout);
		} catch (cause) {
			reportFailure(cause, 'Could not save the layout.');
		}
	}

	async function spawnPaneTerminal(paneId: string, kind: PaneKind) {
		try {
			const terminalId = await openPaneTerminal(
				id,
				paneId,
				kind,
				openTerminal,
				closeTerminal,
				saveCodeLayout
			);
			if (disposed || terminalId === null || !hasPane(layout, paneId)) return;
			layout = setPaneTerminal(layout, paneId, terminalId);
			syncLive();
		} catch (cause) {
			if (disposed) return;
			openFailed = true;
			reportFailure(cause, 'Failed to start terminal.');
		}
	}

	function retryOpens() {
		error = null;
		openFailed = false;
		const waiting = layout.tabs.flatMap((tab) =>
			tab.panes.filter((pane) => pane.terminalId === null && !pane.exited)
		);
		for (const pane of waiting) void spawnPaneTerminal(pane.id, pane.kind);
	}

	async function addTab(kind: PaneKind) {
		error = null;
		const next = createTab(layout, kind);
		const created = next.tabs.at(-1);
		const paneId = created?.panes[0]?.id;
		layout = next;
		syncLive();
		if (paneId) await spawnPaneTerminal(paneId, kind);
	}

	function activateTab(tabId: string) {
		const next = selectTab(layout, tabId);
		if (next === layout) return;
		layout = next;
		syncLive();
		void persistLayout();
	}

	async function splitActive(direction: SplitDirection) {
		const tab = activeTab;
		if (!tab || tab.panes.length >= 2) return;
		error = null;
		const next = splitPane(layout, tab.id, direction, 'shell');
		if (next === layout) return;
		const updated = next.tabs.find((item) => item.id === tab.id);
		const paneId = updated?.panes[1]?.id;
		layout = next;
		syncLive();
		if (paneId) await spawnPaneTerminal(paneId, 'shell');
	}

	async function closeFromLayout(
		paneIds: string[],
		reduce: (layout: CodeLayoutState) => CodeLayoutState
	) {
		error = null;
		openFailed = false;
		closeRetry = null;
		try {
			await closePaneTerminals(
				id,
				paneIds,
				(paneId) => closePaneTerminal(id, paneId),
				reduce,
				saveCodeLayout
			);
		} catch (cause) {
			if (cause instanceof PaneCloseFailed) {
				closeRetry = () => void closeFromLayout(paneIds, reduce);
				reportFailure(cause, 'Could not close the terminal.');
				return;
			}
			reportFailure(cause, 'Could not save the layout.');
		}
		if (disposed) return;
		layout = reduce(layout);
		syncLive();
	}

	function removePane(tabId: string, paneId: string) {
		return closeFromLayout([paneId], (current) => closePane(current, tabId, paneId));
	}

	function removeTab(tabId: string) {
		const tab = layout.tabs.find((item) => item.id === tabId);
		return closeFromLayout(tab?.panes.map((pane) => pane.id) ?? [], (current) =>
			closeTab(current, tabId)
		);
	}

	function ratioFromPointer(event: PointerEvent, direction: SplitDirection): number {
		if (!splitContainer) return 0.5;
		const rect = splitContainer.getBoundingClientRect();
		if (direction === 'down') {
			return rect.height > 0 ? (event.clientY - rect.top) / rect.height : 0.5;
		}
		return rect.width > 0 ? (event.clientX - rect.left) / rect.width : 0.5;
	}

	function startDividerDrag(event: PointerEvent, tabId: string, direction: SplitDirection) {
		if (event.button !== 0) return;
		event.preventDefault();
		dragging = true;
		if (event.currentTarget instanceof HTMLElement) {
			event.currentTarget.setPointerCapture(event.pointerId);
		}
		layout = setSplitRatio(layout, tabId, ratioFromPointer(event, direction));
		syncLive();
	}

	function moveDividerDrag(event: PointerEvent, tabId: string, direction: SplitDirection) {
		if (!dragging) return;
		layout = setSplitRatio(layout, tabId, ratioFromPointer(event, direction));
		syncLive();
	}

	function endDividerDrag(event: PointerEvent, tabId: string, direction: SplitDirection) {
		if (!dragging) return;
		dragging = false;
		if (event.currentTarget instanceof HTMLElement) {
			try {
				event.currentTarget.releasePointerCapture(event.pointerId);
			} catch {
				/* Pointer capture may already be released. */
			}
		}
		layout = setSplitRatio(layout, tabId, ratioFromPointer(event, direction));
		syncLive();
		void persistLayout();
	}

	function dividerKeydown(event: KeyboardEvent, tabId: string, direction: SplitDirection) {
		const step = direction === 'down' ? ['ArrowUp', 'ArrowDown'] : ['ArrowLeft', 'ArrowRight'];
		if (event.key !== step[0] && event.key !== step[1]) return;
		event.preventDefault();
		const delta = event.key === step[0] ? -0.05 : 0.05;
		const current = activeTab?.ratio ?? 0.5;
		layout = setSplitRatio(layout, tabId, current + delta);
		syncLive();
		void persistLayout();
	}

	let restoreAbort: AbortController | undefined;

	async function restore() {
		restoreAbort?.abort();
		const abort = new AbortController();
		restoreAbort = abort;
		error = null;
		restoreFailed = false;
		openFailed = false;
		loading = true;
		try {
			const [detail, available] = await Promise.all([
				getCodeSession(id, abort.signal),
				listTerminalAgents(abort.signal).catch(() => [{ kind: 'shell' as const, label: 'Shell' }])
			]);
			if (disposed || abort.signal.aborted) return;
			folder = detail.folder;
			agents = available.length ? available : [{ kind: 'shell', label: 'Shell' }];

			const existing = getLiveCodeSession(id);
			if (existing) {
				layout = existing.layout;
				loading = false;
				const missingPanes = layout.tabs.flatMap((tab) =>
					tab.panes.filter((pane) => pane.terminalId === null)
				);
				await Promise.all(missingPanes.map((pane) => spawnPaneTerminal(pane.id, pane.kind)));
				return;
			}

			const saved = hasSavedLayout(detail.layout);
			let restored = saved ? fromPersistedLayout(detail.layout) : createTab(emptyLayout(), 'shell');
			const running = await listSessionTerminals(id, abort.signal);
			if (disposed || abort.signal.aborted) return;
			for (const terminal of running) {
				if (!terminal.exited && terminal.pane_id && hasPane(restored, terminal.pane_id)) {
					restored = setPaneTerminal(restored, terminal.pane_id, terminal.terminal_id);
				} else {
					void closeTerminal(terminal.terminal_id).catch(() => undefined);
				}
			}
			layout = restored;
			syncLive();
			loading = false;

			const fresh = restored.tabs.flatMap((tab) =>
				tab.panes.filter((pane) => pane.terminalId === null)
			);
			await Promise.all(fresh.map((pane) => spawnPaneTerminal(pane.id, pane.kind)));
		} catch (cause) {
			if (abort.signal.aborted || disposed) return;
			error = cause instanceof Error ? cause.message : 'Could not open Code session.';
			restoreFailed = true;
			loading = false;
		}
	}

	onMount(() => {
		disposed = false;
		panel?.setCodeControls?.(controls);
		void restore();
		return () => {
			disposed = true;
			restoreAbort?.abort();
			panel?.setCodeControls?.(null);
		};
	});
</script>

{#snippet controls()}
	<div class="flex min-w-0 flex-1 items-center gap-2" data-testid="code-toolbar">
		{#if folder}
			<span
				data-testid="code-folder-badge"
				title={folder}
				class="flex max-w-40 shrink-0 items-center gap-1.5 rounded-md bg-muted/60 px-2 py-0.5 font-mono text-xs text-muted-foreground"
			>
				<Terminal class="size-3 shrink-0" aria-hidden="true" />
				<span class="truncate">{folderName(folder)}</span>
			</span>
		{/if}
		<div
			class="flex min-w-0 [scrollbar-width:none] items-center gap-1 overflow-x-auto"
			role="tablist"
		>
			{#each layout.tabs as tab (tab.id)}
				{@const active = tab.id === layout.activeTabId}
				<div
					role="tab"
					aria-selected={active}
					data-testid="code-tab"
					data-active={active ? 'true' : undefined}
					class={cn(
						'flex shrink-0 items-center gap-1 rounded-md border text-xs transition-colors',
						active
							? 'border-border bg-background text-foreground shadow-xs'
							: 'border-transparent text-muted-foreground hover:bg-accent/60 hover:text-foreground'
					)}
				>
					<button
						type="button"
						class="flex items-center gap-1.5 py-1 pl-2.5 text-left font-medium"
						onclick={() => activateTab(tab.id)}
					>
						<Terminal class="size-3 shrink-0 opacity-70" aria-hidden="true" />
						<span class="whitespace-nowrap">{tabLabel(tab)}</span>
					</button>
					<button
						type="button"
						data-testid="code-tab-close"
						aria-label={`Close ${tabLabel(tab)} tab`}
						class="mr-1 flex size-4 items-center justify-center rounded text-muted-foreground hover:bg-accent hover:text-foreground"
						onclick={() => removeTab(tab.id)}
					>
						<X class="size-3" aria-hidden="true" />
					</button>
				</div>
			{/each}
		</div>

		<Popover.Root bind:open={addMenuOpen}>
			<Popover.Trigger
				type="button"
				data-testid="code-add-tab"
				disabled={loading || restoreFailed}
				aria-label="New terminal tab"
				title="New terminal tab"
				class="flex size-7 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
			>
				<Plus class="size-4" aria-hidden="true" />
			</Popover.Trigger>
			<Popover.Portal>
				<Popover.Content
					align="start"
					sideOffset={4}
					aria-label="New terminal type"
					class="z-50 min-w-36 rounded-lg border bg-popover p-1 text-popover-foreground shadow-lg outline-none"
				>
					{#each agents as agent (agent.kind)}
						<button
							type="button"
							data-testid={`code-add-agent-${agent.kind}`}
							class="block w-full rounded px-2.5 py-1.5 text-left text-xs hover:bg-accent"
							onclick={() => {
								addMenuOpen = false;
								void addTab(agent.kind);
							}}
						>
							{agent.label}
						</button>
					{/each}
				</Popover.Content>
			</Popover.Portal>
		</Popover.Root>
		<div class="ml-auto flex shrink-0 items-center gap-1">
			<Button
				variant="ghost"
				size="icon-xs"
				data-testid="code-split-right"
				aria-label="Split right"
				title="Split right"
				disabled={loading || restoreFailed || !canSplit}
				onclick={() => void splitActive('right')}
			>
				<Columns2 class="size-3.5" aria-hidden="true" />
			</Button>
			<Button
				variant="ghost"
				size="icon-xs"
				data-testid="code-split-down"
				aria-label="Split down"
				title="Split down"
				disabled={loading || restoreFailed || !canSplit}
				onclick={() => void splitActive('down')}
			>
				<Rows2 class="size-3.5" aria-hidden="true" />
			</Button>
		</div>
	</div>
{/snippet}

<section class="flex h-full min-h-0 min-w-0 flex-col bg-background" aria-label="Code workspace">
	{#if error}
		<div
			role="alert"
			class="flex shrink-0 items-center justify-between gap-2 border-b bg-destructive/10 px-3 py-1.5 text-xs text-destructive"
		>
			<span>{error}</span>
			<button
				type="button"
				class="text-muted-foreground hover:text-foreground"
				onclick={() =>
					restoreFailed
						? void restore()
						: openFailed
							? retryOpens()
							: closeRetry
								? closeRetry()
								: (error = null)}
			>
				{restoreFailed || openFailed || closeRetry ? 'Retry' : 'Dismiss'}
			</button>
		</div>
	{/if}

	<div class="relative min-h-0 flex-1 overflow-hidden">
		{#if loading}
			<div class="flex h-full items-center justify-center text-xs text-muted-foreground">
				Starting terminal…
			</div>
		{:else if restoreFailed}
			<div class="h-full"></div>
		{:else if activeTab}
			{@const isSplit = activeTab.panes.length === 2}
			{@const direction = activeTab.direction ?? 'right'}
			<div
				bind:this={splitContainer}
				class={cn('flex h-full min-h-0 min-w-0', direction === 'down' ? 'flex-col' : 'flex-row')}
			>
				{#if isSplit}
					{@const first = activeTab.panes[0]!}
					{@const second = activeTab.panes[1]!}
					<div class="min-h-0 min-w-0" style:flex={`${activeTab.ratio} 1 0px`}>
						{#key first.id}
							<TerminalPane
								pane={first}
								split={true}
								onclose={() => removePane(activeTab.id, first.id)}
								onexited={(code) => {
									layout = markPaneExited(layout, first.id, code);
									syncLive();
								}}
							/>
						{/key}
					</div>
					<button
						type="button"
						data-testid="code-split-divider"
						aria-label="Resize split panes"
						class={cn(
							'shrink-0 bg-border/80 transition-colors select-none hover:bg-primary/40 focus-visible:bg-primary/50 focus-visible:outline-none',
							direction === 'down'
								? 'h-1.5 w-full cursor-row-resize'
								: 'h-full w-1.5 cursor-col-resize',
							dragging && 'bg-primary/60'
						)}
						onpointerdown={(event) => startDividerDrag(event, activeTab.id, direction)}
						onpointermove={(event) => moveDividerDrag(event, activeTab.id, direction)}
						onpointerup={(event) => endDividerDrag(event, activeTab.id, direction)}
						onpointercancel={(event) => endDividerDrag(event, activeTab.id, direction)}
						onkeydown={(event) => dividerKeydown(event, activeTab.id, direction)}
					></button>
					<div class="min-h-0 min-w-0" style:flex={`${1 - activeTab.ratio} 1 0px`}>
						{#key second.id}
							<TerminalPane
								pane={second}
								split={true}
								onclose={() => removePane(activeTab.id, second.id)}
								onexited={(code) => {
									layout = markPaneExited(layout, second.id, code);
									syncLive();
								}}
							/>
						{/key}
					</div>
				{:else if activeTab.panes[0]}
					{@const only = activeTab.panes[0]}
					<div class="h-full min-h-0 min-w-0 flex-1">
						{#key only.id}
							<TerminalPane
								pane={only}
								split={false}
								onclose={() => removePane(activeTab.id, only.id)}
								onexited={(code) => {
									layout = markPaneExited(layout, only.id, code);
									syncLive();
								}}
							/>
						{/key}
					</div>
				{/if}
			</div>
		{:else}
			<div
				class="flex h-full flex-col items-center justify-center gap-3 text-sm text-muted-foreground"
			>
				<p data-testid="code-empty">No open terminals. Use + to start one.</p>
			</div>
		{/if}
	</div>
</section>
