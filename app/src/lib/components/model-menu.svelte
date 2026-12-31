<script lang="ts">
	import { tick } from 'svelte';
	import {
		Check,
		Sparkles,
		Bot,
		Orbit,
		Search,
		SquareTerminal,
		Star,
		Server
	} from '@lucide/svelte';
	import type {
		Account,
		CatalogModel,
		ModelCatalog,
		ModelPick,
		SessionKind
	} from '#lib/api/client.js';
	import { favoriteModels } from '#lib/models/favorites.svelte.js';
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
		busy = false,
		notice = null,
		showTabs = true,
		refreshing = false,
		scope
	}: {
		catalog: ModelCatalog;
		pick?: ModelPick | null;
		tab?: ModelTab;
		kind?: SessionKind;
		ontab: (tab: ModelTab) => void;
		onpick: (pick: ModelPick) => void;
		busy?: boolean;
		notice?: string | null;
		showTabs?: boolean;
		refreshing?: boolean;
		/** Says where the current tab's choice applies, e.g. "This session". */
		scope?: string;
	} = $props();
	let query = $state('');
	let list = $state<HTMLDivElement>();
	let groups = $derived(matchingModels(tabAccounts(catalog, tab, kind), tab, query));
	let favorites = $derived.by(() => {
		const result: { account: Account; model: CatalogModel }[] = [];
		for (const fav of favoriteModels.items) {
			const group = groups.find((item) => item.account.id === fav.account);
			const found = group?.models.find((item) => item.id === fav.model);
			if (group && found) result.push({ account: group.account, model: found });
		}
		return result;
	});
	let remainingGroups = $derived(
		groups.flatMap((group) => {
			const models = group.models.filter((item) => !favoriteModels.has(group.account.id, item.id));
			return models.length || group.note ? [{ ...group, models }] : [];
		})
	);
	let model = $derived(modelFor(catalog, pick));
	let levels = $derived(model?.thinking_levels ?? []);
	let status = $derived(notice ?? (refreshing ? 'Refreshing models…' : null));
	const chosen = (account: string, id: string) => pick?.account === account && pick?.model === id;

	async function toggleFavorite(accountId: string, modelId: string) {
		favoriteModels.toggle(accountId, modelId);
		await tick();
		const key = `${accountId}\0${modelId}`;
		const buttons = list?.querySelectorAll<HTMLButtonElement>('[data-favorite-toggle]') ?? [];
		for (const button of buttons) {
			if (button.dataset.favoriteKey === key) {
				button.focus();
				break;
			}
		}
	}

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
		/>{:else if kind === 'codex'}<SquareTerminal
			class="size-3.5 shrink-0"
		/>{:else if kind === 'custom'}<Server class="size-3.5 shrink-0" />{:else}<Bot
			class="size-3.5 shrink-0"
		/>{/if}
{/snippet}

{#snippet modelRow(account: Account, item: CatalogModel, showAccount: boolean)}
	{@const selected = chosen(account.id, item.id)}
	{@const starred = favoriteModels.has(account.id, item.id)}
	<div
		class={cn(
			'group/row flex items-center gap-0.5 rounded-md hover:bg-muted',
			selected && 'bg-secondary'
		)}
	>
		<button
			type="button"
			data-model-option
			onkeydown={walk}
			aria-pressed={selected}
			disabled={busy}
			class={cn(
				'flex min-h-8 min-w-0 flex-1 items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm outline-none focus-visible:bg-muted focus-visible:ring-2 focus-visible:ring-ring/50 disabled:opacity-50 coarse:min-h-11',
				selected && 'font-medium'
			)}
			onclick={() => onpick(pickModel(account.id, item, pick))}
		>
			<span class="flex min-w-0 flex-1 items-center gap-1.5">
				{#if showAccount}<span class="text-muted-foreground">
						{@render accountIcon(account.kind)}
					</span>{/if}
				<span class="min-w-0 wrap-anywhere">{item.name}</span>
				{#if showAccount}<span class="shrink-0 truncate text-xs font-normal text-muted-foreground">
						· {accountName(account)}
					</span>{/if}
			</span>
			{#if selected}<Check aria-hidden="true" class="size-3.5 shrink-0" />{/if}
		</button>
		<button
			type="button"
			data-favorite-toggle
			data-favorite-key={`${account.id}\0${item.id}`}
			aria-pressed={starred}
			aria-label={starred
				? `Remove ${item.name} (${accountName(account)}) from favorites`
				: `Add ${item.name} (${accountName(account)}) to favorites`}
			title={starred ? 'Remove from favorites' : 'Add to favorites'}
			class={cn(
				'flex size-7 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-opacity outline-none hover:text-foreground focus-visible:opacity-100 focus-visible:ring-2 focus-visible:ring-ring/50 coarse:size-10 coarse:opacity-100',
				starred
					? 'text-amber-500 opacity-100 hover:text-amber-500 dark:text-amber-400 dark:hover:text-amber-400'
					: 'opacity-0 group-focus-within/row:opacity-100 group-hover/row:opacity-100'
			)}
			onclick={() => void toggleFavorite(account.id, item.id)}
		>
			<Star aria-hidden="true" class={cn('size-3.5', starred && 'fill-current')} />
		</button>
	</div>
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
			class="px-3 pt-2.5 text-xs font-medium text-muted-foreground"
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
			class="h-9 w-full rounded-md border border-input bg-background pr-2 pl-8 text-[13px] outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 coarse:h-11 coarse:text-base"
		/>
	</div>
	<div bind:this={list} class="h-[min(17rem,40vh)] overflow-y-auto p-2" aria-label="Models">
		{#if favorites.length}
			<div role="group" aria-label="Favorites" class="mb-2 last:mb-0">
				<p
					class="flex items-center gap-1.5 px-2 pt-1 pb-1 text-xs font-medium text-muted-foreground"
				>
					<Star class="size-3.5 shrink-0" aria-hidden="true" />
					<span class="min-w-0 truncate">Favorites</span>
				</p>
				{#each favorites as item (`${item.account.id}\0${item.model.id}`)}
					{@render modelRow(item.account, item.model, true)}
				{/each}
			</div>
		{/if}
		{#each remainingGroups as group (group.account.id)}
			<div role="group" aria-label={accountName(group.account)} class="mb-2 last:mb-0">
				<p
					class="flex items-center gap-1.5 px-2 pt-1 pb-1 text-xs font-medium text-muted-foreground"
				>
					{@render accountIcon(group.account.kind)}
					<span class="min-w-0 truncate">{accountName(group.account)}</span>
				</p>
				{#each group.models as item (item.id)}
					{@render modelRow(group.account, item, false)}
				{/each}
				{#if group.note}<p class="px-2 py-1 text-xs leading-5 text-muted-foreground">
						{group.note}
					</p>{/if}
			</div>
		{/each}
		{#if !favorites.length && !remainingGroups.length}<p
				class="p-2 text-xs leading-5 text-muted-foreground"
			>
				{query.trim()
					? 'No models match.'
					: tab === 'vision'
						? 'No image models available.'
						: 'Connect an account in Settings.'}
			</p>{/if}
	</div>
	{#if levels.length}
		<div class="border-t px-3 py-2.5" role="group" aria-label="Thinking levels">
			<p class="mb-1.5 text-xs font-medium text-muted-foreground">Thinking</p>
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
	{#if status}
		<div class="flex min-h-10 items-center border-t px-3 py-2">
			<p role="status" class="line-clamp-2 min-w-0 text-xs text-muted-foreground" title={status}>
				{status}
			</p>
		</div>
	{/if}
</div>
