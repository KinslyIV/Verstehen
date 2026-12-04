<script lang="ts">
	import { TriangleAlert } from '@lucide/svelte';
	import { commandText, toolList, type Preview } from './settings-proposal.js';

	let {
		preview,
		decided
	}: { preview: Extract<Preview, { kind: 'mcp_command' }>; decided: boolean } = $props();

	const environment = $derived(Object.entries(preview.env_set));
</script>

<div class="space-y-2 text-xs">
	{#if !decided}
		<p
			data-testid="settings-proposal-warning"
			class="flex items-start gap-2 rounded-md border border-destructive/50 bg-destructive/10 p-2 font-medium"
		>
			<TriangleAlert class="mt-px size-3.5 shrink-0 text-destructive" aria-hidden="true" />
			Applying runs this program on this computer and runs Test connection.
		</p>
	{/if}
	{#if preview.current}
		<p class="wrap-anywhere text-muted-foreground">
			Saved now: <code>{commandText(preview.current.command, preview.current.args)}</code>
		</p>
	{/if}
	<dl class="space-y-1.5">
		<div>
			<dt class="text-muted-foreground">Program</dt>
			<dd>
				<code data-testid="settings-proposal-executable" class="wrap-anywhere whitespace-pre-wrap">
					{preview.executable}
				</code>
			</dd>
		</div>
		<div>
			<dt class="text-muted-foreground">Arguments ({preview.args.length})</dt>
			<dd>
				{#if preview.args.length}
					<ol class="space-y-0.5">
						{#each preview.args as arg, index (index)}
							<li>
								<code
									data-testid="settings-proposal-arg"
									class="rounded bg-muted px-1 wrap-anywhere whitespace-pre-wrap"
								>
									{arg || '""'}
								</code>
							</li>
						{/each}
					</ol>
				{:else}none{/if}
			</dd>
		</div>
		<div>
			<dt class="text-muted-foreground">Environment variables added or changed</dt>
			<dd>
				{#each environment as [name, value] (name)}
					<div>
						<code data-testid="settings-proposal-env" class="wrap-anywhere whitespace-pre-wrap">
							{name}={value}
						</code>
					</div>
				{:else}none{/each}
			</dd>
		</div>
		{#if preview.env_kept.length}
			<div>
				<dt class="text-muted-foreground">Kept with their saved values</dt>
				<dd class="wrap-anywhere">{toolList(preview.env_kept)}</dd>
			</div>
		{/if}
		{#if preview.env_removed.length}
			<div>
				<dt class="text-muted-foreground">Removed</dt>
				<dd class="wrap-anywhere">{toolList(preview.env_removed)}</dd>
			</div>
		{/if}
	</dl>
</div>
