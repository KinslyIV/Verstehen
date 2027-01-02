<script lang="ts">
	import { page } from '$app/state';
	import SessionThread from '#lib/components/session-thread.svelte';
	import { onNavigate } from '$app/navigation';
	import { plugins } from '#lib/plugins/plugins.svelte.js';

	import type { PageData } from './$types';

	let { data }: { data: PageData } = $props();

	onNavigate(({ from, to }) => {
		if (from?.params?.id && to && from.url.pathname !== to.url.pathname)
			plugins.sessionLeaving(from.params.id);
	});
</script>

{#key page.params.id}<SessionThread
		id={page.params.id!}
		initial={data.initial}
		problem={page.url.searchParams.get('problem') ?? undefined}
	/>{/key}
