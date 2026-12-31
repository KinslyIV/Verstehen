<script lang="ts">
	import { isTerminalFocused } from '#lib/code/focus.js';
	import { compactMode } from '#lib/layout/compact-mode.svelte.js';
	import { hasOpenOverlay } from '#lib/questions/keyboard.js';
	import EdgeWatch from './edge-watch.svelte';

	let { region }: { region: HTMLElement | null } = $props();
	const edge = compactMode.left;
	const overSidebar = {};
	const dragging = {};

	$effect(() => {
		const element = region;
		if (!element) return;
		const listeners = {
			pointerenter: () => compactMode.active && edge.pointerOver(overSidebar, true),
			pointerleave: () => edge.pointerOver(overSidebar, false),
			dragstart: () => compactMode.active && edge.pointerOver(dragging, true),
			dragend: () => edge.pointerOver(dragging, false),
			focusin: () => compactMode.active && edge.focusIn(),
			focusout: () => edge.settle()
		};
		const detach = edge.attach(element);
		for (const [type, listener] of Object.entries(listeners))
			element.addEventListener(type, listener);
		return () => {
			for (const [type, listener] of Object.entries(listeners))
				element.removeEventListener(type, listener);
			listeners.pointerleave();
			listeners.dragend();
			detach();
		};
	});

	/** An open dialog or menu holds the sidebar, and it hides once the body no longer shows one. */
	$effect(() => {
		if (!edge.revealed) return;
		const watcher = new MutationObserver(() => edge.settle());
		watcher.observe(document.body, { childList: true, subtree: true });
		return () => watcher.disconnect();
	});

	function pointerDown(event: PointerEvent) {
		if (!(event.target instanceof Node) || region?.contains(event.target) || hasOpenOverlay())
			return;
		edge.release();
	}

	/** Runs before the page's own Escape (such as aborting a turn), but leaves it to terminals, menus and sidebar fields. */
	function keyDown(event: KeyboardEvent) {
		if (event.key !== 'Escape' || event.isComposing || !edge.revealed || hasOpenOverlay()) return;
		if (isTerminalFocused(event.target)) return;
		if (event.target instanceof Element && event.target.closest('[role="menu"]')) return;
		if (event.target instanceof HTMLInputElement && region?.contains(event.target)) return;
		event.preventDefault();
		event.stopPropagation();
		edge.close();
	}
</script>

<EdgeWatch {edge} side="left" active={compactMode.active} testid="sidebar-frame-edge" />

<!-- Native drags send no pointer events, so the next pointer move ends a drag whose end was lost. -->
<svelte:window
	onpointerdowncapture={pointerDown}
	onpointermovecapture={() => edge.pointerOver(dragging, false)}
	onkeydowncapture={keyDown}
/>
