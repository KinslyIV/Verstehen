<script lang="ts">
	import { onMount } from 'svelte';
	import { Switch } from 'bits-ui';
	import {
		getSettings,
		listTerminalFonts,
		saveSettings,
		type Settings,
		type SettingsStatus
	} from '#lib/api/client.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import TerminalSwatches from '#lib/code/terminal-swatches.svelte';
	import { MAX_FONT_SIZE, MIN_FONT_SIZE } from '#lib/code/terminal-settings.svelte.js';
	import { onReconnect } from './settings-reconnect.js';

	type Terminal = NonNullable<Settings['terminal']>;
	const defaults: Terminal = {
		font_family: null,
		font_size: 13,
		ligatures: false,
		gpu_rendering: false,
		screen_reader: false,
		colors: null
	};

	let current = $state<SettingsStatus>();
	let families = $state<string[]>([]);
	let sizeText = $state<string>();
	let queuedSize = $state<number>();
	let saving = $state(false);
	let error = $state<string | null>(null);
	const terminal = $derived({ ...defaults, ...current?.terminal });
	const fontOptions = $derived(
		terminal.font_family && !families.includes(terminal.font_family)
			? [terminal.font_family, ...families]
			: families
	);

	function load() {
		void getSettings()
			.then((settings) => {
				current = settings;
				error = null;
			})
			.catch((cause: Error) => (error = cause.message));
	}
	onMount(() => {
		load();
		void listTerminalFonts()
			.then((list) => (families = list))
			.catch(() => {});
		return onReconnect(() => {
			if (!current) load();
		});
	});

	let queue: Promise<void> = Promise.resolve();
	let pendingSaves = 0;

	/** Saves run one after another and send only the terminal group, so other settings are never overwritten. */
	function save(patch: Partial<Terminal>): Promise<void> {
		pendingSaves++;
		saving = true;
		error = null;
		queue = queue.then(async () => {
			try {
				const settings = await getSettings();
				current = await saveSettings({
					terminal: { ...defaults, ...settings.terminal, ...patch }
				});
			} catch (cause) {
				error = (cause as Error).message;
			} finally {
				pendingSaves--;
				saving = pendingSaves > 0;
				if (!saving) queuedSize = undefined;
			}
		});
		return queue;
	}

	async function commitSize() {
		const text = sizeText;
		sizeText = undefined;
		const size = Number(text);
		if (text === undefined || !Number.isInteger(size)) return;
		const clamped = Math.min(MAX_FONT_SIZE, Math.max(MIN_FONT_SIZE, size));
		if (clamped === (queuedSize ?? terminal.font_size)) return;
		queuedSize = clamped;
		await save({ font_size: clamped });
	}
</script>

<div class="mt-6 space-y-4">
	<div
		data-testid="terminal-row-font"
		class="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-4"
	>
		<div>
			<h3 id="terminal-font" class="text-sm font-medium">Font</h3>
			<p id="terminal-font-hint" class="text-sm text-muted-foreground">
				Installed monospace fonts; applies to open terminals at once
			</p>
		</div>
		<select
			class="h-9 w-56 rounded-md border bg-background px-2 text-sm disabled:opacity-50"
			aria-labelledby="terminal-font"
			aria-describedby="terminal-font-hint"
			data-testid="terminal-font-select"
			disabled={!current || saving}
			value={terminal.font_family ?? ''}
			onchange={(event) => void save({ font_family: event.currentTarget.value || null })}
		>
			<option value="">System default</option>
			{#each fontOptions as family (family)}
				<option value={family}>{family}</option>
			{/each}
		</select>
	</div>
	<div
		data-testid="terminal-row-size"
		class="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-4"
	>
		<div>
			<h3 id="terminal-size" class="text-sm font-medium">Font size</h3>
			<p id="terminal-size-hint" class="text-sm text-muted-foreground">
				{MIN_FONT_SIZE} to {MAX_FONT_SIZE} px
			</p>
		</div>
		<Input
			type="number"
			class="w-32"
			min={MIN_FONT_SIZE}
			max={MAX_FONT_SIZE}
			aria-labelledby="terminal-size"
			aria-describedby="terminal-size-hint"
			data-testid="terminal-size-input"
			disabled={!current}
			value={sizeText ?? String(queuedSize ?? terminal.font_size)}
			oninput={(event) => (sizeText = event.currentTarget.value)}
			onblur={() => void commitSize()}
			onkeydown={(event) => {
				if (event.key === 'Enter') event.currentTarget.blur();
			}}
		/>
	</div>
	<div
		data-testid="terminal-row-ligatures"
		class="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-4"
	>
		<div>
			<h3 class="text-sm font-medium">Ligatures</h3>
			<p class="text-sm text-muted-foreground">
				Join character pairs like -> and != in a chosen font that has them
			</p>
		</div>
		<Switch.Root
			aria-label="Ligatures"
			checked={terminal.ligatures}
			disabled={!current || saving}
			onCheckedChange={(on) => void save({ ligatures: on })}
			class="h-5 w-9 shrink-0 rounded-full bg-muted p-0.5 disabled:opacity-50 data-[state=checked]:bg-primary"
		>
			<Switch.Thumb
				class="block size-4 rounded-full bg-background transition-transform data-[state=checked]:translate-x-4"
			/>
		</Switch.Root>
	</div>
	<div
		data-testid="terminal-row-gpu"
		class="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-4"
	>
		<div>
			<h3 class="text-sm font-medium">GPU rendering</h3>
			<p class="text-sm text-muted-foreground">
				Faster for heavy output; turn off if characters show as black boxes
			</p>
		</div>
		<Switch.Root
			aria-label="GPU rendering"
			checked={terminal.gpu_rendering}
			disabled={!current || saving}
			onCheckedChange={(on) => void save({ gpu_rendering: on })}
			class="h-5 w-9 shrink-0 rounded-full bg-muted p-0.5 disabled:opacity-50 data-[state=checked]:bg-primary"
		>
			<Switch.Thumb
				class="block size-4 rounded-full bg-background transition-transform data-[state=checked]:translate-x-4"
			/>
		</Switch.Root>
	</div>
	<div class="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-4">
		<div>
			<h3 class="text-sm font-medium">Screen reader support</h3>
			<p class="text-sm text-muted-foreground">Make terminal output accessible to screen readers</p>
		</div>
		<Switch.Root
			aria-label="Screen reader support"
			checked={terminal.screen_reader}
			disabled={!current || saving}
			onCheckedChange={(on) => void save({ screen_reader: on })}
			class="h-5 w-9 shrink-0 rounded-full bg-muted p-0.5 disabled:opacity-50 data-[state=checked]:bg-primary"
		>
			<Switch.Thumb
				class="block size-4 rounded-full bg-background transition-transform data-[state=checked]:translate-x-4"
			/>
		</Switch.Root>
	</div>
	<div
		data-testid="terminal-row-colors"
		class="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-4"
	>
		<div>
			<h3 class="text-sm font-medium">Colors</h3>
			<p class="text-sm text-muted-foreground">
				Ask Chat to port your kitty theme, or any other terminal's
			</p>
		</div>
		<div class="flex items-center gap-3">
			{#if terminal.colors}
				<TerminalSwatches colors={terminal.colors} />
			{:else}
				<span class="text-sm text-muted-foreground">Verstehen theme</span>
			{/if}
			<Button
				variant="outline"
				size="sm"
				disabled={!current || saving || !terminal.colors}
				onclick={() => void save({ colors: null })}
			>
				Reset colors
			</Button>
		</div>
	</div>
</div>
{#if error}<p role="alert" class="mt-2 text-sm text-destructive">{error}</p>{/if}
