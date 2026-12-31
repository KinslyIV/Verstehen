<script lang="ts">
	import { onMount, type Snippet } from 'svelte';
	import { SvelteMap } from 'svelte/reactivity';
	import SettingsSwitch from './settings-switch.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import {
		listCustomEndpoints,
		saveCustomEndpoint,
		removeCustomEndpoint,
		updateCustomModel,
		type CustomEndpoint,
		type EndpointInput,
		type OverrideInput
	} from '#lib/api/client.js';
	import { models } from '#lib/models/catalog.svelte.js';
	import { onReconnect } from './settings-reconnect.js';

	let { children }: { children?: Snippet } = $props();
	let endpoints = $state<CustomEndpoint[]>([]);
	let editing = $state<CustomEndpoint | null | undefined>();
	let form = $state<EndpointInput>({ name: '', base_url: '', remove_key: false, model_ids: '' });
	let filter = $state<Record<string, string>>({});
	const contextDrafts = new SvelteMap<string, string>();
	let busy = $state(false);
	let error = $state('');
	let loaded = false;
	let disposed = false;

	async function load() {
		try {
			const list = await listCustomEndpoints();
			if (disposed) return;
			endpoints = list;
			loaded = true;
			error = '';
		} catch (cause) {
			if (!disposed) error = cause instanceof Error ? cause.message : String(cause);
		}
	}

	onMount(() => {
		void load();
		const stop = onReconnect(() => {
			if (!loaded) void load();
		});
		return () => {
			disposed = true;
			stop();
		};
	});

	function open(endpoint: CustomEndpoint | null) {
		editing = endpoint;
		form = {
			name: endpoint?.name ?? '',
			base_url: endpoint?.base_url ?? '',
			api_key: '',
			remove_key: false,
			model_ids: endpoint?.model_ids.join(', ') ?? ''
		};
		error = '';
	}

	async function change(action: () => Promise<void>) {
		if (busy) return;
		busy = true;
		error = '';
		try {
			await action();
			await models.refresh(true);
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause);
		} finally {
			busy = false;
		}
	}

	function replace(endpoint: CustomEndpoint) {
		endpoints = endpoints.map((item) => (item.id === endpoint.id ? endpoint : item));
	}

	function closeForm() {
		form.api_key = '';
		editing = undefined;
	}

	function dropDrafts(endpoint: CustomEndpoint) {
		for (const model of endpoint.models)
			contextDrafts.delete(JSON.stringify([endpoint.id, model.id]));
	}

	function submit(event: SubmitEvent) {
		event.preventDefault();
		void change(async () => {
			const endpoint = await saveCustomEndpoint(form, editing?.id);
			if (editing) {
				if (endpoint.base_url !== editing.base_url) dropDrafts(editing);
				replace(endpoint);
			} else endpoints = [...endpoints, endpoint];
			closeForm();
		});
	}

	function remove(id: string) {
		void change(async () => {
			await removeCustomEndpoint(id);
			endpoints = endpoints.filter((item) => item.id !== id);
		});
	}

	function correct(id: string, input: OverrideInput, draftKey?: string) {
		void change(async () => {
			const result = await updateCustomModel(id, input);
			replace(result);
			if (draftKey !== undefined) contextDrafts.delete(draftKey);
		});
	}

	function correctContext(
		event: SubmitEvent,
		endpoint: CustomEndpoint,
		model: CustomEndpoint['models'][number]
	) {
		event.preventDefault();
		const field = (event.currentTarget as HTMLFormElement).elements.namedItem(
			'context'
		) as HTMLInputElement;
		const context = field.value === '' ? null : field.valueAsNumber;
		correct(
			endpoint.id,
			{ model: model.id, context_limit: context, thinking: model.thinking_override },
			JSON.stringify([endpoint.id, model.id])
		);
	}
</script>

<section class="space-y-4 border-t pt-6" aria-label="Custom endpoints">
	<div class="flex items-center justify-between gap-2">
		<h3 class="font-medium">Custom endpoints</h3>
		<Button
			variant="outline"
			size="sm"
			disabled={busy || editing !== undefined}
			onclick={() => open(null)}
		>
			Add endpoint
		</Button>
	</div>
	{#if editing !== undefined}
		<form
			class="space-y-3 rounded-lg border p-4"
			aria-label={editing ? 'Edit endpoint' : 'Add endpoint'}
			onsubmit={submit}
		>
			<label class="block space-y-1 text-sm">
				<span>Name</span>
				<Input required bind:value={form.name} disabled={busy} />
			</label>
			<label class="block space-y-1 text-sm">
				<span>Address</span>
				<Input
					required
					placeholder="http://localhost:8000/v1"
					bind:value={form.base_url}
					disabled={busy}
				/>
			</label>
			<label class="block space-y-1 text-sm">
				<span>API key (optional)</span>
				<Input
					type="password"
					autocomplete="off"
					value={form.api_key ?? ''}
					oninput={(event) => (form.api_key = event.currentTarget.value)}
					disabled={busy || !!form.remove_key}
				/>
			</label>
			{#if editing?.has_key}
				<p class="text-xs text-muted-foreground">
					Leave the key blank to keep it. Changing the address drops the saved key.
				</p>
				<label class="flex items-center gap-2 text-sm">
					<input type="checkbox" bind:checked={form.remove_key} disabled={busy || !!form.api_key} />
					Remove saved key
				</label>
			{/if}
			<label class="block space-y-1 text-sm">
				<span>Model IDs (optional)</span>
				<Input
					placeholder="Separate IDs with commas or spaces"
					bind:value={form.model_ids}
					disabled={busy}
				/>
			</label>
			<div class="flex gap-2">
				<Button type="submit" size="sm" disabled={busy}>
					{busy ? 'Saving…' : 'Save endpoint'}
				</Button>
				<Button type="button" variant="ghost" size="sm" disabled={busy} onclick={closeForm}>
					Cancel
				</Button>
			</div>
		</form>
	{/if}
	{#if error}<p role="alert" class="text-sm text-destructive">{error}</p>{/if}
	{#each endpoints as endpoint (endpoint.id)}
		{@const query = filter[endpoint.id] ?? ''}
		{@const matching = endpoint.models.filter((model) =>
			model.id.toLowerCase().includes(query.toLowerCase())
		)}
		<article class="space-y-3 rounded-lg border p-4" aria-label={endpoint.name}>
			<div class="flex items-start justify-between gap-2">
				<div class="min-w-0">
					<h4 class="text-sm font-medium wrap-anywhere">{endpoint.name}</h4>
					<p class="text-xs wrap-anywhere text-muted-foreground">{endpoint.base_url}</p>
					<p class="text-xs text-muted-foreground">
						{endpoint.models.length ? 'Ready' : 'No models available'}
					</p>
				</div>
				<div class="flex gap-1">
					<Button
						variant="ghost"
						size="sm"
						disabled={busy || editing !== undefined}
						onclick={() => open(endpoint)}
					>
						Edit
					</Button>
					<Button
						variant="ghost"
						size="sm"
						disabled={busy || editing !== undefined}
						onclick={() => remove(endpoint.id)}
					>
						Remove
					</Button>
				</div>
			</div>
			{#if endpoint.models.length > 10 || query}
				<Input
					aria-label="Filter models"
					placeholder="Filter models"
					bind:value={filter[endpoint.id]}
				/>
			{/if}
			{#each matching.slice(0, 50) as model (model.id)}
				{@const draftKey = JSON.stringify([endpoint.id, model.id])}
				<div class="space-y-2 border-t pt-3">
					<p class="text-sm font-medium wrap-anywhere">{model.id}</p>
					<p class="text-xs text-muted-foreground">
						Context size {model.context_source === 'default'
							? 'unknown, using 8,192'
							: `${model.context_limit.toLocaleString()} (${model.context_source === 'set' ? 'set by you' : 'reported'})`}
					</p>
					{#if model.context_source === 'default'}
						<p class="text-xs text-muted-foreground">
							The teacher’s instructions alone need more than 8,192 tokens. Set the context size the
							server uses.
						</p>
					{/if}

					<form
						class="flex flex-wrap items-end gap-2"
						onsubmit={(event) => correctContext(event, endpoint, model)}
					>
						<label class="block space-y-1 text-xs">
							<span>Context correction</span>
							<Input
								type="number"
								min="1"
								step="1"
								max={Number.MAX_SAFE_INTEGER}
								name="context"
								value={contextDrafts.get(draftKey) ?? model.context_override ?? ''}
								oninput={(event) => contextDrafts.set(draftKey, event.currentTarget.value)}
								disabled={busy}
							/>
						</label>
						<Button type="submit" variant="outline" size="sm" disabled={busy}>Save context</Button>
					</form>

					<div class="flex items-center justify-between gap-2 text-sm">
						<span>Supports thinking</span>
						<SettingsSwitch
							aria-label={`Supports thinking for ${model.id}`}
							checked={model.thinking}
							disabled={busy}
							onCheckedChange={(thinking) =>
								correct(endpoint.id, {
									model: model.id,
									context_limit: model.context_override,
									thinking: thinking === model.reported_thinking ? null : thinking
								})}
						/>
					</div>
				</div>
			{/each}
			{#if matching.length > 50}
				<p class="text-sm text-muted-foreground">
					{matching.length - 50} more models. Use the filter to find them.
				</p>
			{/if}
		</article>
	{/each}
	{@render children?.()}
</section>
