<script lang="ts">
	import { Check, Sparkles, Bot, Orbit, Search, SquareTerminal } from '@lucide/svelte';
	import type { ModelCatalog, ModelPick, SessionKind } from '#lib/api/client.js';
	import {
		accountName,
		modelTabs,
		modelFor,
		pickModel,
		levelName,
		matchingModels,
		tabAccounts,
		type ModelTab
	} from '#lib/models/picks.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { cn } from '#lib/utils.js';
	let {
		catalog,
		pick,
		tab = 'strong',
		kind,
		ontab,
		onpick,
		ondefault,
		busy = false,
		notice = null,
		showTabs = true,
		refreshing = false,
		scope,
		defaultSaved = false
	}: {
		catalog: ModelCatalog;
		pick?: ModelPick | null;
		tab?: ModelTab;
		kind?: SessionKind;
		ontab: (tab: ModelTab) => void;
		onpick: (pick: ModelPick) => void;
		/** Saves the Main pick for new sessions; absent where Main already saves globally. */
		ondefault?: () => void;
		busy?: boolean;
		notice?: string | null;
		showTabs?: boolean;
		refreshing?: boolean;
		/** Says where the current tab's choice applies, e.g. "This session". */
		scope?: string;
		/** The Main pick is already the one new sessions use. */
		defaultSaved?: boolean;
	} = $props();
	let query = $state('');
	let list = $state<HTMLDivElement>();
	let groups = $derived(matchingModels(tabAccounts(catalog, tab, kind), tab, query));
	let model = $derived(modelFor(catalog, pick));
	let levels = $derived(model?.thinking_levels ?? []);
	let status = $derived(notice ?? (refreshing ? 'Refreshing models…' : null));
	const chosen = (account: string, id: string) => pick?.account === account && pick?.model === id;

	/** Up and Down walk the search field and the model buttons; Enter in the field picks the first. */
	function walk(event: KeyboardEvent) {
		if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp' && event.key !== 'Enter') return;
		const options = [...(list?.querySelectorAll<HTMLButtonElement>('[data-model-option]') ?? [])];
		const field = event.target instanceof HTMLInputElement;
		if (event.key === 'Enter') {
			if (!field || !options.length) return;
			event.preventDefault();
			options[0].click();
			return;
		}
		event.preventDefault();
		const at = field ? -1 : options.indexOf(event.target as HTMLButtonElement);
		const next = at + (event.key === 'ArrowDown' ? 1 : -1);
		if (next < 0) list?.parentElement?.querySelector<HTMLInputElement>('input')?.focus();
		else options[Math.min(next, options.length - 1)]?.focus();
	}
</script>

{#snippet accountIcon(kind: string)}
	{#if kind === 'chatgpt'}<Sparkles
			class="size-3.5 shrink-0"
		/>{:else if kind === 'antigravity'}<Orbit
			class="size-3.5 shrink-0"
		/>{:else if kind === 'codex'}<SquareTerminal class="size-3.5 shrink-0" />{:else}<Bot
			class="size-3.5 shrink-0"
		/>{/if}
{/snippet}

<div class="w-[min(24rem,calc(100vw-3rem))] text-sm" aria-label="Model menu" role="group">
	{#if showTabs}<div
			class="flex items-center gap-1 border-b p-2"
			role="tablist"
			aria-label="Model slots"
		>
			{#each modelTabs as item (item.key)}
				<Button
					role="tab"
					aria-selected={tab === item.key}
					variant={tab === item.key ? 'secondary' : 'ghost'}
					size="sm"
					onclick={() => {
						query = '';
						ontab(item.key);
					}}
				>
					{item.label}
				</Button>
			{/each}
		</div>{/if}
	{#if scope}<p
			data-testid="model-scope"
			class="px-3 pt-2.5 text-[0.6875rem] font-medium tracking-wide text-muted-foreground uppercase"
		>
			{scope}
		</p>{/if}
	<div class="relative px-2 pt-2">
		<Search
			aria-hidden="true"
			class="pointer-events-none absolute top-1/2 left-4.5 mt-1 size-3.5 -translate-y-1/2 text-muted-foreground/70"
		/>
		<input
			bind:value={query}
			onkeydown={walk}
			type="search"
			aria-label="Search models"
			placeholder="Search models…"
			spellcheck={false}
			autocomplete="off"
			class="h-8 w-full rounded-md border bg-transparent pr-2 pl-8 text-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 coarse:h-11 coarse:text-base"
		/>
	</div>
	<div bind:this={list} class="h-[min(17rem,42vh)] overflow-y-auto p-2" aria-label="Models">
		{#each groups as group (group.account.id)}
			<div role="group" aria-label={accountName(group.account)} class="mb-2 last:mb-0">
				<p
					class="flex items-center gap-1.5 px-2 pt-1 pb-1 text-[0.6875rem] font-medium tracking-wide text-muted-foreground uppercase"
				>
					{@render accountIcon(group.account.kind)}
					<span class="min-w-0 truncate">{accountName(group.account)}</span>
				</p>
				{#each group.models as item (item.id)}
					<button
						type="button"
						data-model-option
						onkeydown={walk}
						aria-pressed={chosen(group.account.id, item.id)}
						disabled={busy}
						class={cn(
							'flex min-h-8 w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm outline-none hover:bg-muted focus-visible:bg-muted focus-visible:ring-2 focus-visible:ring-ring/50 disabled:opacity-50 coarse:min-h-11',
							chosen(group.account.id, item.id) && 'bg-secondary font-medium'
						)}
						onclick={() => onpick(pickModel(group.account.id, item, pick))}
					>
						<span class="min-w-0 wrap-anywhere">{item.name}</span>
						{#if chosen(group.account.id, item.id)}<Check
								aria-hidden="true"
								class="size-3.5 shrink-0"
							/>{/if}
					</button>
				{/each}
				{#if group.note}<p class="px-2 py-1 text-xs leading-5 text-muted-foreground">
						{group.note}
					</p>{/if}
			</div>
		{/each}
		{#if !groups.length}<p class="p-2 text-xs leading-5 text-muted-foreground">
				{query.trim()
					? 'No models match.'
					: tab === 'vision'
						? 'No image models available.'
						: 'Connect an account in Settings.'}
			</p>{/if}
	</div>
	{#if levels.length}
		<div class="border-t px-3 py-2.5" role="group" aria-label="Thinking levels">
			<p class="mb-1.5 text-[0.6875rem] font-medium tracking-wide text-muted-foreground uppercase">
				Thinking
			</p>
			<div class="flex flex-wrap gap-1">
				{#each levels as level (level)}
					<Button
						variant={pick?.thinking_level === level ? 'secondary' : 'ghost'}
						size="xs"
						aria-pressed={pick?.thinking_level === level}
						class={cn(
							'rounded-md border border-transparent',
							pick?.thinking_level === level && 'border-border'
						)}
						disabled={busy || !pick}
						onclick={() => pick && onpick({ ...pick, thinking_level: level })}
					>
						{levelName(level)}
					</Button>
				{/each}
			</div>
		</div>
	{/if}
	{#if status || ondefault}
		<div class="flex min-h-12 items-center justify-between gap-3 border-t px-3 py-2">
			<p role="status" class="line-clamp-2 min-w-0 text-xs text-muted-foreground" title={status}>
				{status ?? ''}
			</p>
			{#if ondefault}<Button
					variant="outline"
					size="sm"
					class="shrink-0"
					disabled={busy || !pick || tab !== 'strong' || defaultSaved}
					onclick={ondefault}
				>
					{#if defaultSaved}<Check aria-hidden="true" class="size-3.5" /> Used for new sessions{:else}Use
						for new sessions{/if}
				</Button>{/if}
		</div>
	{/if}
</div>
