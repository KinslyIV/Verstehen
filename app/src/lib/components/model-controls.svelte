<script lang="ts">
	import { onMount } from 'svelte';
	import { Popover } from 'bits-ui';
	import { ChevronDown } from '@lucide/svelte';
	import {
		setModelSlot,
		setDefaultModel,
		setSessionModel,
		type ModelPick,
		type SessionKind
	} from '#lib/api/client.js';
	import { models } from '#lib/models/catalog.svelte.js';
	import {
		canBeDefault,
		modelFor,
		modelLabel,
		cycleLevel,
		samePick,
		type ModelTab
	} from '#lib/models/picks.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { layout } from '#lib/layout/tiers.svelte.js';
	import ModelMenu from './model-menu.svelte';
	let {
		pick,
		sessionId,
		kind,
		onpick,
		notice,
		open = $bindable(false),
		onopened,
		initialTab = 'strong',
		shortcuts = true,
		label,
		onchanged,
		tabs = true,
		saveMain = false
	}: {
		pick?: ModelPick | null;
		sessionId?: string;
		kind?: SessionKind;
		onpick: (pick: ModelPick) => void;
		notice?: string | null;
		open?: boolean;
		onopened?: () => void;
		initialTab?: ModelTab;
		shortcuts?: boolean;
		label?: string;
		onchanged?: () => void;
		tabs?: boolean;
		/** Settings: Main saves the default for new sessions at once instead of picking locally. */
		saveMain?: boolean;
	} = $props();
	let catalog = $derived(models.catalog);
	let tab = $state<ModelTab>('strong');
	let content = $state<HTMLElement | null>(null);
	let busy = $state(false);
	let error = $state<string | null>(null);
	let main = $derived(pick ?? catalog?.slots.strong);
	let selection = $derived(tab === 'strong' ? main : catalog?.slots[tab]);
	let scope = $derived(
		tab !== 'strong'
			? 'Saved for every session'
			: saveMain
				? 'Saved for new sessions'
				: sessionId
					? 'This session only'
					: 'This new session only'
	);
	async function opened(value: boolean) {
		open = value;
		if (value) {
			tab = initialTab;
			onopened?.();
			void models.load();
		}
	}
	async function apply(value: ModelPick) {
		if (busy) return;
		const target = tab;
		busy = true;
		error = null;
		try {
			if (target === 'strong' && !saveMain) {
				if (sessionId) await setSessionModel(sessionId, value);
				onpick(value);
			} else {
				await setModelSlot(target, value);
				await models.load();
				onchanged?.();
			}
		} catch (cause) {
			error = (cause as Error).message;
		} finally {
			busy = false;
		}
	}
	async function makeDefault() {
		if (!main || busy) return;
		busy = true;
		error = null;
		try {
			await setDefaultModel(main);
			await models.load();
			onchanged?.();
		} catch (cause) {
			error = (cause as Error).message;
		} finally {
			busy = false;
		}
	}
	function keyboard(event: KeyboardEvent) {
		if (!shortcuts) return;
		if (document.querySelector('[data-slot="dialog-content"]')) return;
		if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
			event.preventDefault();
			void opened(true);
		} else if (event.shiftKey && event.key === 'Tab') {
			const target = event.target;
			if (
				!(target instanceof HTMLElement) ||
				!target.isContentEditable ||
				!target.closest('[data-model-shortcuts]')
			)
				return;
			const model = modelFor(catalog, main);
			if (!main || !model?.thinking_levels?.length || busy) return;
			event.preventDefault();
			tab = 'strong';
			void apply(cycleLevel(main, model));
		}
	}
	onMount(() => {
		if (!catalog) void models.load();
		window.addEventListener('keydown', keyboard);
		return () => window.removeEventListener('keydown', keyboard);
	});
</script>

<div class="max-w-80 min-w-0" class:mr-auto={shortcuts}>
	<Popover.Root {open} onOpenChange={(value) => void opened(value)}>
		<Popover.Trigger>
			{#snippet child({ props })}<Button
					{...props}
					aria-label={label ?? 'Choose model'}
					variant="ghost"
					size="sm"
					title={shortcuts ? 'Choose model (Ctrl+K)' : undefined}
					class="max-w-full rounded-md px-2 text-[13px] text-muted-foreground"
				>
					<span class="truncate">
						{modelLabel(catalog, initialTab === 'strong' ? main : catalog?.slots[initialTab])}
					</span>
					<ChevronDown class="size-3" />
				</Button>{/snippet}
		</Popover.Trigger>
		<Popover.Portal>
			<Popover.Content
				bind:ref={content}
				onOpenAutoFocus={(event) => {
					tab = initialTab;
					if (layout.coarse) return;
					event.preventDefault();
					content?.querySelector<HTMLInputElement>('input[type="search"]')?.focus();
				}}
				side="top"
				align="start"
				sideOffset={12}
				collisionPadding={12}
				class="z-50 overflow-hidden rounded-xl border bg-popover text-popover-foreground shadow-xl outline-none"
			>
				{#if catalog}<ModelMenu
						{catalog}
						pick={selection}
						{tab}
						{kind}
						ontab={(value) => (tab = value)}
						onpick={(value) => void apply(value)}
						ondefault={!saveMain && tab === 'strong' && canBeDefault(catalog, main)
							? () => void makeDefault()
							: undefined}
						{scope}
						defaultSaved={samePick(main, catalog.slots.strong)}
						{busy}
						notice={notice ?? error ?? models.error}
						showTabs={tabs}
						refreshing={models.refreshing}
					/>{:else}<p class="p-4 text-sm">{error ?? models.error ?? 'Loading models…'}</p>{/if}
			</Popover.Content>
		</Popover.Portal>
	</Popover.Root>
	{#if error && !open}<p role="alert" class="px-3 text-xs text-destructive">
			Not saved: {error}
		</p>{/if}
</div>
