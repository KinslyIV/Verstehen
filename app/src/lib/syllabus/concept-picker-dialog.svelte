<script lang="ts">
	import { Search, Check } from '@lucide/svelte';
	import type { GraphNode } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Input } from '#lib/components/ui/input/index.js';

	let {
		nodes,
		folderSessionIds,
		manualIds,
		derivedIds,
		onlink,
		onclose
	}: {
		nodes: readonly GraphNode[];
		folderSessionIds: ReadonlySet<string>;
		manualIds: ReadonlySet<string>;
		derivedIds: ReadonlySet<string>;
		onlink: (conceptId: string) => Promise<void>;
		onclose: () => void;
	} = $props();

	let query = $state('');
	let showAll = $state(false);
	let busyId = $state<string>();

	const scoped = $derived.by(() => {
		if (showAll) return nodes;
		return nodes.filter((node) =>
			(node.provenance ?? []).some((point) => folderSessionIds.has(point.session_id))
		);
	});

	const filtered = $derived.by(() => {
		const needle = query.trim().toLowerCase();
		if (!needle) return scoped;
		return scoped.filter(
			(node) =>
				node.name.toLowerCase().includes(needle) || node.statement.toLowerCase().includes(needle)
		);
	});

	async function pick(id: string) {
		if (busyId || manualIds.has(id)) return;
		busyId = id;
		try {
			await onlink(id);
		} finally {
			busyId = undefined;
		}
	}
</script>

<Dialog.Root open onOpenChange={(open) => !open && onclose()}>
	<Dialog.Content class="sm:max-w-lg" data-testid="concept-picker-dialog">
		<Dialog.Header>
			<Dialog.Title class="text-sm">Link Knowledge Graph concept</Dialog.Title>
			<Dialog.Description>
				Choose concepts extracted from this folder’s sessions, or toggle to search the whole graph.
			</Dialog.Description>
		</Dialog.Header>
		<div class="flex flex-col gap-2">
			<div class="relative">
				<Search
					aria-hidden="true"
					class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
				/>
				<Input
					bind:value={query}
					placeholder="Search concepts…"
					aria-label="Search concepts"
					data-testid="concept-picker-search"
					class="pl-8 text-sm"
				/>
			</div>
			<label class="flex items-center gap-2 text-xs text-muted-foreground select-none">
				<input
					type="checkbox"
					bind:checked={showAll}
					data-testid="concept-picker-show-all"
					class="size-3.5 accent-primary"
				/>
				Show all graph concepts ({nodes.length})
			</label>
		</div>
		<ul
			class="max-h-72 divide-y overflow-y-auto rounded-lg border bg-background/60"
			aria-label="Matching concepts"
		>
			{#if filtered.length === 0}
				<li class="p-4 text-center text-xs text-muted-foreground">
					{#if !showAll && nodes.length > 0 && !query.trim()}
						No concepts from this folder yet. Enable “Show all graph concepts” to link from
						elsewhere.
					{:else}
						No matching concepts found.
					{/if}
				</li>
			{:else}
				{#each filtered as node (node.id)}
					{@const isManual = manualIds.has(node.id)}
					{@const isDerived = derivedIds.has(node.id)}
					<li>
						<button
							type="button"
							data-testid="concept-picker-option-{node.id}"
							disabled={isManual || busyId === node.id}
							onclick={() => void pick(node.id)}
							class="flex w-full items-start gap-2 px-3 py-2 text-left transition-colors hover:bg-accent/50 disabled:opacity-60"
						>
							<div class="min-w-0 flex-1">
								<div class="flex flex-wrap items-center gap-1.5">
									<span class="text-sm font-medium text-foreground">{node.name}</span>
									{#if isManual}
										<span
											class="inline-flex items-center gap-0.5 rounded border px-1.5 py-0.5 text-[10px] text-muted-foreground"
										>
											<Check class="size-2.5" aria-hidden="true" /> Linked
										</span>
									{:else if isDerived}
										<span class="rounded border px-1.5 py-0.5 text-[10px] text-muted-foreground">
											From session
										</span>
									{/if}
								</div>
								<p class="line-clamp-2 text-xs text-muted-foreground">{node.statement}</p>
							</div>
						</button>
					</li>
				{/each}
			{/if}
		</ul>
		<Dialog.Footer>
			<Button variant="outline" size="sm" onclick={onclose}>Done</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
