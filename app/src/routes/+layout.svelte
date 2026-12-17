<script lang="ts">
	import './layout.css';
	import { onMount } from 'svelte';
	import { ModeWatcher } from 'mode-watcher';
	import { afterNavigate } from '$app/navigation';
	import { page } from '$app/state';
	import { clientMode } from '#lib/api/connection.js';
	import { scheduleCleanup } from '#lib/layout/idle-cleanup.js';
	import { returnPath } from '#lib/layout/return-path.svelte.js';
	import { models } from '#lib/models/catalog.svelte.js';
	import NotificationBridge from '#lib/components/notification-bridge.svelte';
	import SystemBars from '#lib/components/system-bars.svelte';
	import { onAndroidBack } from '#lib/session/android-back.js';
	import { copyMarkdownSelection } from '#lib/sidechat/selection.js';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();
	const remote = clientMode() === 'remote';
	const pairing = $derived(page.route.id === '/pair');

	afterNavigate(({ to }) => {
		if (to?.url) returnPath.remember(to.url);
		scheduleCleanup();
	});

	onMount(() => {
		if (!remote) void models.start();
		const stopBack = onAndroidBack();
		const onVisibility = () => {
			if (document.visibilityState === 'hidden') scheduleCleanup({ evictCaches: true });
		};
		document.addEventListener('visibilitychange', onVisibility);
		return () => {
			document.removeEventListener('visibilitychange', onVisibility);
			stopBack();
		};
	});

	$effect(() => {
		if (!remote) return;
		if (pairing) models.reset();
		else void models.start();
	});
</script>

<svelte:document oncopy={copyMarkdownSelection} />

<ModeWatcher defaultMode="dark" />
<SystemBars />
{#if !remote || !pairing}<NotificationBridge />{/if}

{@render children()}
