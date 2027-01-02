<script module lang="ts">
	import { SvelteMap, SvelteSet } from 'svelte/reactivity';
	import { models } from '#lib/models/catalog.svelte.js';

	const selectionWrites = new SvelteSet<Promise<void>>();
	let refreshRunning = false;
	let refreshQueued = false;

	async function scheduleCatalogRefresh() {
		if (refreshRunning) {
			refreshQueued = true;
			return;
		}
		refreshRunning = true;
		try {
			do {
				refreshQueued = models.refreshing;
				await models.refresh();
			} while (refreshQueued);
		} finally {
			refreshRunning = false;
		}
	}
</script>

<script lang="ts">
	import { ChevronRight } from '@lucide/svelte';
	import { onMount, type Snippet } from 'svelte';
	import SettingsSwitch from './settings-switch.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import {
		listCustomEndpoints,
		saveCustomEndpoint,
		setCustomEndpointEnabledModels,
		removeCustomEndpoint,
		updateCustomModel,
		type CustomEndpoint,
		type EndpointInput,
		type OverrideInput
	} from '#lib/api/client.js';
	import { onReconnect } from './settings-reconnect.js';

	let { children }: { children?: Snippet } = $props();
	let endpoints = $state<CustomEndpoint[]>([]);
	let editing = $state<CustomEndpoint | null | undefined>();
	let form = $state<EndpointInput>({ name: '', base_url: '', remove_key: false, model_ids: '' });
	const MODEL_ROW_LIMIT = 100;
	const contextSize = new Intl.NumberFormat('en', { notation: 'compact' });
	let filter = $state<Record<string, string>>({});
	const enabledOnly = new SvelteMap<string, boolean>();
	const openModels = new SvelteMap<string, string>();
	const contextDrafts = new SvelteMap<string, string>();
	const pendingSelections = new SvelteMap<string, SvelteSet<string>>();
	let busy = $state(false);
	let error = $state('');
	let loaded = false;
	let disposed = false;

	async function load() {
		try {
			if (selectionWrites.size) await Promise.all(selectionWrites);
			if (disposed) return;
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
		if (endpoint && pendingSelections.has(endpoint.id)) return;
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
			void scheduleCatalogRefresh();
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
		if (editing && pendingSelections.has(editing.id)) return;
		void change(async () => {
			const endpoint = await saveCustomEndpoint(form, editing?.id);
			if (editing) {
				if (endpoint.base_url !== editing.base_url) {
					dropDrafts(editing);
					openModels.delete(editing.id);
				}
				replace(endpoint);
			} else endpoints = [...endpoints, endpoint];
			closeForm();
		});
	}

	function remove(endpoint: CustomEndpoint) {
		if (pendingSelections.has(endpoint.id)) return;
		void change(async () => {
			await removeCustomEndpoint(endpoint.id);
			endpoints = endpoints.filter((item) => item.id !== endpoint.id);
			dropDrafts(endpoint);
			openModels.delete(endpoint.id);
			enabledOnly.delete(endpoint.id);
			delete filter[endpoint.id];
		});
	}

	async function saveEnabled(endpoint: CustomEndpoint, enabled: SvelteSet<string>) {
		if (busy || editing !== undefined || disposed) return;
		const { id } = endpoint;
		const saving = pendingSelections.has(id);
		pendingSelections.set(id, enabled);
		error = '';
		if (saving) return;

		const write = persistSelection(endpoint, enabled);
		selectionWrites.add(write);
		try {
			await write;
		} finally {
			selectionWrites.delete(write);
		}
	}

	async function persistSelection(endpoint: CustomEndpoint, enabled: SvelteSet<string>) {
		const { id, base_url } = endpoint;
		const isCurrent = () => endpoints.some((item) => item.id === id && item.base_url === base_url);
		try {
			let selection = enabled;
			while (isCurrent()) {
				const result = await setCustomEndpointEnabledModels(id, [...selection]);
				void scheduleCatalogRefresh();
				if (!isCurrent() || result.base_url !== base_url) return;
				if (!disposed) replace(result);
				const latest = pendingSelections.get(id);
				if (!latest || latest === selection) return;
				selection = latest;
			}
		} catch (cause) {
			if (!disposed && isCurrent()) error = cause instanceof Error ? cause.message : String(cause);
		} finally {
			pendingSelections.delete(id);
		}
	}

	function toggleEnabled(endpoint: CustomEndpoint, modelId: string, checked: boolean) {
		const enabled = new SvelteSet(
			pendingSelections.get(endpoint.id) ??
				endpoint.models.filter((model) => model.enabled).map((model) => model.id)
		);
		if (checked) enabled.add(modelId);
		else enabled.delete(modelId);
		void saveEnabled(endpoint, enabled);
	}

	function contextLabel(model: CustomEndpoint['models'][number]): string {
		const limit = model.context_limit;
		const size = limit % 1024 === 0 ? `${limit / 1024}k` : contextSize.format(limit).toLowerCase();
		return model.context_source === 'reported' ? size : `${size} ${model.context_source}`;
	}

	function correct(id: string, input: OverrideInput, draftKey?: string) {
		if (pendingSelections.has(id)) return;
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
		{@const pending = pendingSelections.get(endpoint.id)}
		{@const enabledCount = pending?.size ?? endpoint.models.filter((model) => model.enabled).length}
		{@const count = endpoint.models.length}
		{@const onlyEnabled = enabledOnly.get(endpoint.id) ?? false}
		{@const matching = endpoint.models.filter(
			(model) =>
				(!onlyEnabled || (pending?.has(model.id) ?? model.enabled)) &&
				model.id.toLowerCase().includes(query.toLowerCase())
		)}
		<article class="space-y-3 rounded-lg border p-4" aria-label={endpoint.name}>
			<div class="flex items-start justify-between gap-2">
				<div class="min-w-0">
					<h4 class="text-sm font-medium wrap-anywhere">{endpoint.name}</h4>
					<p class="text-xs wrap-anywhere text-muted-foreground">{endpoint.base_url}</p>
					<p class="text-xs text-muted-foreground">
						{#if count === 0}
							No models available
						{:else if enabledCount === count}
							Ready · All {count} models enabled
						{:else}
							Ready · {enabledCount} of {count} models enabled
						{/if}
					</p>
				</div>
				<div class="flex gap-1">
					<Button
						variant="ghost"
						size="sm"
						disabled={busy || editing !== undefined || !!pending}
						onclick={() => open(endpoint)}
					>
						Edit
					</Button>
					<Button
						variant="ghost"
						size="sm"
						disabled={busy || editing !== undefined || !!pending}
						onclick={() => remove(endpoint)}
					>
						Remove
					</Button>
				</div>
			</div>
			{#if count > 0}
				<div class="flex flex-wrap items-center gap-2">
					<Input
						class="h-8 min-w-32 flex-1"
						aria-label="Filter models"
						placeholder={count > 10 ? `Search ${count} models…` : 'Filter models'}
						bind:value={filter[endpoint.id]}
					/>
					<div class="flex gap-1">
						<Button
							class="rounded-full"
							variant={onlyEnabled ? 'ghost' : 'secondary'}
							size="sm"
							aria-pressed={!onlyEnabled}
							onclick={() => enabledOnly.set(endpoint.id, false)}
						>
							All ({count})
						</Button>
						<Button
							class="rounded-full"
							variant={onlyEnabled ? 'secondary' : 'ghost'}
							size="sm"
							aria-pressed={onlyEnabled}
							onclick={() => enabledOnly.set(endpoint.id, true)}
						>
							Enabled ({enabledCount})
						</Button>
					</div>
				</div>
				<p class="text-xs text-muted-foreground">
					Tick models to include in the model menu. Click a model to edit context size or thinking.
				</p>
				<div class="max-h-80 divide-y overflow-y-auto rounded-md border">
					{#each matching.slice(0, MODEL_ROW_LIMIT) as model (model.id)}
						{@const draftKey = JSON.stringify([endpoint.id, model.id])}
						{@const isOpen = openModels.get(endpoint.id) === model.id}
						<div>
							<div class="flex items-center gap-2 ps-3">
								<input
									type="checkbox"
									class="size-4 shrink-0 cursor-pointer accent-primary disabled:cursor-default"
									aria-label={`Enable ${model.id}`}
									checked={pending?.has(model.id) ?? model.enabled}
									disabled={busy || editing !== undefined}
									onchange={(event) =>
										toggleEnabled(endpoint, model.id, event.currentTarget.checked)}
								/>
								<button
									type="button"
									class="flex min-w-0 flex-1 items-center gap-2 px-2 py-1.5 text-left text-sm hover:bg-muted/50"
									aria-label={model.id}
									aria-expanded={isOpen}
									onclick={() =>
										isOpen ? openModels.delete(endpoint.id) : openModels.set(endpoint.id, model.id)}
								>
									<span class="flex-1 truncate" title={model.id}>{model.id}</span>
									<span
										class="shrink-0 rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground"
										class:text-amber-600={model.context_source === 'default'}
										class:dark:text-amber-400={model.context_source === 'default'}
									>
										{contextLabel(model)}
									</span>
									{#if model.thinking}
										<span
											class="shrink-0 rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground"
										>
											Thinking
										</span>
									{/if}
									<ChevronRight
										class={`size-3.5 shrink-0 text-muted-foreground transition-transform ${isOpen ? 'rotate-90' : ''}`}
									/>
								</button>
							</div>
							{#if isOpen}
								<div class="space-y-2 border-t bg-muted/20 p-3">
									<p class="text-xs text-muted-foreground">
										Context size {model.context_source === 'default'
											? 'unknown, using 8,192'
											: `${model.context_limit.toLocaleString()} (${model.context_source === 'set' ? 'set by you' : 'reported'})`}
									</p>
									{#if model.context_source === 'default'}
										<p class="text-xs text-muted-foreground">
											The teacher’s instructions alone need more than 8,192 tokens. Set the context
											size the server uses.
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
										<Button type="submit" variant="outline" size="sm" disabled={busy || !!pending}>
											Save context
										</Button>
									</form>

									<div class="flex items-center justify-between gap-2 text-sm">
										<span>Supports thinking</span>
										<SettingsSwitch
											aria-label={`Supports thinking for ${model.id}`}
											checked={model.thinking}
											disabled={busy || !!pending}
											onCheckedChange={(thinking) =>
												correct(endpoint.id, {
													model: model.id,
													context_limit: model.context_override,
													thinking: thinking === model.reported_thinking ? null : thinking
												})}
										/>
									</div>
								</div>
							{/if}
						</div>
					{/each}
				</div>
				<div class="flex items-center justify-between gap-2">
					<p class="text-xs text-muted-foreground">
						{#if matching.length > MODEL_ROW_LIMIT}
							Showing first {MODEL_ROW_LIMIT} of {matching.length} matches — search to narrow.
						{:else}
							{matching.length} {matching.length === 1 ? 'model' : 'models'} shown.
						{/if}
					</p>
					{#if enabledCount > 0}
						<Button
							variant="ghost"
							size="sm"
							disabled={busy || editing !== undefined}
							onclick={() => void saveEnabled(endpoint, new SvelteSet<string>())}
						>
							Disable all
						</Button>
					{/if}
				</div>
			{/if}
		</article>
	{/each}
	{@render children?.()}
</section>
