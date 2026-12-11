<script lang="ts">
	import type { Snippet } from 'svelte';
	import { LoaderCircle } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	let {
		prefix,
		label,
		summary,
		decided,
		pending,
		error,
		disabled = false,
		canApply,
		ondecide,
		children
	}: {
		prefix: string;
		label: string;
		summary?: string;
		decided: boolean;
		pending?: 'apply' | 'dismiss';
		error: string | null;
		disabled?: boolean;
		canApply: boolean;
		ondecide: (action: 'apply' | 'dismiss') => void;
		children: Snippet;
	} = $props();
</script>

<div
	data-testid={`${prefix}-card`}
	data-state={decided ? 'decided' : 'open'}
	class="space-y-3 rounded-xl border bg-card p-4 text-sm text-card-foreground"
>
	<span
		class="inline-flex items-center gap-1 rounded-md border bg-muted/40 px-2 py-0.5 text-xs font-medium tracking-wide text-muted-foreground uppercase"
	>
		{label}
	</span>
	{#if summary === undefined}
		<p class="text-muted-foreground">This proposal can no longer be read.</p>
	{:else}
		<p data-testid={`${prefix}-summary`} class="font-medium break-words">{summary}</p>
		{@render children()}
		{#if !decided}
			<div class="flex flex-wrap items-center justify-end gap-2">
				<Button
					variant="ghost"
					size="sm"
					disabled={!!pending || disabled}
					onclick={() => ondecide('dismiss')}
				>
					{#if pending === 'dismiss'}<LoaderCircle
							class="size-3.5 animate-spin"
							aria-hidden="true"
						/> Dismissing…{:else}Dismiss{/if}
				</Button>
				<Button
					size="sm"
					disabled={!!pending || !canApply || disabled}
					onclick={() => ondecide('apply')}
				>
					{#if pending === 'apply'}<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" /> Applying…{:else}Apply{/if}
				</Button>
			</div>
		{/if}
		{#if error && !decided}<p
				role="alert"
				data-testid={`${prefix}-error`}
				class="text-xs text-destructive"
			>
				{error}
			</p>{/if}
	{/if}
</div>
