<script lang="ts">
	import { MessageCircleQuestion, MessageSquarePlus } from '@lucide/svelte';
	import type { FileReference, PreviewKind } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import {
		fileSelection,
		quoteTooLong,
		referenceOf,
		sideQuote,
		type FileSelection
	} from './file-selection.js';
	import { fileName } from './preview.js';

	let {
		viewport,
		path,
		kind,
		canAsk,
		askDisabledReason = 'Ask unavailable',
		canSideChat,
		onask,
		onsidechat
	}: {
		viewport: HTMLElement | null;
		path: string;
		kind: PreviewKind;
		canAsk: boolean;
		askDisabledReason?: string;
		canSideChat: boolean;
		onask: (reference: FileReference) => void;
		onsidechat: (quote: string) => void;
	} = $props();
	let capture = $state<FileSelection & { x: number; y: number }>();
	let toolbar = $state<HTMLDivElement | null>(null);
	let pointerDown = false;
	const name = $derived(fileName(path));
	const tooLong = $derived(capture ? quoteTooLong(capture.text) : false);
	const askLabel = $derived(tooLong ? 'Shorten selection' : canAsk ? 'Ask' : askDisabledReason);

	function update() {
		capture = undefined;
		const found = viewport && fileSelection(window.getSelection(), viewport, kind);
		if (!found) return;
		const line =
			Array.from(found.range.getClientRects()).findLast(
				(rect) => rect.width > 0 || rect.height > 0
			) ?? found.range.getBoundingClientRect();
		capture = {
			...found,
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

	function finish() {
		window.getSelection()?.removeAllRanges();
		capture = undefined;
	}

	function ask() {
		if (!capture || tooLong || !canAsk) return;
		onask(referenceOf(path, name, capture));
		finish();
	}

	function sideChat() {
		if (!capture || tooLong || !canSideChat) return;
		onsidechat(sideQuote(name, capture.page, capture.text));
		finish();
	}
</script>

<svelte:document
	onselectionchange={() => !pointerDown && update()}
	onpointerdown={press}
	onpointerup={release}
	onscrollcapture={() => capture && update()}
/>

{#if capture}
	<div
		bind:this={toolbar}
		role="toolbar"
		aria-label="Selection actions"
		data-testid="file-selection-toolbar"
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
			data-testid="file-selection-ask"
			class="bg-popover shadow-md"
			onpointerdown={(event) => event.preventDefault()}
			onclick={ask}
		>
			<MessageSquarePlus aria-hidden="true" class="size-3.5" />
			{askLabel}
		</Button>
		<Button
			type="button"
			size="xs"
			variant="outline"
			disabled={tooLong || !canSideChat}
			title={canSideChat
				? 'Ask a side question about this selection'
				: 'Side chat starts after the first lesson step'}
			data-testid="file-selection-side-chat"
			class="bg-popover shadow-md"
			onpointerdown={(event) => event.preventDefault()}
			onclick={sideChat}
		>
			<MessageCircleQuestion aria-hidden="true" class="size-3.5" />
			Side chat
		</Button>
	</div>
{/if}
