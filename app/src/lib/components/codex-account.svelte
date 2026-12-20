<script lang="ts" module>
	import type { CodexSignIn, CodexStatus } from '#lib/api/client.js';

	/** The Codex account of this app or of the paired server. */
	export interface CodexAccountApi {
		status: () => Promise<CodexStatus>;
		startSignIn: () => Promise<CodexSignIn>;
		signInStatus: (id: string) => Promise<CodexSignIn>;
		cancelSignIn: (id: string) => Promise<CodexSignIn>;
		signOut: () => Promise<void>;
	}
</script>

<script lang="ts">
	import { onMount } from 'svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { cn } from '#lib/utils.js';
	import { ApiError, CODEX_INSTALL_URL, openExternal } from '#lib/api/client.js';

	let {
		account,
		unavailable = null,
		readOnly = false,
		class: className,
		onchange
	}: {
		account: CodexAccountApi;
		/** Why the signed-in account's models could not be read. */
		unavailable?: string | null;
		readOnly?: boolean;
		class?: string;
		onchange?: (signedIn: boolean) => Promise<void>;
	} = $props();

	let status = $state<CodexStatus>();
	let signIn = $state<CodexSignIn | null>(null);
	let error = $state<string | null>(null);
	let pollError = $state<string | null>(null);
	let busy = $state(false);
	let copied = $state(false);
	let polling = false;

	const usable = $derived(status?.state === 'tested' || status?.state === 'untested');
	const signInId = $derived(signIn?.sign_in_id);
	const label = $derived.by(() => {
		if (status?.state === 'not_installed') return 'Not installed';
		if (status?.state === 'too_old') return 'Too old';
		if (!status?.signed_in) return 'Needs sign-in';
		return unavailable ? 'Unavailable' : 'Connected';
	});

	const messageOf = (cause: unknown) => (cause instanceof Error ? cause.message : String(cause));

	/** Reads the account and resumes a sign-in that is still pending. */
	export async function load() {
		try {
			status = await account.status();
			signIn ??= status.sign_in ?? null;
			error = null;
		} catch (cause) {
			error = messageOf(cause);
		}
	}

	async function settle(result: CodexSignIn) {
		if (result.status === 'pending') return;
		signIn = null;
		pollError = null;
		await load();
		if (result.status === 'failed') error = result.error ?? 'Codex sign-in failed. Start again.';
		if (result.status === 'completed') await onchange?.(true);
	}

	async function poll() {
		const id = signInId;
		if (polling || !id) return;
		polling = true;
		try {
			const result = await account.signInStatus(id);
			if (signInId !== id) return;
			pollError = null;
			await settle(result);
		} catch (cause) {
			if (signInId !== id) return;
			if (cause instanceof ApiError && cause.status === 404) {
				signIn = null;
				pollError = null;
				await load();
				error = 'The Codex sign-in was lost. Start again.';
			} else {
				pollError = messageOf(cause);
			}
		} finally {
			polling = false;
		}
	}

	onMount(() => void load());

	$effect(() => {
		if (!signInId) return;
		const timer = setInterval(() => void poll(), 1000);
		return () => clearInterval(timer);
	});

	async function act(request: () => Promise<void>) {
		busy = true;
		error = null;
		try {
			await request();
		} catch (cause) {
			error = messageOf(cause);
		} finally {
			busy = false;
		}
	}

	/** A sign-in already pending from another window is resumed instead of reported as an error. */
	async function start() {
		try {
			signIn = await account.startSignIn();
		} catch (cause) {
			await load();
			if (!signIn) throw cause;
		}
	}

	async function cancel(id: string) {
		await settle(await account.cancelSignIn(id));
	}

	async function signOut() {
		await account.signOut();
		await load();
		await onchange?.(false);
	}

	async function copyCode(code: string) {
		try {
			await navigator.clipboard.writeText(code);
			copied = true;
			setTimeout(() => (copied = false), 1500);
		} catch {
			// The code stays selectable where the clipboard is unavailable.
		}
	}
</script>

{#if status}
	<div class={cn('rounded-lg border p-4', className)}>
		<div class="flex items-start justify-between gap-4">
			<div class="min-w-0 text-sm">
				<p class="font-medium">{label}</p>
				<p class="mt-1 text-xs text-muted-foreground">
					{status.version ? `Version ${status.version}` : 'No version detected'}
				</p>
			</div>
			{#if !readOnly && status.signed_in}
				<Button variant="ghost" size="sm" disabled={busy} onclick={() => void act(signOut)}>
					Sign out
				</Button>
			{:else if !readOnly && usable && !signIn}
				<Button variant="outline" size="sm" disabled={busy} onclick={() => void act(start)}>
					{busy ? 'Starting…' : 'Sign in'}
				</Button>
			{:else if !readOnly && !usable}
				<Button variant="outline" size="sm" onclick={() => openExternal(CODEX_INSTALL_URL)}>
					Codex install guide
				</Button>
			{/if}
		</div>
		{#if status.reason}
			<p class="mt-2 text-xs leading-5 text-muted-foreground">{status.reason}</p>
		{/if}
		{#if status.signed_in && unavailable}
			<p class="mt-2 text-xs leading-5 text-muted-foreground">{unavailable}</p>
		{/if}
		{#if usable}
			<p class="mt-2 text-xs leading-5 text-muted-foreground">
				{status.signed_in
					? 'Uses your ChatGPT plan. This login is separate from your own Codex login.'
					: 'Sign in with your ChatGPT account. This login stays separate from your own Codex login.'}
			</p>
		{/if}
		{#if signIn && !readOnly}
			{@const pending = signIn}
			<div role="group" aria-label="Codex sign-in" class="mt-4 space-y-3 border-t pt-4 text-sm">
				<p class="text-muted-foreground">
					Open
					<a
						href={pending.verification_url}
						target="_blank"
						rel="external noreferrer noopener"
						class="wrap-anywhere text-foreground underline underline-offset-4"
					>
						{pending.verification_url}
					</a>
					and enter this code:
				</p>
				<div class="flex flex-wrap items-center gap-3">
					<code
						class="rounded-md border bg-muted/40 px-3 py-1.5 font-mono text-lg font-semibold tracking-widest select-all"
						data-testid="codex-user-code"
					>
						{pending.user_code}
					</code>
					<Button variant="outline" size="sm" onclick={() => void copyCode(pending.user_code)}>
						{copied ? 'Copied' : 'Copy code'}
					</Button>
				</div>
				<div class="flex items-center justify-between gap-3">
					<p role="status" class="text-xs text-muted-foreground">Waiting for you to sign in…</p>
					<Button
						variant="ghost"
						size="sm"
						disabled={busy}
						onclick={() => void act(() => cancel(pending.sign_in_id))}
					>
						Cancel
					</Button>
				</div>
			</div>
		{/if}
	</div>
{/if}
{#if error ?? pollError}
	<p role="alert" class="text-sm text-destructive">{error ?? pollError}</p>
{/if}
