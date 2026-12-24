<script lang="ts">
	import { ChevronDown, ChevronUp, RotateCcw } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import Nodes from '#lib/markdown/nodes.svelte';
	import { questionPreview } from '#lib/questions/question-preview.js';
	import { cn } from '#lib/utils.js';
	import { MODE_ABBR, type PracticeLedger, type TargetStatus } from './ledger.js';

	let {
		ledger,
		hasActiveProblem,
		busy,
		compacting = false,
		onwrapup
	}: {
		ledger: PracticeLedger;
		hasActiveProblem: boolean;
		busy: boolean;
		compacting?: boolean;
		onwrapup: () => void;
	} = $props();

	let open = $state(false);
	const canWrapUp = $derived(
		!hasActiveProblem && !busy && !compacting && ledger.problemsAttempted > 0
	);
	const wrapUpTitle = $derived(
		hasActiveProblem
			? 'Finish or dismiss the active problem first'
			: ledger.problemsAttempted === 0
				? 'Complete at least one problem first'
				: 'Wrap up and summarize this practice session'
	);
	const showStrip = $derived(
		hasActiveProblem ||
			ledger.problemsAttempted > 0 ||
			ledger.problemsVoided > 0 ||
			ledger.targets.length > 0 ||
			ledger.retestQueue.length > 0
	);

	const statusLabels: Record<TargetStatus, string> = {
		untested: 'Untested',
		solid: 'Solid',
		shaky: 'Shaky',
		missed: 'Missed'
	};
	const statusClasses: Record<TargetStatus, string> = {
		untested: 'border-border text-muted-foreground',
		solid: 'border-success/35 text-success bg-success/5',
		shaky: 'border-warning/35 text-warning bg-warning/5',
		missed: 'border-destructive/40 text-destructive bg-destructive/5'
	};
</script>

{#if showStrip}
	<div
		data-testid="practice-progress-strip"
		class="mx-auto w-full max-w-(--verstehen-transcript-max) shrink-0 px-6 pb-2 max-md:px-4"
	>
		<div class="rounded-lg border bg-card/70 text-xs">
			<div class="flex items-center justify-between gap-2 px-3 py-1.5">
				<button
					type="button"
					data-testid="practice-progress-toggle"
					aria-expanded={open}
					class="flex min-w-0 flex-1 items-center gap-2 text-left text-muted-foreground transition-colors hover:text-foreground"
					onclick={() => (open = !open)}
				>
					<span class="truncate tabular-nums">
						{ledger.problemsSolved} solved · {ledger.problemsWithHints} with hints · {ledger
							.retestQueue.length}
						{ledger.retestQueue.length === 1 ? 'retest pending' : 'retests pending'}
					</span>
					{#if open}
						<ChevronUp class="size-3.5 shrink-0" aria-hidden="true" />
					{:else}
						<ChevronDown class="size-3.5 shrink-0" aria-hidden="true" />
					{/if}
				</button>
				<span title={wrapUpTitle} class="shrink-0">
					<Button
						type="button"
						size="xs"
						variant="outline"
						data-testid="practice-wrap-up"
						disabled={!canWrapUp}
						onclick={onwrapup}
					>
						Wrap up
					</Button>
				</span>
			</div>
			{#if open}
				<div data-testid="practice-progress-details" class="space-y-3 border-t px-3 py-2.5 text-xs">
					{#if ledger.targets.length > 0}
						<div class="space-y-1.5">
							<div class="font-medium tracking-wide text-muted-foreground uppercase">Targets</div>
							<div class="flex flex-wrap gap-1.5">
								{#each ledger.targets as target (target.id)}
									<span
										data-testid="practice-target-badge"
										data-status={target.status}
										class={cn(
											'inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5',
											statusClasses[target.status]
										)}
									>
										<span class="font-medium">{target.name}</span>
										<span class="opacity-80">{statusLabels[target.status]}</span>
										{#if target.modesTested.length > 0}
											<span class="font-mono opacity-75">
												{target.modesTested.map((m) => MODE_ABBR[m]).join('/')}
											</span>
										{/if}
										{#if target.highestRung}
											<span class="font-mono opacity-75">{target.highestRung}</span>
										{/if}
									</span>
								{/each}
							</div>
						</div>
					{/if}
					{#if ledger.retestQueue.length > 0}
						<div data-testid="practice-retest-queue" class="space-y-1">
							<div
								class="flex items-center gap-1 font-medium tracking-wide text-muted-foreground uppercase"
							>
								<RotateCcw class="size-3" aria-hidden="true" />
								Pending retests
							</div>
							<ul class="space-y-1 text-foreground/85">
								{#each ledger.retestQueue as item (item.problemCallId)}
									<li class="rounded-md bg-background/60 px-2 py-1">
										<span class="font-medium">
											{item.targetNames.length > 0
												? item.targetNames.join(', ')
												: (item.topic ?? 'Untagged problem')}
										</span>
										{#if item.statement}
											<span class="text-muted-foreground [&_.katex]:align-middle">
												— <Nodes nodes={questionPreview(item.statement)} />
											</span>
										{/if}
									</li>
								{/each}
							</ul>
						</div>
					{/if}
					{#if ledger.targets.length === 0 && ledger.retestQueue.length === 0}
						<p class="text-muted-foreground">
							{ledger.problemsAttempted} attempted · {ledger.problemsRevealed} revealed or skipped
							{#if ledger.problemsVoided > 0}· {ledger.problemsVoided} voided{/if}
						</p>
					{/if}
				</div>
			{/if}
		</div>
	</div>
{/if}
