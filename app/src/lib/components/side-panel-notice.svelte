<script lang="ts">
	import { X } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import {
		SIDE_PANEL_NOTICE_MS,
		type SidePanelNotice
	} from '#lib/layout/side-panel-notices.svelte.js';

	let {
		notice,
		onopen,
		ondismiss
	}: { notice: SidePanelNotice; onopen: () => void; ondismiss: () => void } = $props();
	let hovered = $state(false);
	let focused = $state(false);

	/** A click must not take the focus from where the learner is typing. */
	const keepFocus = (event: MouseEvent) => event.preventDefault();

	/** Leaves after a few seconds, counted again when the notice is replaced or the learner leaves it. */
	$effect(() => {
		void notice;
		if (hovered || focused) return;
		const timer = setTimeout(() => ondismiss(), SIDE_PANEL_NOTICE_MS);
		return () => clearTimeout(timer);
	});
</script>

<div
	role="group"
	class="pointer-events-auto flex items-center gap-1 rounded-lg border bg-popover py-1 pr-1 pl-3 text-[13px] text-popover-foreground shadow-md"
	data-testid="side-panel-notice"
	onpointerenter={() => (hovered = true)}
	onpointerleave={() => (hovered = false)}
	onfocusin={() => (focused = true)}
	onfocusout={() => (focused = false)}
>
	<span class="min-w-0 flex-1 truncate" title={notice.label}>{notice.label}</span>
	<Button
		variant="secondary"
		size="xs"
		data-testid="side-panel-notice-open"
		onmousedown={keepFocus}
		onclick={onopen}
	>
		Open
	</Button>
	<Button
		variant="ghost"
		size="icon-xs"
		aria-label="Dismiss"
		data-testid="side-panel-notice-dismiss"
		onmousedown={keepFocus}
		onclick={ondismiss}
	>
		<X />
	</Button>
</div>
