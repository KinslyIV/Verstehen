<script lang="ts">
	import { onMount } from 'svelte';
	import { Popover } from 'bits-ui';
	import { Columns2, Plus, Rows2, Terminal, X } from '@lucide/svelte';
	import {
		ApiError,
		getCodeSession,
		getSessionCoverage,
		listTerminalAgents,
		restoreCodeSession,
		type PaneKind,
		type SessionCoverage,
		type TerminalAgent
	} from '#lib/api/client.js';
	import CoverageRing from '#lib/graph/coverage-ring.svelte';
	import OpenOnLaptop from './open-on-laptop.svelte';
	import { getPlanPanel } from '#lib/teaching/plan-panel.js';
	import { cn } from '#lib/utils.js';
	import {
		closePane,
		closePaneById,
		closeTab,
		createTab,
		emptyLayout,
		MAX_LAYOUT_TABS,
		dismissPaneNotice,
		markPaneExited,
		selectTab,
		setSplitRatio,
		splitPane,
		tabLabel,
		type CodeLayoutState,
		type SplitDirection
	} from './layout.js';
	import {
		editLayout,
		getLiveCodeSession,
		startRestoredCodeSession,
		syncLayout
	} from './live-terminals.svelte.js';
	import TerminalPane from './terminal-pane.svelte';

	let { id }: { id: string } = $props();
	const panel = getPlanPanel();

	let folder = $state<string | null>(null);
	let agents = $state<TerminalAgent[]>([{ kind: 'shell', label: 'Shell' }]);
	let loading = $state(true);
	let restoreError = $state<string | null>(null);
	let hostedElsewhere = $state(false);
	let addMenuOpen = $state(false);
	let splitMenuOpen = $state<SplitDirection | null>(null);
	let splitContainer = $state<HTMLDivElement | null>(null);
	let dragging = $state(false);
	let disposed = false;
	let coverage = $state<SessionCoverage | null>(null);
	let coverageInFlight = false;
	let coverageQueued = false;
	let coverageTimer: ReturnType<typeof setTimeout> | undefined;

	const live = $derived(getLiveCodeSession(id));
	const layout = $derived(live?.layout ?? emptyLayout());
	const error = $derived(restoreError ?? live?.error ?? null);
	const restoreFailed = $derived(restoreError !== null);
	const folderName = (path: string) => path.split('/').filter(Boolean).at(-1) ?? path;
	const activeTab = $derived(layout.tabs.find((tab) => tab.id === layout.activeTabId));
	const tabLimitReached = $derived(layout.tabs.length >= MAX_LAYOUT_TABS);
	const canSplit = $derived(activeTab !== undefined && activeTab.panes.length < 2);

	function change(update: (layout: CodeLayoutState) => CodeLayoutState, save = true) {
		editLayout(id, update);
		if (save) void syncLayout(id);
	}

	function addTab(kind: PaneKind) {
		change((current) => createTab(current, kind));
	}

	function activateTab(tabId: string) {
		change((current) => selectTab(current, tabId));
	}

	function splitActive(direction: SplitDirection, kind: PaneKind) {
		const tab = activeTab;
		if (!tab) return;
		change((current) => splitPane(current, tab.id, direction, kind));
	}

	function removePane(tabId: string, paneId: string) {
		change((current) => closePane(current, tabId, paneId));
	}

	/** A clean exit closes the pane like its close button; any other exit keeps it, marked. */
	function paneExited(paneId: string, code: number | null) {
		if (code === 0) change((current) => closePaneById(current, paneId));
		else change((current) => markPaneExited(current, paneId, code), false);
	}

	function removeTab(tabId: string) {
		change((current) => closeTab(current, tabId));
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
		change((current) => setSplitRatio(current, tabId, ratioFromPointer(event, direction)), false);
	}

	function moveDividerDrag(event: PointerEvent, tabId: string, direction: SplitDirection) {
		if (!dragging) return;
		change((current) => setSplitRatio(current, tabId, ratioFromPointer(event, direction)), false);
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
		change((current) => setSplitRatio(current, tabId, ratioFromPointer(event, direction)));
	}

	function dividerKeydown(event: KeyboardEvent, tabId: string, direction: SplitDirection) {
		const step = direction === 'down' ? ['ArrowUp', 'ArrowDown'] : ['ArrowLeft', 'ArrowRight'];
		if (event.key !== step[0] && event.key !== step[1]) return;
		event.preventDefault();
		const delta = event.key === step[0] ? -0.05 : 0.05;
		const current = activeTab?.ratio ?? 0.5;
		change((layout) => setSplitRatio(layout, tabId, current + delta));
	}

	/** Rereads coverage with one request in flight and at most one follow-up, so the newest answer lands last. */
	async function loadCoverage() {
		if (coverageInFlight) {
			coverageQueued = true;
			return;
		}
		coverageInFlight = true;
		try {
			const next = await getSessionCoverage(id);
			if (!disposed) coverage = next;
		} catch {
			/* The next event carries the coverage. */
		} finally {
			coverageInFlight = false;
			if (coverageQueued && !disposed) {
				coverageQueued = false;
				void loadCoverage();
			}
		}
	}

	function coverageEvent(event: Event) {
		const detail = (event as CustomEvent<unknown>).detail;
		if (event.type === 'verstehen:sessions-changed' && detail !== id && detail !== '') return;
		clearTimeout(coverageTimer);
		coverageTimer = setTimeout(() => void loadCoverage(), 250);
	}

	let restoreAbort: AbortController | undefined;

	async function restore() {
		restoreAbort?.abort();
		const abort = new AbortController();
		restoreAbort = abort;
		restoreError = null;
		loading = true;
		try {
			const [detail, available] = await Promise.all([
				getCodeSession(id, abort.signal),
				listTerminalAgents(abort.signal).catch(() => [{ kind: 'shell' as const, label: 'Shell' }])
			]);
			if (disposed || abort.signal.aborted) return;
			folder = detail.folder;
			agents = available.length ? available : [{ kind: 'shell', label: 'Shell' }];
			if (!getLiveCodeSession(id)) {
				const restored = await restoreCodeSession(id, abort.signal);
				if (disposed || abort.signal.aborted) return;
				if (!getLiveCodeSession(id)) startRestoredCodeSession(id, detail.folder, restored);
			}
			loading = false;
		} catch (cause) {
			if (abort.signal.aborted || disposed) return;
			if (cause instanceof ApiError && cause.code === 'code_session_not_local') {
				hostedElsewhere = true;
				panel?.setCodeControls?.(null);
				return;
			}
			restoreError = cause instanceof Error ? cause.message : 'Could not open Code session.';
			loading = false;
		}
	}

	onMount(() => {
		disposed = false;
		panel?.setCodeControls?.(controls);
		void restore();
		void loadCoverage();
		const events = [
			'verstehen:sessions-changed',
			'verstehen:extractions-changed',
			'verstehen:graph-changed'
		];
		for (const name of events) window.addEventListener(name, coverageEvent);
		return () => {
			for (const name of events) window.removeEventListener(name, coverageEvent);
			clearTimeout(coverageTimer);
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
				disabled={loading || restoreFailed || tabLimitReached}
				aria-label="New terminal tab"
				title={tabLimitReached ? `At most ${MAX_LAYOUT_TABS} tabs` : 'New terminal tab'}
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
								addTab(agent.kind);
							}}
						>
							{agent.label}
						</button>
					{/each}
				</Popover.Content>
			</Popover.Portal>
		</Popover.Root>
		<div class="ml-auto flex shrink-0 items-center gap-1">
			<CoverageRing sessionId={id} {coverage} onextract={() => void loadCoverage()} />
			{@render splitMenu('right', 'Split right', Columns2)}
			{@render splitMenu('down', 'Split down', Rows2)}
		</div>
	</div>
{/snippet}

{#snippet splitMenu(direction: SplitDirection, label: string, Icon: typeof Columns2)}
	<Popover.Root
		open={splitMenuOpen === direction}
		onOpenChange={(open) => (splitMenuOpen = open ? direction : null)}
	>
		<Popover.Trigger
			type="button"
			data-testid={`code-split-${direction}`}
			aria-label={label}
			title={label}
			disabled={loading || restoreFailed || !canSplit}
			class="flex size-6 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground disabled:pointer-events-none disabled:opacity-50"
		>
			<Icon class="size-3.5" aria-hidden="true" />
		</Popover.Trigger>
		<Popover.Portal>
			<Popover.Content
				align="end"
				sideOffset={4}
				aria-label={`${label} terminal type`}
				class="z-50 min-w-36 rounded-lg border bg-popover p-1 text-popover-foreground shadow-lg outline-none"
			>
				{#each agents as agent (agent.kind)}
					<button
						type="button"
						data-testid={`code-split-${direction}-agent-${agent.kind}`}
						class="block w-full rounded px-2.5 py-1.5 text-left text-xs hover:bg-accent"
						onclick={() => {
							splitMenuOpen = null;
							splitActive(direction, agent.kind);
						}}
					>
						{agent.label}
					</button>
				{/each}
			</Popover.Content>
		</Popover.Portal>
	</Popover.Root>
{/snippet}

{#if hostedElsewhere}
	<OpenOnLaptop />
{:else}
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
					onclick={() => (restoreFailed ? void restore() : void syncLayout(id))}
				>
					Retry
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
									onexited={(code) => paneExited(first.id, code)}
									ondismissnotice={() =>
										change((current) => dismissPaneNotice(current, first.id), false)}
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
									onexited={(code) => paneExited(second.id, code)}
									ondismissnotice={() =>
										change((current) => dismissPaneNotice(current, second.id), false)}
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
									onexited={(code) => paneExited(only.id, code)}
									ondismissnotice={() =>
										change((current) => dismissPaneNotice(current, only.id), false)}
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
{/if}
