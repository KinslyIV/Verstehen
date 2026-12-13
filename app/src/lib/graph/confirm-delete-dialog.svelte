<script lang="ts">
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import type { Snippet } from 'svelte';
	import { deleteFailureText } from './delete-copy.js';

	/** The shell of every delete dialog: one destructive action that cannot close or rerun while busy. */
	let {
		label,
		testid,
		prefix,
		title,
		names,
		namesTestid,
		retry,
		blocked = false,
		failureText = deleteFailureText,
		action,
		onclose,
		children
	}: {
		label: string;
		testid: string;
		/** Test id prefix of the cancel, confirm, failure, and retry controls. */
		prefix: string;
		title: string;
		names: string;
		namesTestid: string;
		retry: 'alert' | 'confirm';
		blocked?: boolean;
		failureText?: (cause: unknown) => string;
		/** Resolves once deleted; the caller closes the dialog. A throw shows the failure. */
		action: () => Promise<void>;
		onclose: () => void;
		children: Snippet<[busy: boolean]>;
	} = $props();
	let busy = $state(false);
	let failure = $state('');

	async function run() {
		if (busy || blocked) return;
		busy = true;
		failure = '';
		try {
			await action();
		} catch (cause) {
			failure = failureText(cause);
			busy = false;
		}
	}
</script>

<Dialog.Root
	open
	onOpenChange={(open) => {
		if (!open && !busy) onclose();
	}}
>
	<Dialog.Content
		showCloseButton={false}
		class="sm:max-w-lg"
		aria-label={label}
		data-testid={testid}
	>
		<Dialog.Header>
			<Dialog.Title class="text-sm text-destructive">{title}</Dialog.Title>
			<Dialog.Description class="font-mono text-foreground" data-testid={namesTestid}>
				{names}
			</Dialog.Description>
		</Dialog.Header>
		{@render children(busy)}
		{#if failure && retry === 'confirm'}
			<p role="alert" data-testid="{prefix}delete-failure" class="text-xs">{failure}</p>
		{:else if failure}
			<div
				role="alert"
				data-testid="{prefix}delete-failure"
				class="flex items-center gap-3 rounded-sm border px-3 py-2 text-xs"
			>
				<span>{failure}</span>
				<button
					type="button"
					data-testid="{prefix}delete-retry"
					class="underline-offset-2 hover:underline disabled:opacity-40"
					disabled={busy}
					onclick={() => void run()}
				>
					Try again
				</button>
			</div>
		{/if}
		<Dialog.Footer>
			<Button variant="ghost" data-testid="{prefix}delete-cancel" disabled={busy} onclick={onclose}>
				Cancel
			</Button>
			<Button
				variant="destructive"
				data-testid="{prefix}delete-confirm"
				disabled={busy || blocked}
				onclick={() => void run()}
			>
				{busy ? 'Deleting…' : failure && retry === 'confirm' ? 'Try again' : 'Delete'}
			</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
