<script lang="ts" generics="T extends { range: Range; text: string }">
	import { Portal } from 'bits-ui';
	import { MessageCircleQuestion, MessageSquarePlus } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { SIDE_QUOTE_MAX_CHARS } from '#lib/sidechat/thread.js';

	let {
		find,
		canAsk,
		askDisabledReason = 'Max 5 quotes',
		canSideChat,
		sideChatDisabledReason,
		onask,
		onsidechat
	}: {
		find: () => T | undefined;
		canAsk: boolean;
		askDisabledReason?: string;
		canSideChat: (found: T) => boolean;
		sideChatDisabledReason: string;
		onask: (found: T) => void;
		onsidechat: (found: T) => void;
	} = $props();
	let capture = $state.raw<{ found: T; x: number; y: number }>();
	let toolbar = $state<HTMLDivElement | null>(null);
	let pointerDown = false;
	const tooLong = $derived(capture ? capture.found.text.length > SIDE_QUOTE_MAX_CHARS : false);
	const sideChatEnabled = $derived(capture ? canSideChat(capture.found) : false);
	const askLabel = $derived(tooLong ? 'Shorten selection' : canAsk ? 'Ask' : askDisabledReason);

	function update() {
		capture = undefined;
		const found = find();
		if (!found) return;
		const line =
			Array.from(found.range.getClientRects()).findLast(
				(rect) => rect.width > 0 || rect.height > 0
			) ?? found.range.getBoundingClientRect();
		capture = {
			found,
			x: Math.max(8, Math.min(line.right - 40, window.innerWidth - 240)),
			y: Math.min(line.bottom + 6, window.innerHeight - 40)
		};
	}

	function press(event: PointerEvent) {
		if (toolbar?.contains(event.target as Node)) return;
		pointerDown = true;
		capture = undefined;
	}

	function release() {
		pointerDown = false;
		update();
	}

	function choose(allowed: boolean, act: (found: T) => void) {
		if (!capture || tooLong || !allowed) return;
		act(capture.found);
		window.getSelection()?.removeAllRanges();
		capture = undefined;
	}
</script>

<svelte:document
	onselectionchange={() => !pointerDown && update()}
	onpointerdown={press}
	onpointerup={release}
	onpointercancel={release}
	onscrollcapture={() => capture && update()}
/>

{#if capture}
	<Portal>
		<div
			bind:this={toolbar}
			role="toolbar"
			aria-label="Selection actions"
			data-testid="selection-toolbar"
			class="fixed z-50 flex gap-1"
			style:left="{capture.x}px"
			style:top="{capture.y}px"
		>
			<Button
				type="button"
				size="xs"
				variant="outline"
				disabled={tooLong || !canAsk}
				title={askLabel}
				data-testid="selection-ask"
				class="bg-popover shadow-md"
				onpointerdown={(event) => event.preventDefault()}
				onclick={() => choose(canAsk, onask)}
			>
				<MessageSquarePlus aria-hidden="true" class="size-3.5" />
				{askLabel}
			</Button>
			<Button
				type="button"
				size="xs"
				variant="outline"
				disabled={tooLong || !sideChatEnabled}
				title={sideChatEnabled
					? 'Ask a side question about this selection'
					: sideChatDisabledReason}
				data-testid="selection-side-chat"
				class="bg-popover shadow-md"
				onpointerdown={(event) => event.preventDefault()}
				onclick={() => choose(sideChatEnabled, onsidechat)}
			>
				<MessageCircleQuestion aria-hidden="true" class="size-3.5" />
				Side chat
			</Button>
		</div>
	</Portal>
{/if}
