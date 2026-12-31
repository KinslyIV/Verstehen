<script lang="ts">
	import { onMount } from 'svelte';
	import CodexAccount, { type CodexAccountApi } from './codex-account.svelte';
	import CustomEndpoints from './custom-endpoints.svelte';
	import SettingsSwitch from './settings-switch.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { models } from '#lib/models/catalog.svelte.js';
	import { clientMode } from '#lib/api/connection.js';
	import {
		getSettings,
		updateSettings,
		listChatGPTAccounts,
		startChatGPTSignIn,
		getSignIn,
		removeChatGPTAccount,
		getClaudeCode,
		getCodexStatus,
		startCodexSignIn,
		getCodexSignInStatus,
		cancelCodexSignIn,
		signOutCodex,
		openExternal,
		CLAUDE_CODE_INSTALL_URL,
		type Account,
		type BinaryStatus,
		type Settings
	} from '#lib/api/client.js';
	import { onReconnect } from './settings-reconnect.js';
	const readOnly = clientMode() === 'remote';
	const codexApi: CodexAccountApi = {
		status: getCodexStatus,
		startSignIn: startCodexSignIn,
		signInStatus: getCodexSignInStatus,
		cancelSignIn: cancelCodexSignIn,
		signOut: signOutCodex
	};
	let accounts = $state<Account[]>([]);
	let claude = $state<BinaryStatus>();
	let antigravity = $derived(
		models.catalog?.accounts.find((item) => item.account.kind === 'antigravity')?.account
	);
	let codex = $state<ReturnType<typeof CodexAccount>>();
	let codexUnavailable = $derived(
		models.catalog?.accounts.find((item) => item.account.kind === 'codex')?.refresh_error
	);
	let settings = $state<Settings>();
	let error = $state<string | null>(null);
	let pending = $state<string | null>(null);
	let signInUrl = $state<string | null>(null);
	let busy = $state(false);
	let disposed = false;
	let polling = false;
	const stateLabels: Record<string, string> = {
		ready: 'Connected',
		needs_sign_in: 'Needs sign-in',
		unavailable: 'Unavailable',
		not_installed: 'Not installed',
		too_old: 'Too old',
		untested: 'Untested',
		tested: 'Tested'
	};
	async function refresh() {
		try {
			const values = await Promise.all([listChatGPTAccounts(), getClaudeCode(), getSettings()]);
			if (disposed) return;
			[accounts, claude, settings] = values;
		} catch (cause) {
			if (!disposed) error = cause instanceof Error ? cause.message : String(cause);
		}
	}
	async function poll() {
		if (polling || disposed) return;
		polling = true;
		try {
			if (pending) {
				const result = await getSignIn(pending);
				if (result.state !== 'pending') {
					pending = null;
					signInUrl = null;
					if (result.state === 'failed') error = result.reason ?? 'Sign-in failed.';
					await refresh();
					await models.load();
					if (result.state === 'connected') void models.refresh(true);
				}
			}
		} catch (cause) {
			if (!disposed) error = cause instanceof Error ? cause.message : String(cause);
		} finally {
			polling = false;
		}
	}
	onMount(() => {
		void refresh();
		void models.load();
		const timer = setInterval(() => void poll(), 1000);
		const stopReconnect = onReconnect(() => {
			void codex?.load();
			if (settings) return;
			error = null;
			void refresh();
		});
		return () => {
			disposed = true;
			clearInterval(timer);
			stopReconnect();
		};
	});
	async function signIn(account?: string) {
		busy = true;
		error = null;
		try {
			const started = await startChatGPTSignIn(account);
			pending = started.id;
			signInUrl = started.url;
			openExternal(started.url);
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause);
		} finally {
			busy = false;
		}
	}
	async function remove(account: string) {
		busy = true;
		error = null;
		try {
			await removeChatGPTAccount(account);
			pending = null;
			signInUrl = null;
			await refresh();
			await models.load();
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause);
		} finally {
			busy = false;
		}
	}
	async function codexChanged(signedIn: boolean) {
		await models.load();
		if (signedIn) void models.refresh(true);
	}
	async function background(provider: keyof NonNullable<Settings['background']>, checked: boolean) {
		if (busy || !settings) return;
		const previous = settings;
		const withChoice = (current: Settings): Settings => ({
			...current,
			background: { ...current.background!, [provider]: checked }
		});
		settings = withChoice(settings);
		busy = true;
		try {
			settings = await updateSettings(withChoice);
			error = null;
		} catch (cause) {
			settings = previous;
			error = cause instanceof Error ? cause.message : String(cause);
		} finally {
			busy = false;
		}
	}
</script>

<div class="mt-6 space-y-8">
	{#if readOnly}<p class="text-sm text-muted-foreground">
			Sign in from the laptop: Settings → Sync.
		</p>{/if}
	<section class="space-y-4" aria-label="ChatGPT accounts">
		<div class="flex items-center justify-between">
			<h3 class="font-medium">ChatGPT</h3>
			{#if !readOnly}<Button
					variant="outline"
					size="sm"
					disabled={busy || !!pending}
					onclick={() => void signIn()}
				>
					Add account
				</Button>{/if}
		</div>
		{#each accounts as account (account.id)}
			<div class="rounded-lg border p-4">
				<div class="flex items-start justify-between gap-4">
					<div>
						<p class="text-sm font-medium">{account.label}</p>
						<p class="mt-1 text-xs text-muted-foreground">
							{stateLabels[account.state ?? 'ready'] ?? account.state}
						</p>
					</div>
					{#if !readOnly}<div class="flex gap-2">
							<Button
								variant="ghost"
								size="sm"
								disabled={busy || !!pending}
								onclick={() => void signIn(account.id)}
							>
								Sign in again
							</Button><Button
								variant="ghost"
								size="sm"
								disabled={busy}
								onclick={() => void remove(account.id)}
							>
								Remove
							</Button>
						</div>{/if}
				</div>
				{#if account.reason}<p class="mt-2 text-xs text-muted-foreground">{account.reason}</p>{/if}
			</div>
		{/each}
		{#if !accounts.length}<p class="text-sm text-muted-foreground">
				No ChatGPT accounts connected.
			</p>{/if}
		{#if pending}<div role="status" class="text-sm text-muted-foreground">
				Waiting for browser sign-in… <Button
					variant="link"
					size="sm"
					onclick={() => signInUrl && openExternal(signInUrl)}
				>
					Open sign-in page
				</Button>
			</div>{/if}
		{#if settings}<div class="flex items-center justify-between text-sm">
				<span id="chatgpt-background">Allow background use</span><SettingsSwitch
					aria-labelledby="chatgpt-background"
					checked={settings.background?.chatgpt ?? true}
					disabled={busy || readOnly}
					onCheckedChange={(value) => void background('chatgpt', value)}
				/>
			</div>{/if}
	</section>
	<section class="space-y-4 border-t pt-6" aria-label="Claude Code account">
		<h3 class="font-medium">Claude Code</h3>
		{#if claude}<div class="rounded-lg border p-4">
				<div class="flex justify-between text-sm">
					<span>{stateLabels[claude.state]}</span><span class="text-muted-foreground">
						{claude.version ? `Version ${claude.version}` : 'No version detected'}
					</span>
				</div>
				{#if claude.reason}<p class="mt-2 text-xs leading-5 text-muted-foreground">
						{claude.reason}
					</p>{/if}
				{#if claude.state === 'tested' || claude.state === 'untested'}<p
						class="mt-2 text-xs text-muted-foreground"
					>
						Uses your Claude Code login. Run claude to sign in.
					</p>{/if}
			</div>
			{#if !readOnly && (claude.state === 'not_installed' || claude.state === 'too_old')}<Button
					variant="outline"
					size="sm"
					onclick={() => openExternal(CLAUDE_CODE_INSTALL_URL)}
				>
					Install Claude Code
				</Button>{/if}{/if}
		{#if settings}<div class="flex items-center justify-between text-sm">
				<span id="claude-background">Allow background use</span><SettingsSwitch
					aria-labelledby="claude-background"
					checked={settings.background?.claude_code ?? true}
					disabled={busy || readOnly}
					onCheckedChange={(value) => void background('claude_code', value)}
				/>
			</div>{/if}
	</section>
	<section class="space-y-4 border-t pt-6" aria-label="Codex account">
		<h3 class="font-medium">Codex</h3>
		<CodexAccount
			bind:this={codex}
			account={codexApi}
			unavailable={codexUnavailable}
			{readOnly}
			onchange={codexChanged}
		/>
		{#if settings}<div class="flex items-center justify-between text-sm">
				<span id="codex-background">Allow background use</span><SettingsSwitch
					aria-labelledby="codex-background"
					checked={settings.background?.codex ?? true}
					disabled={busy || readOnly}
					onCheckedChange={(value) => void background('codex', value)}
				/>
			</div>{/if}
	</section>
	{#if antigravity}<section class="space-y-4 border-t pt-6" aria-label="Antigravity account">
			<h3 class="font-medium">Google Antigravity</h3>
			<div class="rounded-lg border p-4">
				<div class="flex justify-between text-sm">
					<span>{stateLabels[antigravity.state] ?? antigravity.state}</span><span
						class="text-muted-foreground"
					>
						Main, Cheap, and Vision
					</span>
				</div>
				{#if antigravity.reason}<p class="mt-2 text-xs leading-5 text-muted-foreground">
						{antigravity.reason}
					</p>{/if}
				{#if antigravity.state === 'ready' || antigravity.state === 'untested'}<p
						class="mt-2 text-xs text-muted-foreground"
					>
						Uses your Antigravity login. Run agy to sign in.
					</p>{/if}
			</div>
			{#if settings}<div class="flex items-center justify-between text-sm">
					<span id="antigravity-background">Allow background use</span><SettingsSwitch
						aria-labelledby="antigravity-background"
						checked={settings.background?.antigravity ?? true}
						disabled={busy || readOnly}
						onCheckedChange={(value) => void background('antigravity', value)}
					/>
				</div>{/if}
		</section>{/if}
	{#if !readOnly}
		<CustomEndpoints>
			{#if settings}
				<div class="flex items-center justify-between text-sm">
					<span id="custom-background">Allow background use</span>
					<SettingsSwitch
						aria-labelledby="custom-background"
						checked={settings.background?.custom ?? true}
						disabled={busy}
						onCheckedChange={(value) => void background('custom', value)}
					/>
				</div>
			{/if}
		</CustomEndpoints>
	{/if}
	{#if error}<p role="alert" class="text-sm text-destructive">{error}</p>{/if}
</div>
