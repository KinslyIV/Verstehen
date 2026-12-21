<script lang="ts">
	import { Check, Search } from '@lucide/svelte';
	import type { SessionItem } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Input } from '#lib/components/ui/input/index.js';

	let {
		sessions,
		folderSessionIds,
		linkedIds,
		onlink,
		onclose
	}: {
		sessions: readonly SessionItem[];
		folderSessionIds: ReadonlySet<string>;
		linkedIds: ReadonlySet<string>;
		onlink: (sessionId: string) => Promise<void>;
		onclose: () => void;
	} = $props();

	let query = $state('');
	let showAll = $state(false);
	let busyId = $state<string>();

	const scoped = $derived.by(() =>
		showAll ? sessions : sessions.filter((session) => folderSessionIds.has(session.id))
	);
	const filtered = $derived.by(() => {
		const needle = query.trim().toLowerCase();
		if (!needle) return scoped;
		return scoped.filter((session) => session.title.toLowerCase().includes(needle));
	});

	async function pick(id: string) {
		if (busyId || linkedIds.has(id)) return;
		busyId = id;
		try {
			await onlink(id);
		} finally {
			busyId = undefined;
		}
	}
</script>

<Dialog.Root open onOpenChange={(open) => !open && onclose()}>
	<Dialog.Content class="sm:max-w-lg" data-testid="session-picker-dialog">
		<Dialog.Header>
			<Dialog.Title class="text-sm">Link session</Dialog.Title>
			<Dialog.Description>
				Link an existing session to this block. Concepts extracted from it will appear
				automatically.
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
					placeholder="Search sessions…"
					aria-label="Search sessions"
					data-testid="session-picker-search"
					class="pl-8 text-sm"
				/>
			</div>
			<label class="flex items-center gap-2 text-xs text-muted-foreground select-none">
				<input
					type="checkbox"
					bind:checked={showAll}
					data-testid="session-picker-show-all"
					class="size-3.5 accent-primary"
				/>
				Show sessions from all folders ({sessions.length})
			</label>
		</div>
		<ul
			class="max-h-72 divide-y overflow-y-auto rounded-lg border bg-background/60"
			aria-label="Matching sessions"
		>
			{#if filtered.length === 0}
				<li class="p-4 text-center text-xs text-muted-foreground">No matching sessions found.</li>
			{:else}
				{#each filtered as session (session.id)}
					{@const linked = linkedIds.has(session.id)}
					<li>
						<button
							type="button"
							data-testid="session-picker-option-{session.id}"
							disabled={linked || busyId === session.id}
							onclick={() => void pick(session.id)}
							class="flex w-full items-center gap-2 px-3 py-2 text-left text-sm transition-colors hover:bg-accent/50 disabled:opacity-60"
						>
							<span class="min-w-0 flex-1 truncate">{session.title}</span>
							<span class="shrink-0 text-xs text-muted-foreground capitalize">{session.kind}</span>
							{#if linked}
								<Check class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
							{/if}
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
