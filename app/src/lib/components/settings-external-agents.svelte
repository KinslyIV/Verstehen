<script lang="ts">
	import { onMount } from 'svelte';
	import {
		listExternalIntegrations,
		manageExternalIntegration,
		type ExternalIntegration,
		type ExternalIntegrationAction
	} from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';

	const names: Record<ExternalIntegration['agent'], string> = {
		claude: 'Claude Code',
		codex: 'Codex',
		pi: 'pi',
		omp: 'Oh My Pi'
	};
	const labels: Record<ExternalIntegration['state'], string> = {
		disabled: 'Disabled',
		installed: 'Enabled',
		outdated: 'Update available',
		repair_needed: 'Needs repair',
		conflict: 'Configuration conflict'
	};
	let config = $state('');
	let integrations = $state<ExternalIntegration[]>();
	let busy = $state(false);
	let error = $state('');
	let clipboardMessage = $state('');

	async function refresh() {
		busy = true;
		error = '';
		try {
			const { agents, executable, data_dir } = await listExternalIntegrations();
			integrations = agents;
			config = JSON.stringify(
				{
					mcpServers: {
						verstehen: { command: executable, args: ['mcp'], env: { VERSTEHEN_DATA_DIR: data_dir } }
					}
				},
				null,
				2
			);
		} catch (cause) {
			error = (cause as Error).message;
		} finally {
			busy = false;
		}
	}

	async function change(agent: ExternalIntegration['agent'], action: ExternalIntegrationAction) {
		busy = true;
		error = '';
		try {
			const updated = await manageExternalIntegration(agent, action);
			integrations = integrations?.map((row) => (row.agent === updated.agent ? updated : row));
		} catch (cause) {
			error = (cause as Error).message;
		} finally {
			busy = false;
		}
	}

	async function copyConfig() {
		try {
			await navigator.clipboard.writeText(config);
			clipboardMessage = 'Copied MCP config.';
		} catch {
			clipboardMessage = 'Clipboard unavailable. Select the config to copy it.';
		}
	}

	onMount(() => void refresh());
</script>

<div class="mt-6 space-y-4">
	<div class="flex flex-wrap items-start justify-between gap-3">
		<div class="max-w-prose space-y-2 text-sm text-muted-foreground">
			<p>
				Enable an integration to give the agent read-only access to your knowledge graph and session
				transcripts.
			</p>
			<p>
				When you turn on teaching in a conversation, Verstehen imports the full conversation,
				including earlier messages and messages sent while capture was paused. Your messages and the
				agent’s replies are stored on this device. Verstehen omits reasoning and tool activity.
				Graph extraction can send the saved text to your configured model.
			</p>
		</div>
		<Button variant="outline" size="sm" disabled={busy} onclick={refresh}>Refresh</Button>
	</div>

	{#if error}<p role="alert" class="text-sm text-destructive">{error}</p>{/if}
	{#if !integrations && busy}
		<p role="status" class="text-sm text-muted-foreground">Checking local integrations…</p>
	{/if}

	{#each integrations ?? [] as row (row.agent)}
		<div
			role="group"
			aria-label={names[row.agent]}
			class="flex flex-wrap items-start justify-between gap-3 rounded-xl border bg-card p-4"
		>
			<div class="min-w-0 flex-1 basis-64 space-y-1">
				<h3 class="text-sm font-medium">{names[row.agent]}</h3>
				<p
					role="status"
					class={[
						'text-sm',
						row.state === 'conflict' ? 'text-destructive' : 'text-muted-foreground'
					]}
				>
					{labels[row.state]}{row.available ? '' : ' · App not detected'}
				</p>
				{#if row.detail}<p class="text-sm break-words text-muted-foreground">{row.detail}</p>{/if}
				{#if row.enabled && row.hint}
					<p class="text-sm break-words text-muted-foreground">{row.hint}</p>
				{/if}
				{#if row.agent === 'codex' && !row.enabled}
					<p class="text-sm text-muted-foreground">
						Codex may ask you to review and trust the Verstehen hooks in <code>/hooks</code>.
					</p>
				{/if}
			</div>
			<div class="flex flex-wrap gap-2">
				{#if row.state === 'disabled'}
					<Button
						variant="outline"
						size="sm"
						disabled={busy || !row.available}
						onclick={() => change(row.agent, 'install')}
					>
						Enable
					</Button>
				{:else if row.state === 'repair_needed'}
					<Button
						variant="outline"
						size="sm"
						disabled={busy}
						onclick={() => change(row.agent, 'repair')}
					>
						Repair
					</Button>
				{:else if row.state === 'outdated'}
					<Button
						variant="outline"
						size="sm"
						disabled={busy}
						onclick={() => change(row.agent, 'update')}
					>
						Update
					</Button>
				{/if}
				{#if row.enabled}
					<Button
						variant="outline"
						size="sm"
						disabled={busy}
						onclick={() => change(row.agent, 'disable')}
					>
						Disable
					</Button>
				{/if}
			</div>
		</div>
	{/each}

	<div class="space-y-3 rounded-xl border bg-card p-4">
		<div class="flex flex-wrap items-start justify-between gap-3">
			<div>
				<h3 class="text-sm font-medium">Other MCP clients</h3>
				<p class="text-sm text-muted-foreground">
					Add this configuration to a local MCP client that supports stdio.
				</p>
			</div>
			<Button variant="outline" size="sm" disabled={!config} onclick={copyConfig}>
				Copy MCP config
			</Button>
		</div>
		<pre class="overflow-x-auto rounded-md bg-muted p-3 text-xs"><code>{config}</code></pre>
		<p role="status" class="text-sm text-muted-foreground">{clipboardMessage}</p>
	</div>
</div>
