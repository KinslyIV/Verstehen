<script lang="ts">
	import { onMount } from 'svelte';
	import SettingsSwitch from './settings-switch.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import {
		cancelQuit,
		getBackground,
		quitBackground,
		setKeepRunning,
		type BackgroundStatus,
		type QuitMode
	} from '#lib/api/client.js';

	let status = $state<BackgroundStatus>();
	let saving = $state(false);
	/** The learner asked to quit while work was unfinished, so the two ways to do it show. */
	let asked = $state(false);
	let error = $state<string | null>(null);
	const work = $derived(status?.unfinished?.join(', ') ?? '');

	async function apply(request: Promise<BackgroundStatus>) {
		error = null;
		try {
			status = await request;
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause);
		}
	}
	async function toggle(on: boolean) {
		saving = true;
		asked = false;
		await apply(setKeepRunning(on));
		saving = false;
	}
	async function quit(mode: QuitMode) {
		await apply(quitBackground(mode));
		asked = mode === 'if-finished' && work !== '';
	}
	async function stay() {
		asked = false;
		await apply(cancelQuit());
	}

	onMount(() => {
		const refresh = () => void apply(getBackground());
		refresh();
		window.addEventListener('verstehen:background-changed', refresh);
		window.addEventListener('focus', refresh);
		return () => {
			window.removeEventListener('verstehen:background-changed', refresh);
			window.removeEventListener('focus', refresh);
		};
	});
</script>

{#if status?.available}
	<div class="mt-8 max-w-md" data-testid="keep-running">
		<div class="flex items-center justify-between gap-4">
			<div>
				<h3 id="keep-running" class="text-sm font-medium">Keep running in the background</h3>
				<p class="text-sm text-muted-foreground">
					Verstehen stays in the system tray after you close its windows, until you quit it.
				</p>
			</div>
			<SettingsSwitch
				aria-labelledby="keep-running"
				checked={status.keep_running ?? false}
				disabled={saving}
				onCheckedChange={(on) => void toggle(on)}
				class="shrink-0"
			/>
		</div>
		{#if status.quit_pending}
			<p class="mt-3 text-sm" role="status">Quitting when finished: {work}</p>
			<div class="mt-2 flex flex-wrap gap-2">
				<Button variant="outline" size="sm" onclick={() => void quit('now')}>Quit now</Button>
				<Button variant="ghost" size="sm" onclick={() => void stay()}>Don't quit</Button>
			</div>
		{:else if status.tray === 'missing'}
			<p class="mt-3 text-sm" role="status">No tray was found on this desktop.</p>
			{#if asked && work}
				<p class="mt-1 text-sm text-muted-foreground">Still working: {work}</p>
				<div class="mt-2 flex flex-wrap gap-2">
					<Button variant="outline" size="sm" onclick={() => void quit('when-finished')}>
						Quit when finished
					</Button>
					<Button variant="outline" size="sm" onclick={() => void quit('now')}>Quit now</Button>
				</div>
			{:else}
				<Button variant="outline" size="sm" class="mt-2" onclick={() => void quit('if-finished')}>
					Quit Verstehen completely
				</Button>
			{/if}
		{/if}
	</div>
{/if}
{#if error}<p class="mt-4 text-sm text-destructive" role="alert">{error}</p>{/if}
