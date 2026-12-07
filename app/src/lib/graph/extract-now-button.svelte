<script lang="ts">
	import { ApiError, extractCoverage } from '#lib/api/client.js';
	import { cn } from '#lib/utils.js';

	let {
		sessionId,
		busy,
		complete,
		testid,
		class: className,
		failure,
		unreadable,
		lastFoldedAt = null,
		statusError = null,
		onstarted
	}: {
		sessionId: string;
		busy: boolean;
		complete: boolean;
		testid: string;
		class?: string;
		failure?: string | null;
		unreadable?: string | null;
		lastFoldedAt?: string | null;
		statusError?: string | null;
		onstarted?: () => void | Promise<void>;
	} = $props();
	let requesting = $state(false);
	let refusal = $state<string | null>(null);
	let problem = $derived(
		busy || requesting ? null : (refusal ?? statusError ?? (complete ? null : failure))
	);
	let message = $derived(busy || requesting ? null : (problem ?? unreadable));
	/** Identifies the latest submission, so an older POST's refusal is discarded. */
	let submission = 0;
	let previousSessionId: string | undefined;
	let previousFailure: string | null | undefined;
	let previousFoldedAt: string | null | undefined;
	$effect(() => {
		const normalizedFailure = failure ?? null;
		const normalizedFoldedAt = lastFoldedAt ?? null;
		const sessionChanged = previousSessionId !== undefined && previousSessionId !== sessionId;
		const serverChanged =
			previousFailure !== undefined &&
			(previousFailure !== normalizedFailure || previousFoldedAt !== normalizedFoldedAt);
		previousSessionId = sessionId;
		previousFailure = normalizedFailure;
		previousFoldedAt = normalizedFoldedAt;
		if (sessionChanged) submission += 1;
		if (sessionChanged || busy || complete || serverChanged) refusal = null;
	});

	async function start() {
		if (requesting) return;
		const current = ++submission;
		requesting = true;
		refusal = null;
		let nextRefusal: string | null = null;
		try {
			await extractCoverage(sessionId);
		} catch (cause) {
			nextRefusal =
				cause instanceof ApiError ? (cause.reason ?? cause.message) : 'Extraction could not start.';
		} finally {
			try {
				await onstarted?.();
			} finally {
				if (current === submission && nextRefusal !== null) refusal = nextRefusal;
				requesting = false;
			}
		}
	}
</script>

<button
	type="button"
	data-testid={testid}
	disabled={busy || requesting || complete}
	class={cn(
		'flex items-center justify-center rounded-lg border px-2 py-1 text-xs text-muted-foreground transition-colors hover:bg-accent hover:text-foreground disabled:opacity-40 disabled:hover:bg-transparent',
		className
	)}
	onclick={() => void start()}
>
	{busy || requesting ? 'Running' : problem ? 'Try again' : 'Extract now'}
</button>
{#if message}<p role="alert" class="mt-1 text-xs text-destructive" data-testid={`${testid}-error`}>
		{message}
	</p>{/if}
