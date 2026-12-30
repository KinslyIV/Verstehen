<script lang="ts">
	import { untrack } from 'svelte';
	import { renameSession } from '#lib/api/client.js';
	import { cn } from '#lib/utils.js';
	let {
		id,
		title,
		onrenamed,
		initiallyEditing = false,
		beside = false,
		oncancel
	}: {
		id: string;
		title: string;
		onrenamed?: (title: string) => void;
		initiallyEditing?: boolean;
		/** Shows a failure next to the field, for a bar too short to hold a second line. */
		beside?: boolean;
		oncancel?: () => void;
	} = $props();
	let editing = $state(untrack(() => initiallyEditing));
	let value = $state(untrack(() => title));
	let saving = $state(false);
	let error = $state<string | null>(null);
	export function edit() {
		value = title;
		editing = true;
		error = null;
	}
	function focus(node: HTMLInputElement) {
		node.focus();
		node.select();
	}
	async function save() {
		if (!editing || saving) return;
		if (!value.trim() || value.trim() === title) {
			editing = false;
			oncancel?.();
			return;
		}
		const targetId = id;
		const notifyRenamed = onrenamed;
		saving = true;
		try {
			const result = await renameSession(targetId, value);
			editing = false;
			notifyRenamed?.(result.title);
		} catch (cause) {
			error = (cause as Error).message;
		} finally {
			saving = false;
		}
	}
</script>

{#snippet field()}
	{#if editing}
		<input
			use:focus
			bind:value
			aria-label="Session title"
			disabled={saving}
			class={cn(
				'rounded border bg-background px-2 py-1 text-sm',
				beside ? 'min-w-24 flex-1' : 'w-full'
			)}
			onblur={() => void save()}
			onkeydown={(event) => {
				if (event.key === 'Escape') {
					editing = false;
					error = null;
					oncancel?.();
					event.preventDefault();
				}
				if (event.key === 'Enter') {
					event.preventDefault();
					void save();
				}
			}}
		/>
	{:else}<button
			class="block max-w-full truncate rounded-md px-1.5 py-1 text-left text-sm font-medium hover:bg-accent"
			title={`Rename “${title}”`}
			onclick={edit}
		>
			{title}
		</button>{/if}
{/snippet}
{#if beside}
	<div class="flex min-w-0 items-center gap-2">
		{@render field()}
		{#if error}<p
				role="alert"
				title={error}
				class="line-clamp-2 min-w-0 shrink text-xs leading-4 text-destructive"
			>
				{error}
			</p>{/if}
	</div>
{:else}
	{@render field()}
	{#if error}<p role="alert" class="text-xs text-destructive">{error}</p>{/if}
{/if}
