<script lang="ts">
	let {
		propositions,
		chains,
		teachSessions,
		practiceSessions,
		codeSessions,
		chatSessions = 0,
		importedNotes
	}: {
		propositions: number;
		chains: number;
		teachSessions: number;
		practiceSessions: number;
		codeSessions: number;
		chatSessions?: number;
		importedNotes: number;
	} = $props();
	const empty = $derived(
		propositions === 0 &&
			chains === 0 &&
			teachSessions === 0 &&
			practiceSessions === 0 &&
			codeSessions === 0 &&
			chatSessions === 0 &&
			importedNotes === 0
	);
	const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
</script>

<div data-testid="knowledge-summary" class="flex flex-col items-center text-center">
	<div class="flex flex-col gap-1 text-sm text-muted-foreground">
		<p>{count(propositions, 'proposition', 'propositions')}</p>
		<p>{count(chains, 'chain', 'chains')}</p>
	</div>
	<div class="h-4" aria-hidden="true"></div>
	<p class="text-sm text-muted-foreground">
		{count(teachSessions, 'teaching session', 'teaching sessions')}
	</p>
	<p class="mt-1 text-sm text-muted-foreground">
		{count(practiceSessions, 'practice session', 'practice sessions')}
	</p>
	<p class="mt-1 text-sm text-muted-foreground">
		{count(codeSessions, 'code session', 'code sessions')}
	</p>
	<p class="mt-1 text-sm text-muted-foreground">
		{count(chatSessions, 'chat session', 'chat sessions')}
	</p>
	<div class="h-4" aria-hidden="true"></div>
	<p class="text-sm text-muted-foreground">
		{count(importedNotes, 'imported note', 'imported notes')}
	</p>
	{#if empty}
		<div class="pt-2 text-xs text-muted-foreground/70">
			<p>Start a session to begin learning.</p>
			<p class="mt-1">Add your notes with the Extract files button.</p>
		</div>
	{/if}
</div>
