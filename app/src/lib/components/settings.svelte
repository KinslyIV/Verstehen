<script lang="ts">
	import { untrack } from 'svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { ArrowLeft, Check, ChevronRight, Monitor, Moon, Sun } from '@lucide/svelte';
	import { setMode, userPrefersMode } from 'mode-watcher';
	import SettingsSwitch from './settings-switch.svelte';
	import SettingsBackground from './settings-background.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { clientMode } from '#lib/api/connection.js';
	import { Slider } from '#lib/components/ui/slider/index.js';
	import { adaptiveQuestionLayout } from '#lib/layout/adaptive-question-layout.svelte.js';
	import { returnPath } from '#lib/layout/return-path.svelte.js';
	import { layout } from '#lib/layout/tiers.svelte.js';
	import { compactMode } from '#lib/layout/compact-mode.svelte.js';
	import { lessonDemoPlacement } from '#lib/layout/lesson-demo-placement.svelte.js';
	import {
		MAX_REM,
		MIN_REM,
		STEP_REM,
		transcriptWidth
	} from '#lib/layout/transcript-width.svelte.js';
	import ReconnectingLine from './reconnecting-line.svelte';

	import SettingsTools from './settings-tools.svelte';
	import SettingsModels from './settings-models.svelte';
	import SettingsGraph from './settings-graph.svelte';
	import SettingsLesson from './settings-lesson.svelte';
	import SettingsPrompts from './settings-prompts.svelte';
	import SettingsAccounts from './settings-accounts.svelte';
	import SettingsSync from './settings-sync.svelte';
	import SettingsFileMappings from './settings-file-mappings.svelte';
	import SettingsConnection from './settings-connection.svelte';
	import SettingsNotes from './settings-notes.svelte';
	import SettingsLearnHarness from './settings-learnharness.svelte';
	import SettingsTerminal from './settings-terminal.svelte';
	import SettingsExternalAgents from './settings-external-agents.svelte';
	import SettingsPlugins from './settings-plugins.svelte';

	let {
		mode = 'page',
		initialSection,
		initialPlugin = null
	}: {
		mode?: 'page' | 'dialog';
		initialSection?: string;
		initialPlugin?: string | null;
	} = $props();

	const remote = clientMode() === 'remote';
	const groups = [
		{
			label: 'Workspace',
			items: [
				'Appearance',
				'Lesson',
				'Graph',
				...(remote ? [] : (['Notes', 'Terminal', 'External Agents'] as const))
			]
		},
		{ label: 'Tutor', items: ['Models', 'Accounts', 'Prompts', 'Tools'] },
		{ label: 'System', items: remote ? ['Connection'] : ['Plugins', 'Sync', 'LearnHarness'] }
	] as const;
	const sections = groups.flatMap((group) => [...group.items]);
	type Section = (typeof sections)[number];
	function sectionByName(name: string | null | undefined): Section | null {
		const query = name?.toLowerCase();
		return sections.find((item) => item.toLowerCase() === query) ?? null;
	}
	function sectionFor(url: { searchParams: { get(name: string): string | null } }): Section | null {
		return sectionByName(url.searchParams.get('section'));
	}
	const phone = $derived(layout.tier === 'phone');
	let dialogSection = $state<Section>(untrack(() => sectionByName(initialSection)) ?? 'Appearance');
	let dialogPlugin = $state<string | null>(untrack(() => initialPlugin ?? null));
	let pageSection = $derived(sectionFor(page.url) ?? (phone ? null : 'Appearance'));
	let section = $derived(mode === 'dialog' ? dialogSection : pageSection);

	$effect(() => {
		if (mode !== 'dialog') return;
		const next = sectionByName(initialSection);
		if (next) dialogSection = next;
		dialogPlugin = initialPlugin ?? null;
	});

	async function selectSection(item: Section) {
		if (mode === 'dialog') {
			dialogSection = item;
			dialogPlugin = null;
			return;
		}
		pageSection = item;
		const target = `${resolve('/settings')}?section=${encodeURIComponent(item.toLowerCase())}`;
		// eslint-disable-next-line svelte/no-navigation-without-resolve
		await goto(target, { replace: !phone, reset: false });
	}
	async function showSectionList() {
		pageSection = null;
		await goto(resolve('/settings'), { replaceState: true });
	}
	const placements = [
		{ value: 'conversation', label: 'Conversation' },
		{ value: 'panel', label: 'Side panel' }
	] as const;
	const themes = [
		{ value: 'dark', label: 'Dark', icon: Moon },
		{ value: 'light', label: 'Light', icon: Sun },
		{ value: 'system', label: 'System', icon: Monitor }
	] as const;
</script>

{#snippet sectionContent(active: Section | null)}
	{#if active === 'Appearance'}
		<div
			class="mt-6 flex w-fit flex-wrap gap-1 rounded-xl bg-muted p-1"
			role="group"
			aria-label="Theme"
		>
			{#each themes as theme (theme.value)}
				<Button
					variant="ghost"
					class="gap-2 text-muted-foreground aria-pressed:bg-background aria-pressed:text-foreground aria-pressed:shadow-sm"
					aria-pressed={userPrefersMode.current === theme.value}
					onclick={() => setMode(theme.value)}
				>
					<theme.icon class="size-4" />
					{theme.label}
					{#if userPrefersMode.current === theme.value}<Check
							class="size-3.5"
							aria-hidden="true"
						/>{/if}
				</Button>
			{/each}
		</div>
		{#if !phone}
			<div class="mt-8 max-w-md" role="group" aria-label="Transcript width">
				<div class="flex items-center justify-between gap-3">
					<h3 class="text-sm font-medium">Transcript width</h3>
					<span class="text-sm text-muted-foreground">
						{transcriptWidth.rem === null ? 'Full' : `${transcriptWidth.rem}rem`}
					</span>
				</div>
				<div class="mt-3 flex items-center gap-4">
					<Slider
						type="single"
						min={MIN_REM}
						max={MAX_REM}
						step={STEP_REM}
						value={transcriptWidth.rem ?? MAX_REM}
						onValueChange={(value) => transcriptWidth.set(value)}
						aria-label="Transcript width in rem"
					/>
					<Button
						variant={transcriptWidth.rem === null ? 'secondary' : 'outline'}
						size="sm"
						aria-pressed={transcriptWidth.rem === null}
						onclick={() => transcriptWidth.set(null)}
					>
						Full
					</Button>
				</div>
			</div>
			<div
				class="mt-8 flex max-w-md items-center justify-between gap-4"
				data-testid="adaptive-question-layout-row"
			>
				<div>
					<h3 id="adaptive-question-layout" class="text-sm font-medium">Adapt question layout</h3>
					<p class="text-sm text-muted-foreground">
						Long questions can sit beside their answers when there’s room.
					</p>
				</div>
				<SettingsSwitch
					aria-labelledby="adaptive-question-layout"
					checked={adaptiveQuestionLayout.enabled}
					onCheckedChange={(on) => adaptiveQuestionLayout.set(on)}
					class="shrink-0"
				/>
			</div>
			{#if compactMode.slim}
				<div
					class="mt-8 flex max-w-md items-center justify-between gap-4"
					data-testid="compact-mode-row"
				>
					<div>
						<h3 id="compact-mode" class="text-sm font-medium">Compact mode</h3>
						<p class="text-sm text-muted-foreground">
							The sidebar and the top bar hide, and slide over the page when your pointer reaches
							the left or top edge.
						</p>
					</div>
					<SettingsSwitch
						aria-labelledby="compact-mode"
						checked={compactMode.on}
						onCheckedChange={(on) => compactMode.set(on)}
						class="shrink-0"
					/>
				</div>
			{/if}
			<div class="mt-8 max-w-md" role="group" aria-labelledby="lesson-demos-in">
				<h3 id="lesson-demos-in" class="text-sm font-medium">Show lesson demos in</h3>
				<p class="text-sm text-muted-foreground">
					Where demos and notebooks of a lesson run: in the conversation, or beside it in the side
					panel.
				</p>
				<div class="mt-3 flex w-fit gap-1 rounded-xl bg-muted p-1" data-testid="lesson-demos-in">
					{#each placements as choice (choice.value)}
						<Button
							variant="ghost"
							class="text-muted-foreground aria-pressed:bg-background aria-pressed:text-foreground aria-pressed:shadow-sm"
							aria-pressed={lessonDemoPlacement.choice === choice.value}
							onclick={() => lessonDemoPlacement.set(choice.value)}
						>
							{choice.label}
						</Button>
					{/each}
				</div>
			</div>
		{/if}
		{#if !remote}
			<SettingsBackground />
		{/if}
	{:else if active === 'Models'}
		<SettingsModels />
	{:else if active === 'Accounts'}
		<SettingsAccounts />
	{:else if active === 'Prompts'}
		<SettingsPrompts />
	{:else if active === 'Graph'}
		<SettingsGraph />
	{:else if active === 'Tools'}
		<SettingsTools />
	{:else if active === 'Notes'}
		<SettingsNotes />
	{:else if active === 'Terminal'}
		<SettingsTerminal />
	{:else if active === 'External Agents'}
		<SettingsExternalAgents />
	{:else if active === 'Plugins'}
		{#if mode === 'dialog'}
			<SettingsPlugins
				selectedPlugin={dialogPlugin}
				onselect={(pluginId) => (dialogPlugin = pluginId)}
			/>
		{:else}
			<SettingsPlugins />
		{/if}
	{:else if active === 'LearnHarness'}
		<SettingsLearnHarness />
	{:else if active === 'Sync'}
		<SettingsSync />
	{:else if active === 'Connection'}
		<SettingsConnection />
		<div class="mt-6"><SettingsFileMappings readonly /></div>
	{:else}
		<SettingsLesson />
	{/if}
{/snippet}

{#snippet sectionNav(navClass: string, headingClass: string)}
	<nav aria-label="Settings sections" class={navClass}>
		<h1 class={headingClass}>Settings</h1>
		{#each groups as group (group.label)}
			<span class="mt-3 px-3 py-1 text-xs font-medium text-muted-foreground max-sm:hidden">
				{group.label}
			</span>
			{#each group.items as item (item)}
				<Button
					variant={section === item ? 'secondary' : 'ghost'}
					class="justify-start px-3 font-normal aria-current:font-medium aria-current:text-foreground"
					size="sm"
					aria-current={section === item ? 'page' : undefined}
					onclick={() => void selectSection(item)}
				>
					{item}
				</Button>
			{/each}{/each}
	</nav>
{/snippet}

{#if mode === 'dialog'}
	<div class="flex min-h-0 flex-1 flex-col">
		<ReconnectingLine />
		<div class="flex min-h-0 flex-1 max-sm:flex-col">
			{@render sectionNav(
				'flex w-48 shrink-0 flex-col gap-0.5 overflow-y-auto border-r bg-sidebar p-3 max-sm:w-full max-sm:flex-row max-sm:border-r-0 max-sm:border-b',
				'mt-2 px-3 text-base font-semibold tracking-tight max-sm:hidden'
			)}
			<div class="min-w-0 flex-1 overflow-y-auto bg-background px-8 py-6 max-sm:px-4">
				<h2 class="pr-10 text-lg font-medium">{section}</h2>
				{@render sectionContent(section)}
			</div>
		</div>
	</div>
{:else}
	<div class="min-h-svh" data-app-frame>
		<header
			class="flex h-16 items-center border-b px-6 max-md:h-[calc(3rem+var(--safe-top))] max-md:px-2 max-md:pt-(--safe-top)"
		>
			{#if phone && section}
				<Button variant="ghost" size="sm" onclick={() => void showSectionList()}>
					<ArrowLeft class="size-4" /> Settings
				</Button>
			{:else}
				<Button href={returnPath.path} variant="ghost" size="sm">
					<ArrowLeft class="size-4" /> Back
				</Button>
			{/if}
		</header>
		<ReconnectingLine />
		<div class="mx-auto flex max-w-5xl gap-12 px-6 py-12 max-md:px-4 max-md:py-6">
			{#if phone && !section}
				<nav aria-label="Settings sections" class="flex w-full flex-col">
					<h1 class="mb-4 px-1 text-lg font-semibold tracking-tight">Settings</h1>
					{#each groups as group (group.label)}
						<span class="mt-3 px-2.5 py-1 text-xs font-medium text-muted-foreground">
							{group.label}
						</span>
						{#each group.items as item (item)}
							<Button
								variant="ghost"
								class="justify-between rounded-none border-b"
								onclick={() => void selectSection(item)}
							>
								{item}
								<ChevronRight class="size-4 text-muted-foreground" aria-hidden="true" />
							</Button>
						{/each}{/each}
				</nav>
			{:else}
				{#if !phone}
					{@render sectionNav(
						'flex w-48 shrink-0 flex-col gap-0.5',
						'px-3 text-lg font-semibold tracking-tight'
					)}
				{/if}
				<main class="min-w-0 flex-1 pt-1">
					<h2 class="text-lg font-medium">{section}</h2>
					{@render sectionContent(section)}
				</main>
			{/if}
		</div>
	</div>
{/if}
