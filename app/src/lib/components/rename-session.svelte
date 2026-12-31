<script lang="ts">
	import { untrack } from 'svelte';
	import { Popover } from 'bits-ui';
	import { renameSession } from '#lib/api/client.js';
	let {
		id,
		title,
		onrenamed,
		initiallyEditing = false,
		floatError = false,
		oncancel
	}: {
		id: string;
		title: string;
		onrenamed?: (title: string) => void;
		initiallyEditing?: boolean;
		/** Floats a failure under the field, for a bar too short or narrow to hold it. */
		floatError?: boolean;
		oncancel?: () => void;
	} = $props();
	let editing = $state(untrack(() => initiallyEditing));
	let value = $state(untrack(() => title));
	let saving = $state(false);
	let error = $state<string | null>(null);
	let input = $state<HTMLInputElement | null>(null);
	export function edit() {
		value = title;
		editing = true;
		error = null;
	}
	function finish() {
		editing = false;
		error = null;
	}
	function focus(node: HTMLInputElement) {
		node.focus();
		node.select();
	}
	async function save() {
		if (!editing || saving) return;
		if (!value.trim() || value.trim() === title) {
			finish();
			oncancel?.();
			return;
		}
		const targetId = id;
		const notifyRenamed = onrenamed;
		saving = true;
		try {
			const result = await renameSession(targetId, value);
			finish();
			notifyRenamed?.(result.title);
		} catch (cause) {
			error = (cause as Error).message;
		} finally {
			saving = false;
		}
	}
</script>

{#if editing}
	<input
		bind:this={input}
		use:focus
		bind:value
		aria-label="Session title"
		disabled={saving}
		class="w-full rounded border bg-background px-2 py-1 text-sm"
		onblur={() => void save()}
		onkeydown={(event) => {
			if (event.key === 'Escape') {
				finish();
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
{#if floatError}
	<Popover.Root open={error !== null}>
		<Popover.Portal>
			<Popover.Content
				customAnchor={input}
				side="bottom"
				align="start"
				sideOffset={6}
				collisionPadding={8}
				trapFocus={false}
				onOpenAutoFocus={(event) => event.preventDefault()}
				onCloseAutoFocus={(event) => event.preventDefault()}
				escapeKeydownBehavior="ignore"
				interactOutsideBehavior="ignore"
				class="z-50 max-w-[min(20rem,calc(100vw-1rem))] rounded-md border bg-popover px-2.5 py-1.5 shadow-md"
			>
				<p role="alert" class="text-xs text-destructive">{error}</p>
			</Popover.Content>
		</Popover.Portal>
	</Popover.Root>
{:else if error}<p role="alert" class="text-xs text-destructive">{error}</p>{/if}
