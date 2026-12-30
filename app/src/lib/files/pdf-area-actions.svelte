<script lang="ts" module>
	/** One way to use the picture; `run` resolves to why it was refused, if it was. */
	export type AreaChoice = { reason?: string; run: () => Promise<string | undefined> };
</script>

<script lang="ts">
	import { Check, Copy, MessageCircleQuestion, MessageSquarePlus } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import SendToPadButton from '#lib/plugins/send-to-pad-button.svelte';
	import type { DrawingPadItem } from '#lib/plugins/types.js';
	import type { PageArea } from './pdf-area.js';

	let {
		area,
		page,
		viewport,
		ask,
		sideChat,
		copy,
		padItem
	}: {
		area: PageArea;
		/** The page element the area is drawn on, and the scroller that shows it. */
		page: HTMLElement;
		viewport: HTMLElement;
		ask?: AreaChoice;
		sideChat?: AreaChoice;
		copy?: AreaChoice;
		padItem: () => Promise<DrawingPadItem>;
	} = $props();

	const GAP = 6;
	const COPIED_MS = 2000;
	let bar = $state<HTMLDivElement>();
	let width = $state(0);
	let height = $state(0);
	let position = $state.raw({ left: 0, top: 0, maxWidth: 0 });
	let busy = $state(false);
	let error = $state<string>();
	let textSelected = $state(false);
	let copied = $state(false);
	const reasons = $derived([
		...new Set([ask?.reason, sideChat?.reason].filter((reason) => reason !== undefined))
	]);

	const clamp = (value: number, low: number, high: number) => Math.max(low, Math.min(value, high));

	/** Under the rectangle's right end, else above it, always inside what the scroller shows. */
	function place() {
		const host = bar?.offsetParent?.getBoundingClientRect();
		if (!host) return;
		const view = viewport.getBoundingClientRect();
		const left = view.left + viewport.clientLeft + GAP;
		const top = view.top + viewport.clientTop + GAP;
		const right = left + viewport.clientWidth - 2 * GAP;
		const bottom = top + viewport.clientHeight - 2 * GAP;
		const box = page.getBoundingClientRect();
		const below = box.top + (area.y + area.height) * box.height + GAP;
		const above = box.top + area.y * box.height - GAP - height;
		const x = box.left + (area.x + area.width) * box.width - width;
		position = {
			left: clamp(x, left, right - width) - host.left,
			top: clamp(below + height > bottom ? above : below, top, bottom - height) - host.top,
			maxWidth: right - left
		};
	}

	$effect(() => {
		void [bar, width, height];
		place();
		const resize = new ResizeObserver(place);
		for (const element of [viewport, page, page.closest('[data-pdf-pages]')])
			if (element) resize.observe(element);
		return () => resize.disconnect();
	});

	async function choose(choice: AreaChoice) {
		busy = true;
		error = undefined;
		try {
			error = await choice.run();
		} finally {
			busy = false;
		}
	}

	async function copyPicture(choice: AreaChoice) {
		await choose(choice);
		copied = error === undefined;
	}

	$effect(() => {
		if (!copied) return;
		const timer = setTimeout(() => (copied = false), COPIED_MS);
		return () => clearTimeout(timer);
	});
</script>

<svelte:document
	onscrollcapture={place}
	onselectionchange={() => (textSelected = window.getSelection()?.isCollapsed === false)}
/>

{#if !textSelected}
	<div
		bind:this={bar}
		bind:offsetWidth={width}
		bind:offsetHeight={height}
		role="toolbar"
		aria-label="Area actions"
		tabindex="-1"
		data-testid="pdf-area-actions"
		class="absolute z-20 flex w-max flex-col items-end gap-1"
		style:left="{position.left}px"
		style:top="{position.top}px"
		style:max-width="{position.maxWidth}px"
		onpointerdown={(event) => event.preventDefault()}
	>
		<div class="flex flex-wrap justify-end gap-1">
			{#if ask}
				<Button
					size="xs"
					variant="outline"
					class="bg-popover shadow-md"
					disabled={busy || ask.reason !== undefined}
					title={ask.reason ?? 'Ask about this area'}
					data-testid="pdf-area-ask"
					onclick={() => void choose(ask)}
				>
					<MessageSquarePlus aria-hidden="true" />Ask
				</Button>
			{/if}
			{#if sideChat}
				<Button
					size="xs"
					variant="outline"
					class="bg-popover shadow-md"
					disabled={busy || sideChat.reason !== undefined}
					title={sideChat.reason ?? 'Ask a side question about this area'}
					data-testid="pdf-area-side-chat"
					onclick={() => void choose(sideChat)}
				>
					<MessageCircleQuestion aria-hidden="true" />Side chat
				</Button>
			{/if}
			{#if copy}
				<Button
					size="xs"
					variant="outline"
					class="bg-popover shadow-md"
					disabled={busy}
					title="Copy this area as a picture"
					data-testid="pdf-area-copy"
					onclick={() => void copyPicture(copy)}
				>
					{#if copied}<Check aria-hidden="true" />Copied{:else}<Copy aria-hidden="true" />Copy{/if}
				</Button>
			{/if}
			<SendToPadButton
				item={padItem}
				class="h-7 rounded-lg border bg-popover text-foreground shadow-md coarse:h-10 [&>button]:h-full [&>button]:px-2 coarse:[&>button]:px-3 [&>span:not(:empty)]:pl-2"
			/>
		</div>
		{#if error}
			<p role="alert" class="rounded-md border bg-popover px-2 py-1 text-xs text-destructive">
				{error}
			</p>
		{/if}
		{#each reasons.filter((reason) => reason !== error) as reason (reason)}
			<p
				class="rounded-md border bg-popover px-2 py-1 text-xs text-muted-foreground shadow-md"
				data-testid="pdf-area-reason"
			>
				{reason}
			</p>
		{/each}
	</div>
{/if}
