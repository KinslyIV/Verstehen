<script lang="ts">
	import { onDestroy } from 'svelte';
	import { beforeNavigate } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { ArrowLeft } from '@lucide/svelte';
	import type { Station, StationPlan } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import SetupDialog from '#lib/components/setup-dialog.svelte';
	import { cn } from '#lib/utils.js';
	import { PracticeLaunch } from './practice-launch.svelte.js';
	import StationCard from './station-card.svelte';
	import { StationsState } from './stations.svelte.js';
	import { practicedCount, stationQuery } from './stations.js';

	const stations = new StationsState();
	const launch = new PracticeLaunch();
	const selected = $derived(page.url.searchParams.get('session') ?? undefined);
	const plan = $derived(stations.plan);

	let navigations = 0;
	beforeNavigate(() => void navigations++);

	/** A launch may open its session only if the learner has not started going elsewhere since. */
	function practice(plan: StationPlan, station: Station) {
		const started = navigations;
		void launch.start(plan, station, () => navigations === started);
	}

	$effect(() => stations.select(selected));
	onDestroy(() => stations.dispose());
</script>

{#snippet failure(message: string)}
	<div role="alert" class="flex items-center gap-2 p-2 text-sm">
		<p class="min-w-0 flex-1 text-destructive">{message}</p>
		<Button size="sm" variant="outline" onclick={() => stations.retry()}>Retry</Button>
	</div>
{/snippet}

<section class="flex h-full min-w-0" aria-label="Station Practice">
	<nav
		aria-label="Lessons"
		class={cn(
			'flex w-64 shrink-0 flex-col gap-0.5 overflow-y-auto border-r p-3 max-md:w-full max-md:border-r-0',
			selected && 'max-md:hidden'
		)}
	>
		{#if stations.lessonsFailure}{@render failure(stations.lessonsFailure)}{/if}
		{#if stations.lessons === undefined}
			{#if !stations.lessonsFailure}
				<p class="p-2 text-sm text-muted-foreground">Loading…</p>
			{/if}
		{:else if stations.lessons.length === 0}
			<p class="p-2 text-sm text-muted-foreground">No lesson plans yet.</p>
		{:else}
			{#each stations.lessons as lesson (lesson.session_id)}
				<Button
					href={`${resolve('/(lesson)/stations')}${stationQuery(lesson.session_id)}`}
					variant="ghost"
					data-testid="station-lesson"
					aria-current={lesson.session_id === selected ? 'page' : undefined}
					class={cn(
						'h-auto justify-start py-2 font-normal',
						lesson.session_id === selected ? 'bg-accent text-foreground' : 'text-muted-foreground'
					)}
				>
					<span class="truncate">{lesson.title}</span>
				</Button>
			{/each}
		{/if}
	</nav>

	<div class={cn('min-w-0 flex-1 overflow-y-auto', !selected && 'max-md:hidden')}>
		<div class="mx-auto flex max-w-3xl flex-col gap-4 p-6 max-md:p-4">
			{#if selected === undefined}
				<p class="text-sm text-muted-foreground">Choose a lesson plan.</p>
			{:else}
				<Button
					href={resolve('/(lesson)/stations')}
					variant="ghost"
					size="sm"
					class="-ml-2 gap-1.5 self-start text-muted-foreground md:hidden"
					data-testid="stations-back"
				>
					<ArrowLeft class="size-4" aria-hidden="true" /> Lessons
				</Button>
				{#if stations.planFailure}{@render failure(stations.planFailure)}{/if}
				{#if plan}
					{#key plan.session_id}
						<div>
							<h1 class="text-lg font-semibold tracking-tight" data-testid="station-plan-title">
								{plan.title}
							</h1>
							<p class="mt-1 text-sm text-muted-foreground" data-testid="stations-progress">
								{practicedCount(plan)} of {plan.stations.length} stations practiced
							</p>
						</div>
						<ul class="flex flex-col gap-2" aria-label="Stations">
							{#each plan.stations as station, index (station.id)}
								<StationCard
									{station}
									attempts={plan.attempts}
									number={index + 1}
									launching={launch.isLaunching(plan, station)}
									disabled={launch.busy}
									failure={launch.failureOf(plan, station)}
									onpractice={() => practice(plan, station)}
								/>
							{/each}
							{#if plan.not_placed.length > 0}
								<StationCard
									station={{ title: 'Not placed', ideas: plan.not_placed }}
									attempts={plan.attempts}
								/>
							{/if}
						</ul>
					{/key}
				{:else if stations.planMissing}
					<p class="text-sm text-muted-foreground">This lesson plan no longer exists.</p>
				{:else if !stations.planFailure}
					<p class="text-sm text-muted-foreground">Loading…</p>
				{/if}
			{/if}
		</div>
	</div>
</section>

{#if launch.setup}
	<SetupDialog onclose={() => (launch.setup = false)} ondone={() => (launch.setup = false)} />
{/if}
