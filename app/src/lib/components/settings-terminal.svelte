<script lang="ts">
	import { onMount } from 'svelte';
	import SettingsSwitch from './settings-switch.svelte';
	import {
		getSettings,
		listTerminalFonts,
		saveSettings,
		type Settings,
		type SettingsStatus
	} from '#lib/api/client.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import TerminalSwatches from '#lib/code/terminal-swatches.svelte';
	import { findTerminalScheme, TERMINAL_SCHEMES } from '#lib/code/terminal-schemes.js';
	import {
		MAX_FONT_SIZE,
		MAX_SCROLLBACK_LINES,
		MIN_FONT_SIZE,
		MIN_SCROLLBACK_LINES,
		type BoldWeight
	} from '#lib/code/terminal-settings.svelte.js';
	import { loadSettings } from './settings-reconnect.js';

	type Terminal = NonNullable<Settings['terminal']>;
	const defaults: Terminal = {
		font_family: null,
		font_size: 13,
		bold_weight: 700,
		bright_bold: true,
		ligatures: false,
		gpu_rendering: false,
		scrollback_lines: 10_000,
		screen_reader: false,
		colors: null
	};

	const APP_SCHEME = 'verstehen';
	const CUSTOM_SCHEME = 'custom';
	const BOLD_WEIGHTS: { value: BoldWeight; label: string }[] = [
		{ value: 500, label: 'Medium' },
		{ value: 600, label: 'SemiBold' },
		{ value: 700, label: 'Bold' }
	];

	let current = $state<SettingsStatus>();
	let families = $state<string[]>([]);
	let sizeText = $state<string>();
	let queuedSize = $state<number>();
	let linesText = $state<string>();
	let backgroundText = $state<string>();
	let customColors = $state.raw<Terminal['colors']>(null);
	let saving = $state(false);
	let error = $state<string | null>(null);
	const terminal = $derived({ ...defaults, ...current?.terminal });
	const fontOptions = $derived(
		terminal.font_family && !families.includes(terminal.font_family)
			? [terminal.font_family, ...families]
			: families
	);

	const schemeName = $derived(
		terminal.colors ? (findTerminalScheme(terminal.colors) ?? CUSTOM_SCHEME) : APP_SCHEME
	);

	/** Show these settings, and keep custom colors selectable while this page stays open. */
	function show(settings: SettingsStatus) {
		current = settings;
		const colors = settings.terminal?.colors;
		if (colors && !findTerminalScheme(colors)) customColors = colors;
	}

	function schemeColors(name: string): Terminal['colors'] {
		if (name === CUSTOM_SCHEME) return customColors;
		return TERMINAL_SCHEMES.find((scheme) => scheme.name === name)?.colors ?? null;
	}

	onMount(() => {
		void listTerminalFonts()
			.then((list) => (families = list))
			.catch(() => {});
		return loadSettings(
			(settings) => {
				show(settings);
				error = null;
			},
			(message) => (error = message)
		);
	});

	let queue: Promise<unknown> = Promise.resolve();
	let pendingSaves = 0;

	/** Saves run one after another and send only the terminal group, so other settings are never overwritten. */
	function save(patch: Partial<Terminal>): Promise<boolean> {
		pendingSaves++;
		saving = true;
		error = null;
		const result = queue.then(async () => {
			try {
				const settings = await getSettings();
				show(
					await saveSettings({
						terminal: { ...defaults, ...settings.terminal, ...patch }
					})
				);
				return true;
			} catch (cause) {
				error = (cause as Error).message;
				return false;
			} finally {
				pendingSaves--;
				saving = pendingSaves > 0;
				if (!saving) queuedSize = undefined;
			}
		});
		queue = result;
		return result;
	}

	/** Save a picked option; the select shows the saved one again when that fails. */
	async function pick(select: HTMLSelectElement, patch: Partial<Terminal>, saved: () => string) {
		if (!(await save(patch))) select.value = saved();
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

	async function commitLines() {
		const text = linesText;
		linesText = undefined;
		const lines = Number(text);
		if (!text || !Number.isInteger(lines)) return;
		const clamped = Math.min(MAX_SCROLLBACK_LINES, Math.max(MIN_SCROLLBACK_LINES, lines));
		if (clamped !== terminal.scrollback_lines) await save({ scrollback_lines: clamped });
	}

	async function commitBackground() {
		const text = backgroundText?.trim().toLowerCase();
		backgroundText = undefined;
		const colors = terminal.colors;
		if (!text || !colors || text === colors.background) return;
		if (!/^#[0-9a-f]{6}$/.test(text)) {
			error = 'The background must be a color like #222222.';
			return;
		}
		await save({ colors: { ...colors, background: text } });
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
			onchange={({ currentTarget: select }) =>
				void pick(select, { font_family: select.value || null }, () => terminal.font_family ?? '')}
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
		data-testid="terminal-row-bold-weight"
		class="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-4"
	>
		<div>
			<h3 id="terminal-bold-weight" class="text-sm font-medium">Bold weight</h3>
			<p id="terminal-bold-weight-hint" class="text-sm text-muted-foreground">
				How heavy bold text is, in fonts that have the weight
			</p>
		</div>
		<select
			class="h-9 w-32 rounded-md border bg-background px-2 text-sm disabled:opacity-50"
			aria-labelledby="terminal-bold-weight"
			aria-describedby="terminal-bold-weight-hint"
			data-testid="terminal-bold-weight-select"
			disabled={!current || saving}
			value={String(terminal.bold_weight)}
			onchange={({ currentTarget: select }) =>
				void pick(select, { bold_weight: Number(select.value) as BoldWeight }, () =>
					String(terminal.bold_weight)
				)}
		>
			{#each BOLD_WEIGHTS as weight (weight.value)}
				<option value={String(weight.value)}>{weight.label}</option>
			{/each}
		</select>
	</div>
	<div
		data-testid="terminal-row-bright-bold"
		class="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-4"
	>
		<div>
			<h3 class="text-sm font-medium">Bright colors for bold text</h3>
			<p class="text-sm text-muted-foreground">
				Draw bold red, green and so on in their bright versions; kitty does not
			</p>
		</div>
		<SettingsSwitch
			aria-label="Bright colors for bold text"
			checked={terminal.bright_bold}
			disabled={!current || saving}
			onCheckedChange={(on) => void save({ bright_bold: on })}
			class="shrink-0 disabled:opacity-50"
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
		<SettingsSwitch
			aria-label="Ligatures"
			checked={terminal.ligatures}
			disabled={!current || saving}
			onCheckedChange={(on) => void save({ ligatures: on })}
			class="shrink-0 disabled:opacity-50"
		/>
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
		<SettingsSwitch
			aria-label="GPU rendering"
			checked={terminal.gpu_rendering}
			disabled={!current || saving}
			onCheckedChange={(on) => void save({ gpu_rendering: on })}
			class="shrink-0 disabled:opacity-50"
		/>
	</div>
	<div
		data-testid="terminal-row-scrollback"
		class="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-4"
	>
		<div>
			<h3 id="terminal-scrollback" class="text-sm font-medium">Stored lines</h3>
			<p id="terminal-scrollback-hint" class="text-sm text-muted-foreground">
				How far back you can scroll, 1,000 to 50,000; more lines use more memory
			</p>
		</div>
		<Input
			type="number"
			class="w-32"
			min={MIN_SCROLLBACK_LINES}
			max={MAX_SCROLLBACK_LINES}
			aria-labelledby="terminal-scrollback"
			aria-describedby="terminal-scrollback-hint"
			data-testid="terminal-scrollback-input"
			disabled={!current || saving}
			value={linesText ?? String(terminal.scrollback_lines)}
			oninput={(event) => (linesText = event.currentTarget.value)}
			onblur={() => void commitLines()}
			onkeydown={(event) => {
				if (event.key === 'Enter') event.currentTarget.blur();
			}}
		/>
	</div>
	<div class="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-4">
		<div>
			<h3 class="text-sm font-medium">Screen reader support</h3>
			<p class="text-sm text-muted-foreground">Make terminal output accessible to screen readers</p>
		</div>
		<SettingsSwitch
			aria-label="Screen reader support"
			checked={terminal.screen_reader}
			disabled={!current || saving}
			onCheckedChange={(on) => void save({ screen_reader: on })}
			class="shrink-0 disabled:opacity-50"
		/>
	</div>
	<div
		data-testid="terminal-row-colors"
		class="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-4"
	>
		<div>
			<h3 id="terminal-colors" class="text-sm font-medium">Colors</h3>
			<p id="terminal-colors-hint" class="text-sm text-muted-foreground">
				Pick a scheme, or ask Chat to port the one your own terminal uses
			</p>
		</div>
		<div class="flex flex-wrap items-center gap-3">
			{#if terminal.colors}
				<TerminalSwatches colors={terminal.colors} />
			{/if}
			<select
				class="h-9 w-56 rounded-md border bg-background px-2 text-sm disabled:opacity-50"
				aria-labelledby="terminal-colors"
				aria-describedby="terminal-colors-hint"
				data-testid="terminal-colors-select"
				disabled={!current || saving}
				value={schemeName}
				onchange={({ currentTarget: select }) =>
					void pick(select, { colors: schemeColors(select.value) }, () => schemeName)}
			>
				<option value={APP_SCHEME}>Verstehen theme</option>
				{#each TERMINAL_SCHEMES as scheme (scheme.name)}
					<option value={scheme.name}>{scheme.name}</option>
				{/each}
				{#if customColors}
					<option value={CUSTOM_SCHEME}>Custom</option>
				{/if}
			</select>
		</div>
	</div>
	{#if terminal.colors}
		<div
			data-testid="terminal-row-background"
			class="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-4"
		>
			<div>
				<h3 id="terminal-background" class="text-sm font-medium">Background</h3>
				<p id="terminal-background-hint" class="text-sm text-muted-foreground">
					Replaces the scheme's own background, as #rrggbb
				</p>
			</div>
			<Input
				class="w-32 font-mono"
				maxlength={7}
				spellcheck={false}
				aria-labelledby="terminal-background"
				aria-describedby="terminal-background-hint"
				data-testid="terminal-background-input"
				disabled={!current || saving}
				value={backgroundText ?? terminal.colors.background}
				oninput={(event) => (backgroundText = event.currentTarget.value)}
				onblur={() => void commitBackground()}
				onkeydown={(event) => {
					if (event.key === 'Enter') event.currentTarget.blur();
				}}
			/>
		</div>
	{/if}
</div>
{#if error}<p role="alert" class="mt-2 text-sm text-destructive">{error}</p>{/if}
