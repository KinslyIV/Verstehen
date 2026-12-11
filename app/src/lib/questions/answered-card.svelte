<script lang="ts">
	import { Check, X } from '@lucide/svelte';
	import type { QuestionAnswer } from '#lib/api/client.js';
	import { adaptiveQuestionLayout } from '#lib/layout/adaptive-question-layout.svelte.js';
	import { layout } from '#lib/layout/tiers.svelte.js';
	import { cn } from '#lib/utils.js';
	import { answeredOptionLetters, answerForPresentation } from './answer-presentation.js';
	import ConfidenceRail from './confidence-rail.svelte';
	import { questionLabel, type Question } from './question-core.js';
	import { questionCardStandIn } from './question-card.js';
	import { QuestionLayoutState } from './question-layout.svelte.js';
	import {
		ANSWER_COLUMN_INSET_CSS,
		COLUMN_GAP_CSS,
		layoutFontKey,
		questionCardGeometry,
		rootRem
	} from './question-layout.js';
	import ReferenceCard from '#lib/references/reference-card.svelte';
	import ToolContent from './tool-content.svelte';

	let {
		answer: saved,
		source,
		entryId,
		cacheId
	}: {
		answer: QuestionAnswer;
		source?: Question;
		/** The tutor entry that asked the question, for quoting it. */
		entryId?: string;
		/** Identity of this card's measurements; without it the card never adapts. */
		cacheId?: string;
	} = $props();
	const answer = $derived(answerForPresentation(saved, source));
	const letters = $derived(answeredOptionLetters(saved, source));
	const quiz = $derived(answer.kind === 'quiz');
	const selected = $derived(new Set(answer.answers.map(({ index }) => index)));
	const correct = $derived(new Set(answer.correct_indices ?? []));
	const thinking = $derived(answer.thinking ?? answer.note);
	let whyOpen = $state(false);

	let card = $state<HTMLDivElement | null>(null);
	let questionColumn = $state<HTMLDivElement | null>(null);
	let questionText = $state<HTMLDivElement | null>(null);
	let detailsText = $state<HTMLDivElement | null>(null);
	let optionList = $state<HTMLDivElement | null>(null);
	let near = $state(false);
	let cardInner = $state(0);
	let rem = $state(16);
	let fontKey = $state('');
	const adaptable = $derived(
		adaptiveQuestionLayout.enabled &&
			layout.tier !== 'phone' &&
			!!cacheId &&
			!answer.dismissed &&
			(answer.kind === 'quiz' || answer.kind === 'ask') &&
			(answer.options?.length ?? 0) > 0
	);
	const geometry = $derived(questionCardGeometry(rem));
	const label = $derived(questionLabel(answer.kind, answer.tool, answer.question_type));
	const layoutState = new QuestionLayoutState(() => ({
		cacheId: `answered|${cacheId ?? ''}`,
		request:
			adaptable && near && cardInner > 0
				? { available: cardInner, base: geometry.base, floor: geometry.floor, key: fontKey }
				: null,
		identity: cacheId,
		live: () =>
			card && questionColumn && questionText
				? {
						root: card,
						question: questionColumn,
						options: optionList,
						observe: [questionText, detailsText, optionList]
					}
				: null,
		parts: (live) => {
			const labels = [
				...(live.options?.querySelectorAll<HTMLElement>('[data-answered-option-label]') ?? [])
			];
			const standIn = questionCardStandIn(live.root.ownerDocument, {
				label,
				kind: answer.kind === 'quiz' ? 'quiz' : 'ask',
				multiSelect: source?.mode === 'multi-select',
				question: questionText!,
				context: detailsText,
				options: labels,
				optionLetters: answer.options?.map(({ index }) => letters.get(index))
			});
			return {
				root: live.root,
				...standIn,
				media: { question: live.question, options: live.options }
			};
		}
	}));
	const columns = $derived(layoutState.layout?.kind === 'columns' ? layoutState.layout : null);

	function scrollParent(element: HTMLElement): HTMLElement | null {
		for (let p = element.parentElement; p; p = p.parentElement) {
			if (/(auto|scroll)/.test(getComputedStyle(p).overflowY)) return p;
		}
		return null;
	}

	/** An adaptable card measures once, the first time it nears the screen. */
	$effect(() => {
		if (!adaptable || near || !card) return;
		const observer = new IntersectionObserver(
			(entries) => {
				if (entries.some((entry) => entry.isIntersecting)) near = true;
			},
			{ root: scrollParent(card), rootMargin: '100% 0px' }
		);
		observer.observe(card);
		return () => observer.disconnect();
	});

	/** The card's inner width (padding included) is the question card's budget: the transcript width. */
	$effect(() => {
		const element = card;
		if (!adaptable || !near || !element) return;
		const sync = () => {
			cardInner = element.clientWidth;
			rem = rootRem(document);
			fontKey = layoutFontKey(getComputedStyle(document.body));
		};
		sync();
		const observer = new ResizeObserver(sync);
		observer.observe(element);
		return () => observer.disconnect();
	});
</script>

{#if answer.reading_thinking}
	<details
		open
		data-testid="reading-thinking-block"
		class="mb-3 border-l pl-3 text-sm text-muted-foreground"
	>
		<summary class="cursor-pointer text-xs font-medium">YOUR THINKING</summary>
		<p class="mt-2 whitespace-pre-wrap">{answer.reading_thinking}</p>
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
			class={columns ? 'grid' : 'contents'}
			style:grid-template-columns={columns
				? `minmax(0, 1fr) calc(${columns.answer}px - ${ANSWER_COLUMN_INSET_CSS})`
				: undefined}
			style:column-gap={columns ? COLUMN_GAP_CSS : undefined}
		>
			<div
				bind:this={questionColumn}
				data-source-entry-id={entryId}
				class={columns ? 'flex min-w-0 flex-col gap-3' : 'contents'}
			>
				<div
					class="flex items-center gap-2 text-xs font-medium tracking-wide text-muted-foreground uppercase select-none"
				>
					{label}
					{#if quiz}
						<span
							class={cn(
								'rounded-md border px-1.5 py-0.5 text-[0.65rem]',
								!answer.dont_know &&
									(answer.correct
										? 'border-green-600/40 text-green-700 dark:text-green-400'
										: 'border-destructive/40 text-destructive')
							)}
						>
							{answer.dont_know ? "didn't know" : answer.correct ? 'correct' : 'incorrect'}
						</span>
					{/if}
				</div>
				<div bind:this={questionText} class="font-medium">
					<ToolContent content={answer.question_text} />
				</div>
				{#if source?.details && answer.kind !== 'explain'}<div
						bind:this={detailsText}
						class="text-muted-foreground"
					>
						<ToolContent content={source.details} />
					</div>{/if}
			</div>
			<div class={columns ? 'flex min-w-0 flex-col justify-center gap-3' : 'contents'}>
				{#if answer.options?.length || answer.other}
					<div bind:this={optionList} class="flex flex-col gap-1.5">
						{#each answer.options ?? [] as option (option.index)}
							{@const picked = selected.has(option.index)}
							{@const key = quiz && correct.has(option.index)}
							{@const letter = letters.get(option.index)}
							{@const description =
								answer.kind === 'ask' && source?.options[option.index - 1]?.description}
							<div
								class={cn(
									'flex items-center gap-2 rounded-lg border px-3 py-1.5',
									key
										? 'border-green-600/50'
										: picked &&
												(quiz
													? 'border-destructive/50 bg-destructive/5'
													: 'border-primary bg-accent'),
									key && picked && 'bg-green-500/10',
									!picked && 'text-muted-foreground'
								)}
							>
								{#if letter}<span
										data-option-letter={letter}
										class={cn(
											'w-3 shrink-0 text-center text-xs font-medium',
											picked ? 'text-foreground' : 'text-muted-foreground'
										)}
									>
										{letter}
									</span>{/if}
								{#if key}<Check
										aria-label="Correct option"
										class="size-3.5 shrink-0 text-green-700 dark:text-green-400"
									/>
								{:else if picked && quiz}<X
										aria-label="Incorrect selection"
										class="size-3.5 shrink-0 text-destructive"
									/>{/if}
								<div class="min-w-0" data-answered-option-label="">
									<ToolContent content={option.label} />
									{#if description}<ToolContent
											content={description}
											class="text-xs text-muted-foreground"
										/>{/if}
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
				{#if answer.text}<div class="whitespace-pre-wrap">“{answer.text}”</div>{/if}
				{#if quiz && answer.confidence != null}
					<div class="flex items-center gap-3" data-testid="answered-confidence">
						<ConfidenceRail value={answer.confidence} class="min-w-0 flex-1" />
						<span class="w-10 text-right font-mono text-xs text-muted-foreground">
							{answer.confidence}%
						</span>
					</div>
				{/if}
				{#if quiz && answer.dont_know}<p class="text-muted-foreground">
						Answered “I don't know”.
					</p>{/if}
			</div>
		</div>
		{#if thinking}
			<details class="border-l pl-3 text-muted-foreground">
				<summary class="cursor-pointer text-xs font-medium uppercase">Your thinking</summary>
				<p class="mt-2 whitespace-pre-wrap">{thinking}</p>
			</details>
		{/if}
		{#if answer.references?.length}<div class="flex flex-col items-start gap-1">
				{#each answer.references as reference, index (index)}<ReferenceCard {reference} />{/each}
			</div>{/if}
		{#if quiz && answer.explanation}
			<button
				type="button"
				aria-expanded={whyOpen}
				class="self-start text-xs font-medium text-muted-foreground hover:text-foreground"
				onclick={() => (whyOpen = !whyOpen)}
			>
				{whyOpen ? 'Hide why' : 'Why'}
			</button>
			{#if whyOpen}<div class="rounded-lg bg-muted p-3 text-muted-foreground">
					<span class="font-medium">Why:</span>
					<ToolContent content={answer.explanation} class="inline [&>p:first-child]:inline" />
				</div>{/if}
		{/if}
		{#if answer.kind === 'explain' && answer.committed}
			<div class="rounded-lg bg-muted p-3 text-muted-foreground">
				<span class="font-medium text-foreground">The answer:</span>
				<ToolContent content={answer.committed} class="inline [&>p:first-child]:inline" />
			</div>
		{/if}
	</div>
{/if}
