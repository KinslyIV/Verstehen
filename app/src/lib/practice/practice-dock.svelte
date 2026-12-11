<script lang="ts">
	import { onMount, untrack, type Snippet } from 'svelte';
	import { ArrowDown, Square } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as InputGroup from '#lib/components/ui/input-group/index.js';
	import Nodes from '#lib/markdown/nodes.svelte';
	import {
		clearDockHeight,
		DOCK_HEIGHT_REGION,
		syncDockHeight
	} from '#lib/questions/dock-height.js';
	import {
		captureReadingPosition,
		holdAcrossSwitch,
		restoreReadingPosition,
		revealFocused,
		visibleFocused
	} from '#lib/questions/dock-switch.js';
	import { isPlainEnterOutsideFields } from '#lib/questions/keyboard.js';
	import { questionPreview } from '#lib/questions/question-preview.js';
	import ToolContent from '#lib/questions/tool-content.svelte';
	import type { Reference } from '#lib/api/client.js';
	import ReferenceChips from '#lib/references/reference-chips.svelte';
	import { quoteCount } from '#lib/references/reference.js';

	let {
		statement,
		entryId,
		thinking = $bindable(''),
		expanded,
		busy,
		compacting = false,
		modelMenuOpen,
		onexpand,
		onsubmit,
		onstop,
		references = [],
		onremovereference,
		focusToken = 0,
		models,
		columnHeight = 0
	}: {
		statement: string;
		/** The tutor entry that posed the problem, for quoting it. */
		entryId?: string;
		thinking?: string;
		expanded: boolean;
		busy: boolean;
		compacting?: boolean;
		modelMenuOpen: boolean;
		onexpand: () => void;
		onsubmit: () => void;
		onstop: () => void;
		/** The passages quoted for this problem; they are sent with the next thinking. */
		references?: Reference[];
		onremovereference?: (index: number) => void;
		/** Changes when a quote is added, so the field takes focus. */
		focusToken?: number;
		models?: Snippet;
		/** The transcript's height: the dock's whole height budget. 0 leaves the caps at their default. */
		columnHeight?: number;
	} = $props();
	let field = $state<HTMLTextAreaElement | null>(null);
	let root = $state<HTMLDivElement | null>(null);
	let viewport = $state<HTMLDivElement | null>(null);
	let body = $state<HTMLDivElement | null>(null);
	let card = $state<HTMLDivElement | null>(null);
	let statementPart = $state<HTMLDivElement | null>(null);
	let stopHeightHold: (() => void) | null = null;
	const preview = $derived(questionPreview(statement));
	const canSubmit = $derived(!!thinking.trim() && !busy && !compacting);

	$effect(() => () => stopHeightHold?.());

	let seenFocusToken = untrack(() => focusToken);
	$effect(() => {
		if (focusToken === seenFocusToken) return;
		seenFocusToken = focusToken;
		untrack(() => field?.focus({ preventScroll: true }));
	});

	/** The card scrolls inside the transcript's height: caps follow every size change that moves them. */
	$effect(() => {
		const [block, frame, content, panel] = [root?.parentElement, viewport, body, card];
		if (!block || !frame || !content || !panel) return;
		if (!columnHeight) return clearDockHeight(frame);
		let raf = 0;
		const measure = () =>
			syncDockHeight(
				{ block, viewport: frame, body: content, card: panel },
				columnHeight,
				expanded,
				() => {
					if (!expanded || !statementPart) return;
					const anchors = captureReadingPosition(statementPart, null, false);
					const focused = visibleFocused(frame);
					if (!anchors.length && !focused) return;
					return () => {
						stopHeightHold?.();
						stopHeightHold = holdAcrossSwitch(
							frame,
							() => {
								restoreReadingPosition(anchors);
								if (focused && frame.ownerDocument.activeElement === focused) revealFocused(frame);
							},
							{ onStop: () => (stopHeightHold = null) }
						);
					};
				}
			);
		const schedule = () => {
			if (raf) return;
			raf = requestAnimationFrame(() => {
				raf = 0;
				measure();
			});
		};
		measure();
		const observer = new ResizeObserver(schedule);
		for (const element of [block, frame, content, panel, panel.querySelector(DOCK_HEIGHT_REGION)]) {
			if (element) observer.observe(element);
		}
		return () => {
			if (raf) cancelAnimationFrame(raf);
			observer.disconnect();
		};
	});

	function submit() {
		if (canSubmit) onsubmit();
	}

	function fieldKey(event: KeyboardEvent) {
		if (
			!event.isComposing &&
			event.key === 'Enter' &&
			(!event.shiftKey || event.ctrlKey || event.metaKey)
		) {
			event.preventDefault();
			submit();
		}
	}

	function windowKey(event: KeyboardEvent) {
		if (modelMenuOpen || !isPlainEnterOutsideFields(event)) return;
		event.preventDefault();
		if (thinking.trim()) submit();
		else if (expanded) field?.focus();
	}

	onMount(() => {
		window.addEventListener('keydown', windowKey);
		return () => window.removeEventListener('keydown', windowKey);
	});
</script>

<div
	bind:this={root}
	class="mx-auto w-full max-w-3xl shrink-0 px-6 pt-2 pb-6 max-md:px-3 max-md:pb-[calc(0.75rem+var(--safe-bottom))]"
>
	<div bind:this={viewport} data-dock-viewport="" class="overscroll-contain">
		<div bind:this={body}>
			{#if !expanded}
				<Button
					variant="outline"
					data-testid="practice-dock-bar"
					class="w-full justify-start gap-3 rounded-xl bg-card"
					onclick={onexpand}
				>
					<span class="text-xs font-medium text-muted-foreground">Problem</span>
					<span class="min-w-0 flex-1 truncate text-left [&_.katex]:align-middle">
						<Nodes nodes={preview} />
					</span>
					{#if references.length}<span
							data-testid="dock-quote-count"
							class="shrink-0 text-xs text-muted-foreground"
						>
							{quoteCount(references.length)}
						</span>{/if}
					<span class="flex shrink-0 items-center gap-1.5">Work <ArrowDown class="size-3" /></span>
				</Button>
			{/if}
			<div
				bind:this={card}
				hidden={!expanded}
				data-testid="practice-dock"
				class="rounded-xl border bg-card shadow-sm"
			>
				<div
					data-dock-scroll-area=""
					class="max-h-[var(--dock-max-h,42dvh)] space-y-1 overflow-y-auto overscroll-contain p-4"
				>
					<div bind:this={statementPart}>
						<div class="text-xs font-medium tracking-wide text-muted-foreground uppercase">
							Problem
						</div>
						<div data-source-entry-id={entryId}><ToolContent content={statement} /></div>
					</div>
				</div>
				<form
					class="border-t p-2"
					onsubmit={(event) => {
						event.preventDefault();
						submit();
					}}
				>
					<InputGroup.Root class="bg-background/60">
						<InputGroup.Addon align="block-start" class="text-xs font-medium uppercase">
							Your thinking
						</InputGroup.Addon>
						<ReferenceChips
							{references}
							testid="dock-references"
							onremove={(index) => onremovereference?.(index)}
						/>
						<InputGroup.Textarea
							bind:ref={field}
							bind:value={thinking}
							aria-label="Your thinking"
							placeholder="Work here, think out loud."
							class="max-h-40 min-h-16 px-3"
							onkeydown={fieldKey}
						/>
						<InputGroup.Addon align="block-end" class="flex-wrap">
							<span aria-hidden="true" class="text-xs font-normal text-muted-foreground">
								{compacting ? 'compacting session…' : '↵ submits · ⇧↵ newline'}
							</span>
							<div class="ml-auto flex items-center gap-2">
								{@render models?.()}
								{#if busy}<Button
										type="button"
										size="icon-sm"
										variant="ghost"
										aria-label="Stop"
										onclick={onstop}
									>
										<Square class="size-4" />
									</Button>{/if}
								<Button type="submit" size="sm" disabled={!canSubmit}>Submit thinking</Button>
							</div>
						</InputGroup.Addon>
					</InputGroup.Root>
				</form>
			</div>
		</div>
	</div>
</div>
