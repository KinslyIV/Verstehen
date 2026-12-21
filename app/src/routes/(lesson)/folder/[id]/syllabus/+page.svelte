<script lang="ts">
	import { page } from '$app/state';
	import SyllabusPage from '#lib/syllabus/syllabus-page.svelte';
</script>

{#key page.params.id}
	<SyllabusPage folderId={page.params.id ?? ''} />
{/key}
