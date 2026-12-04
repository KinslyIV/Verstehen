<script lang="ts">
	import { Check, CircleAlert, CircleSlash, LoaderCircle, SlidersHorizontal } from '@lucide/svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import {
		ApiError,
		announceSavedSettings,
		applySettingsProposal,
		dismissSettingsProposal,
		type ProposalOutcome,
		type ToolResult
	} from '#lib/api/client.js';
	import { clientMode } from '#lib/api/connection.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import McpCommandChange from './mcp-command-change.svelte';
	import PromptChange from './prompt-change.svelte';
	import TerminalChange from './terminal-change.svelte';
	import {
		itemTitle,
		modelText,
		parseProposal,
		settingValueText,
		staleText,
		toolList,
		type OutcomeItem
	} from './settings-proposal.js';

	let {
		result,
		sessionId,
		saved
	}: { result: ToolResult; sessionId: string; saved?: ProposalOutcome } = $props();

	const proposal = $derived(parseProposal(result.details));
	const onLaptop = $derived(
		clientMode() !== 'remote' ||
			!proposal?.items.some((item) => item.preview.kind === 'terminal_appearance')
	);
	const unticked = new SvelteSet<string>();
	const ticked = $derived(
		proposal?.items.filter((item) => !unticked.has(item.id)).map((item) => item.id) ?? []
	);
	let pending = $state<'apply' | 'dismiss'>();
	let error = $state<string | null>(null);
	let replied = $state.raw<ProposalOutcome>();
	const outcome = $derived(
		saved ?? (replied?.tool_call_id === result.tool_call_id ? replied : undefined)
	);

	const statuses = {
		applied: { label: 'Applied', icon: Check, tone: 'text-foreground' },
		stale: { label: 'Changed since proposed', icon: CircleAlert, tone: 'text-destructive' },
		failed: { label: 'Failed', icon: CircleAlert, tone: 'text-destructive' },
		dismissed: { label: 'Dismissed', icon: CircleSlash, tone: 'text-muted-foreground' }
	} as const;

	function appliedTerminalAppearance(decided: ProposalOutcome): boolean {
		return decided.items.some(
			(item) =>
				item.status === 'applied' &&
				proposal?.items.find((candidate) => candidate.id === item.id)?.preview.kind ===
					'terminal_appearance'
		);
	}

	function outcomeOf(id: string): OutcomeItem | undefined {
		return outcome?.items.find((item) => item.id === id);
	}

	async function decide(action: 'apply' | 'dismiss') {
		if (pending) return;
		pending = action;
		error = null;
		const callId = result.tool_call_id;
		try {
			replied =
				action === 'apply'
					? await applySettingsProposal(sessionId, callId, ticked)
					: await dismissSettingsProposal(sessionId, callId);
			if (appliedTerminalAppearance(replied)) void announceSavedSettings().catch(() => {});
		} catch (cause) {
			error =
				cause instanceof ApiError
					? cause.message
					: "Couldn't reach Verstehen. Reload to check whether this was saved, then try again.";
		} finally {
			pending = undefined;
		}
	}
</script>

<div
	data-testid="settings-proposal-card"
	data-state={outcome ? 'decided' : 'open'}
	class="space-y-3 rounded-xl border bg-card p-4 text-sm text-card-foreground"
>
	<span
		class="inline-flex items-center gap-1 rounded-md border bg-muted/40 px-2 py-0.5 text-xs font-medium tracking-wide text-muted-foreground uppercase"
	>
		<SlidersHorizontal class="size-3" aria-hidden="true" /> Settings proposal
	</span>
	{#if !proposal}
		<p class="text-muted-foreground">This proposal can no longer be read.</p>
	{:else}
		<p data-testid="settings-proposal-summary" class="font-medium break-words">
			{proposal.summary}
		</p>
		<ul class="divide-y rounded-lg border bg-background/60">
			{#each proposal.items as item (item.id)}
				{@const decided = outcomeOf(item.id)}
				{@const preview = item.preview}
				<li data-testid="settings-proposal-item" data-item-id={item.id} class="space-y-2 px-3 py-2">
					{#if outcome}
						<p class="font-medium wrap-anywhere">{itemTitle(item)}</p>
					{:else}
						<label class="flex cursor-pointer items-start gap-2 font-medium">
							<input
								type="checkbox"
								class="mt-0.5 size-4 shrink-0 accent-primary"
								checked={!unticked.has(item.id)}
								disabled={!!pending || !onLaptop}
								onchange={(event) => {
									if (event.currentTarget.checked) unticked.delete(item.id);
									else unticked.add(item.id);
								}}
							/>
							<span class="min-w-0 wrap-anywhere">{itemTitle(item)}</span>
						</label>
					{/if}
					<div class={outcome ? '' : 'pl-6'}>
						{#if preview.kind === 'setting'}
							{@render change(
								settingValueText(item.change.setting, preview.current),
								settingValueText(item.change.setting, preview.proposed)
							)}
						{:else if preview.kind === 'model_slot'}
							{@render change(modelText(preview.current), modelText(preview.proposed))}
						{:else if preview.kind === 'prompt'}
							<PromptChange {preview} />
						{:else if preview.kind === 'mcp_command'}
							<McpCommandChange {preview} decided={!!outcome} />
						{:else if preview.kind === 'mcp_selection'}
							{@const added = preview.proposed.filter((tool) => !preview.current.includes(tool))}
							{@const removed = preview.current.filter((tool) => !preview.proposed.includes(tool))}
							{@render change(toolList(preview.current), toolList(preview.proposed))}
							<p class="text-xs wrap-anywhere text-muted-foreground">
								Added: {toolList(added)} · Removed: {toolList(removed)}
							</p>
						{:else if preview.kind === 'terminal_appearance'}
							<TerminalChange {preview} />
						{/if}
					</div>
					{#if decided}
						{@const status = statuses[decided.status]}
						<div data-testid="settings-proposal-outcome" data-status={decided.status}>
							<p class="flex items-center gap-1.5 text-xs font-medium {status.tone}">
								<status.icon class="size-3.5 shrink-0" aria-hidden="true" />
								{status.label}
							</p>
							{#if decided.status === 'failed' && decided.error}
								<p class="mt-1 text-xs wrap-anywhere text-destructive">{decided.error}</p>
							{:else if decided.status === 'stale'}
								{@const stale = staleText(item, decided.current)}
								{#each stale.lines as line (line)}
									<p class="mt-1 text-xs wrap-anywhere text-muted-foreground">{line}</p>
								{/each}
								{#if stale.text !== undefined}
									<details class="mt-1 text-xs">
										<summary class="cursor-pointer text-muted-foreground">Text now in use</summary>
										<pre
											class="mt-1 max-h-64 overflow-auto rounded-md border p-2 wrap-anywhere whitespace-pre-wrap">{stale.text}</pre>
									</details>
								{/if}
							{/if}
						</div>
					{/if}
				</li>
			{/each}
		</ul>
		{#if !outcome && !onLaptop}
			<p data-testid="settings-proposal-laptop-note" class="text-xs text-muted-foreground">
				Apply on your laptop: this proposal changes the terminals, which exist only there.
			</p>
		{/if}
		{#if !outcome}
			<div class="flex flex-wrap items-center justify-end gap-2">
				<Button
					variant="ghost"
					size="sm"
					disabled={!!pending || !onLaptop}
					onclick={() => void decide('dismiss')}
				>
					{#if pending === 'dismiss'}
						<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" /> Dismissing…
					{:else}Dismiss{/if}
				</Button>
				<Button
					size="sm"
					disabled={!!pending || !ticked.length || !onLaptop}
					onclick={() => void decide('apply')}
				>
					{#if pending === 'apply'}
						<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" /> Applying…
					{:else}Apply{/if}
				</Button>
			</div>
		{/if}
		{#if error && !outcome}
			<p role="alert" data-testid="settings-proposal-error" class="text-xs text-destructive">
				{error}
			</p>
		{/if}
	{/if}
</div>

{#snippet change(current: string, proposed: string)}
	<p data-testid="settings-proposal-change" class="wrap-anywhere">
		<span class="text-muted-foreground">{current}</span>
		<span aria-hidden="true" class="px-1 text-muted-foreground">→</span>
		<span class="sr-only">changes to</span>
		<span>{proposed}</span>
	</p>
{/snippet}
