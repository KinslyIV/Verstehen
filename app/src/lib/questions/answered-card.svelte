<script lang="ts">
	import { Check, ChevronRight, X } from '@lucide/svelte';
	import type { QuestionAnswer } from '#lib/api/client.js';
	import { adaptiveQuestionLayout } from '#lib/layout/adaptive-question-layout.svelte.js';
	import { layout } from '#lib/layout/tiers.svelte.js';
	import { cn } from '#lib/utils.js';
	import {
		type AssessmentCorrection,
		answeredOptionLetters,
		answerForPresentation
	} from './answer-presentation.js';
	import ConfidenceRail from './confidence-rail.svelte';
	import { questionLabel, type Question } from './question-core.js';
	import { QuestionColumns } from './question-layout.svelte.js';
	import ReferenceCard from '#lib/references/reference-card.svelte';
	import MessageImages from '#lib/session/message-images.svelte';
	import ToolContent from './tool-content.svelte';
	import LearnerMarkdown from '#lib/markdown/learner-markdown.svelte';

	let {
		answer: saved,
		correction,
		source,
		entryId,
		cacheId
	}: {
		answer: QuestionAnswer;
		correction?: AssessmentCorrection;
		source?: Question;
		/** The tutor entry that asked the question, for quoting it. */
		entryId?: string;
		/** Identity of this card's layout decision; without it the card never adapts. */
		cacheId?: string;
	} = $props();
	const answer = $derived(answerForPresentation(saved, source));
	const letters = $derived(answeredOptionLetters(saved, source));
	const quiz = $derived(answer.kind === 'quiz' && !correction);
	const selected = $derived(new Set(answer.answers.map(({ index }) => index)));
	const correct = $derived(new Set(answer.correct_indices ?? []));
	const thinking = $derived(answer.thinking ?? answer.note);
	let whyOpen = $state(false);

	let card = $state<HTMLDivElement | null>(null);
	let questionColumn = $state<HTMLDivElement | null>(null);
	let answerColumn = $state<HTMLDivElement | null>(null);
	const label = $derived(questionLabel(answer.kind, answer.tool, answer.question_type));
	const adaptable = $derived(
		!!cacheId &&
			adaptiveQuestionLayout.enabled &&
			layout.tier !== 'phone' &&
			!answer.dismissed &&
			(answer.kind === 'quiz' || answer.kind === 'ask') &&
			(answer.options?.length ?? 0) > 0
	);
	let near = $state(false);

	/** Defer geometry reads so opening a transcript skips layout for distant answers. */
	$effect(() => {
		if (!adaptable || near || !card) return;
		const root = card.closest('[data-slot="message-scroller-viewport"]');
		const observer = new IntersectionObserver(
			(entries) => {
				if (entries.some((entry) => entry.isIntersecting)) near = true;
			},
			{ root, rootMargin: '100% 0px' }
		);
		observer.observe(card);
		return () => observer.disconnect();
	});

	const questionColumns = new QuestionColumns(() => ({
		id: cacheId,
		enabled: adaptable && near,
		card,
		question: questionColumn,
		answer: [answerColumn]
	}));
	const columns = $derived(questionColumns.columns);
</script>

{#if answer.reading_thinking}
	<details
		open
		data-testid="reading-thinking-block"
		class="mb-3 border-l pl-3 text-sm text-muted-foreground"
	>
		<summary class="cursor-pointer text-xs font-medium">Your thinking</summary>
		<LearnerMarkdown content={answer.reading_thinking} class="mt-2" />
	</details>
{/if}

{#if answer.dismissed}
	<div
		class="rounded-xl border bg-card p-4 text-sm text-muted-foreground"
		data-testid="answered-card"
	>
		<span class="font-medium" data-source-entry-id={entryId}>{answer.question_text}</span> — skipped
	</div>
{:else}
	<div
		bind:this={card}
		class="flex flex-col gap-3 rounded-xl border bg-card p-4 text-sm text-card-foreground"
		data-testid="answered-card"
		data-question-layout={columns ? 'columns' : 'stacked'}
	>
		<div
			class={columns ? 'grid grid-cols-[minmax(0,3fr)_minmax(21.25rem,2fr)] gap-x-6' : 'contents'}
		>
			<div
				bind:this={questionColumn}
				data-source-entry-id={entryId}
				class={columns ? 'flex min-w-0 flex-col gap-3' : 'contents'}
			>
				<div class="flex items-center gap-2 text-xs font-medium text-muted-foreground select-none">
					{label}
					{#if correction}
						<span class="rounded-md border px-1.5 py-0.5">Assessment withdrawn</span>
					{:else if quiz}
						<span
							class={cn(
								'rounded-md border px-1.5 py-0.5 text-xs',
								!answer.dont_know &&
									(answer.correct
										? 'border-success/35 text-success'
										: 'border-destructive/40 text-destructive')
							)}
						>
							{answer.dont_know ? "didn't know" : answer.correct ? 'correct' : 'incorrect'}
						</span>
					{/if}
				</div>
				<div class="font-medium">
					<ToolContent content={answer.question_text} />
				</div>
				{#if source?.details && answer.kind !== 'explain'}<div class="text-muted-foreground">
						<ToolContent content={source.details} />
					</div>{/if}
			</div>
			<div
				bind:this={answerColumn}
				class={columns ? 'flex min-w-0 flex-col justify-center gap-3' : 'contents'}
			>
				{#if answer.options?.length || answer.other}
					<div class="flex flex-col gap-1.5">
						{#each answer.options ?? [] as option (option.index)}
							{@const picked = selected.has(option.index)}
							{@const key = quiz && correct.has(option.index)}
							{@const letter = letters.get(option.index)}
							{@const description =
								answer.kind === 'ask' && source?.options[option.index - 1]?.description}
							<div
								class={cn(
									'@container flex items-start gap-2 rounded-lg border px-3 py-1.5 @sm:items-center',
									key
										? 'border-success/35 bg-success/5'
										: picked &&
												(quiz
													? 'border-destructive/40 bg-destructive/5'
													: 'border-foreground/30 bg-accent'),
									!picked && !key && 'text-muted-foreground'
								)}
							>
								{#if letter}<span
										data-option-letter={letter}
										class={cn(
											'mt-0.5 w-3 shrink-0 text-center text-xs font-medium @sm:mt-0',
											picked ? 'text-foreground' : 'text-muted-foreground'
										)}
									>
										{letter}
									</span>{/if}
								{#if key}<Check
										aria-label="Correct option"
										class="mt-[3px] size-3.5 shrink-0 text-success @sm:mt-0"
									/>
								{:else if picked && quiz}<X
										aria-label="Incorrect selection"
										class="mt-[3px] size-3.5 shrink-0 text-destructive @sm:mt-0"
									/>{/if}
								<div
									class="flex min-w-0 flex-1 flex-col gap-1 @sm:flex-row @sm:items-center @sm:gap-2"
								>
									<div class="min-w-0 flex-1" data-answered-option-label="">
										<ToolContent content={option.label} />
										{#if description}<ToolContent
												content={description}
												class="text-xs text-muted-foreground"
											/>{/if}
									</div>
									{#if picked || key}<span
											class={cn(
												'shrink-0 text-xs font-medium tracking-wide uppercase select-none',
												key ? 'text-success' : quiz ? 'text-destructive' : 'text-muted-foreground'
											)}
											data-testid="answered-option-tag"
										>
											{picked && key
												? 'Your answer · correct'
												: key
													? 'Correct answer'
													: 'Your answer'}
										</span>{/if}
								</div>
							</div>
						{/each}
						{#if answer.other}<div
								class="rounded-lg border border-primary bg-accent px-3 py-1.5 whitespace-pre-wrap"
							>
								“{answer.other}”
							</div>{/if}
					</div>
				{/if}
				{#if answer.text}<LearnerMarkdown content={answer.text} />{/if}
				{#if !answer.options?.length && answer.images?.length}<MessageImages
						images={answer.images}
						align="start"
					/>{/if}
				{#if answer.kind === 'quiz' && answer.confidence != null}
					<div class="flex items-center gap-3" data-testid="answered-confidence">
						<span class="shrink-0 text-xs font-medium text-muted-foreground select-none">
							Your confidence
						</span>
						<ConfidenceRail value={answer.confidence} class="min-w-0 flex-1" />
						<span class="w-10 text-right font-mono text-xs text-muted-foreground">
							{answer.confidence}%
						</span>
					</div>
				{/if}
				{#if answer.kind === 'quiz' && answer.dont_know}<p class="text-muted-foreground">
						Answered “I don't know”.
					</p>{/if}
			</div>
		</div>
		{#if thinking}
			<details class="border-l pl-3 text-muted-foreground">
				<summary class="cursor-pointer text-xs font-medium">Your thinking</summary>
				<LearnerMarkdown content={thinking} class="mt-2" />
			</details>
		{/if}
		{#if answer.options?.length && answer.images?.length}<MessageImages
				images={answer.images}
				align="start"
			/>{/if}
		{#if answer.references?.length}<div class="flex flex-col items-start gap-1">
				{#each answer.references as reference, index (index)}<ReferenceCard {reference} />{/each}
			</div>{/if}
		{#if correction}
			<div class="rounded-lg bg-muted p-3" data-testid="assessment-correction">
				<p class="mb-1 font-medium">Correction</p>
				<ToolContent content={correction.correction} />
				<ToolContent class="mt-1 text-muted-foreground" content={correction.reason} />
				<details class="mt-2 text-muted-foreground">
					<summary class="cursor-pointer text-xs">Original answer key (withdrawn)</summary>
					{#each answer.options ?? [] as option (option.index)}
						{#if correct.has(option.index)}<ToolContent content={option.label} />{/if}
					{/each}
					<ToolContent content={answer.committed ?? answer.explanation ?? ''} />
				</details>
			</div>
		{:else if quiz && answer.explanation}
			<div class="rounded-lg bg-muted/60">
				<button
					type="button"
					aria-expanded={whyOpen}
					class="flex w-full items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium text-muted-foreground hover:text-foreground"
					onclick={() => (whyOpen = !whyOpen)}
				>
					<ChevronRight
						class={cn('size-3.5 transition-transform', whyOpen && 'rotate-90')}
						aria-hidden="true"
					/>
					Explanation
				</button>
				{#if whyOpen}<div
						class="px-3 pb-3 text-muted-foreground"
						data-testid="answered-why"
						data-source-entry-id={entryId}
					>
						<ToolContent content={answer.explanation} />
					</div>{/if}
			</div>
		{/if}
		{#if !correction && answer.kind === 'explain' && answer.committed}
			<div
				class="rounded-lg bg-muted p-3 text-muted-foreground"
				data-testid="answered-committed"
				data-source-entry-id={entryId}
			>
				<span class="font-medium text-foreground select-none">The answer:</span>
				<ToolContent content={answer.committed} class="inline [&>p:first-child]:inline" />
			</div>
		{/if}
	</div>
{/if}
