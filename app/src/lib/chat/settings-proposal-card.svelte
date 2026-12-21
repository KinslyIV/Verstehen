<script lang="ts">
	import { Check, CircleAlert, CircleSlash } from '@lucide/svelte';
	import {
		announceSavedSettings,
		applySettingsProposal,
		dismissSettingsProposal,
		type ProposalOutcome,
		type ToolResult
	} from '#lib/api/client.js';
	import { clientMode } from '#lib/api/connection.js';
	import ProposalShell from './proposal-shell.svelte';
	import { ProposalDecision, type ProposalAction } from './proposal-decision.svelte.js';
	import FolderInstructionsChange from './folder-instructions-change.svelte';
	import MathSymbolChange from './math-symbol-change.svelte';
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
	const decision = new ProposalDecision(() => ({ result, saved }));
	const { unticked } = decision;
	const ticked = $derived(
		proposal?.items.filter((item) => !unticked.has(item.id)).map((item) => item.id) ?? []
	);
	const outcome = $derived(decision.outcome);
	const pending = $derived(decision.pending);

	const statuses = {
		applied: { label: 'Applied', icon: Check, tone: 'text-foreground' },
		stale: { label: 'Changed since proposed', icon: CircleAlert, tone: 'text-destructive' },
		failed: { label: 'Failed', icon: CircleAlert, tone: 'text-destructive' },
		dismissed: { label: 'Dismissed', icon: CircleSlash, tone: 'text-muted-foreground' }
	} as const;

	function appliedKind(decided: ProposalOutcome, kinds: string[]): boolean {
		return decided.items.some((item) => {
			if (item.status !== 'applied') return false;
			const kind = proposal?.items.find((candidate) => candidate.id === item.id)?.preview.kind;
			return kind !== undefined && kinds.includes(kind);
		});
	}

	function outcomeOf(id: string): OutcomeItem | undefined {
		return outcome?.items.find((item) => item.id === id);
	}

	async function decide(action: ProposalAction) {
		const callId = result.tool_call_id;
		const replied = await decision.decide(action, () =>
			action === 'apply'
				? applySettingsProposal(sessionId, callId, ticked)
				: dismissSettingsProposal(sessionId, callId)
		);
		if (replied && appliedKind(replied, ['terminal_appearance', 'math_symbol']))
			void announceSavedSettings().catch(() => {});
		if (replied && appliedKind(replied, ['folder_instructions']))
			window.dispatchEvent(new Event('verstehen:graph-changed'));
	}
</script>

<ProposalShell
	prefix="settings-proposal"
	label="Settings proposal"
	summary={proposal?.summary}
	{decision}
	disabled={!onLaptop}
	canApply={!!ticked.length}
	ondecide={(action) => void decide(action)}
>
	{#if proposal}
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
								onchange={(event) => decision.tick(item.id, event.currentTarget.checked)}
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
						{:else if preview.kind === 'folder_instructions'}
							<FolderInstructionsChange {preview} />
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
						{:else if preview.kind === 'math_symbol'}
							<MathSymbolChange {preview} />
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
	{/if}
</ProposalShell>

{#snippet change(current: string, proposed: string)}
	<p data-testid="settings-proposal-change" class="wrap-anywhere">
		<span class="text-muted-foreground">{current}</span>
		<span aria-hidden="true" class="px-1 text-muted-foreground">→</span>
		<span class="sr-only">changes to</span>
		<span>{proposed}</span>
	</p>
{/snippet}
