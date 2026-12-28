<script lang="ts">
	import { onMount, untrack, type Snippet } from 'svelte';
	import {
		ArrowDown,
		ArrowDownWideNarrow,
		ChevronDown,
		Eye,
		Flag,
		Lightbulb,
		MessageCircleQuestion,
		MoreHorizontal
	} from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';
	import DockFooter from '#lib/questions/dock-footer.svelte';
	import * as InputGroup from '#lib/components/ui/input-group/index.js';
	import MarkdownInput from '#lib/components/markdown-input.svelte';
	import Nodes from '#lib/markdown/nodes.svelte';
	import type { ExplicitPracticeAction } from './state.js';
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
	import { isInert, isPlainEnterOutsideFields } from '#lib/questions/keyboard.js';
	import { questionPreview } from '#lib/questions/question-preview.js';
	import ToolContent from '#lib/questions/tool-content.svelte';
	import type { Reference } from '#lib/api/client.js';
	import ReferenceChips from '#lib/references/reference-chips.svelte';
	import { quoteCount } from '#lib/references/reference.js';
	import { pasteImages, type ComposerImages } from '#lib/session/composer-images.svelte.js';
	import PendingImages from '#lib/session/pending-images.svelte';

	let {
		statement,
		entryId,
		thinking = $bindable(''),
		expanded,
		busy,
		compacting = false,
		modelMenuOpen,
		onexpand,
		oncollapse,
		onsubmit,
		onaction,
		onstop,
		references = [],
		onremovereference,
		focusToken = 0,
		models,
		columnHeight = 0,
		images,
		acceptsImages = true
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
		oncollapse?: () => void;
		onsubmit: () => void;
		onaction?: (action: ExplicitPracticeAction) => void;
		onstop: () => void;
		/** The passages quoted for this problem; they are sent with the next thinking. */
		references?: Reference[];
		onremovereference?: (index: number) => void;
		/** Changes when a quote is added, so the field takes focus. */
		focusToken?: number;
		models?: Snippet;
		/** The transcript's height: the dock's whole height budget. 0 leaves the caps at their default. */
		columnHeight?: number;
		/** Images attached to the next thinking; they may be sent without text. */
		images?: ComposerImages;
		acceptsImages?: boolean;
	} = $props();
	let field = $state<MarkdownInput | null>(null);
	let root = $state<HTMLDivElement | null>(null);
	let viewport = $state<HTMLDivElement | null>(null);
	let body = $state<HTMLDivElement | null>(null);
	let card = $state<HTMLDivElement | null>(null);
	let statementPart = $state<HTMLDivElement | null>(null);
	let stopHeightHold: (() => void) | null = null;
	const preview = $derived(questionPreview(statement));
	const hasWork = $derived(!!thinking.trim() || !!images?.items.length);
	const imagesBlockSubmit = $derived(
		!!images && (images.blocked || (!acceptsImages && images.items.length > 0))
	);
	const canSubmit = $derived(hasWork && !imagesBlockSubmit && !busy && !compacting);
	const actionsDisabled = $derived(busy || compacting || imagesBlockSubmit);
	const canAsk = $derived(!!thinking.trim() && !actionsDisabled);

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
		const measure = () => {
			const wasWhole = frame.style.overflowY === 'auto';
			const focusedBefore = wasWhole ? visibleFocused(frame) : null;
			const budget = syncDockHeight(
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
			if (
				wasWhole &&
				budget.scrollWholeContent &&
				focusedBefore?.closest('form') &&
				frame.ownerDocument.activeElement === focusedBefore
			) {
				revealFocused(frame);
			}
		};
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

	function triggerAction(action: ExplicitPracticeAction) {
		if (!onaction || actionsDisabled) return;
		if (action === 'ask' && !thinking.trim()) return;
		onaction(action);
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
		if (modelMenuOpen || isInert(root) || !isPlainEnterOutsideFields(event)) return;
		event.preventDefault();
		if (hasWork) submit();
		else if (expanded) field?.focus();
	}

	onMount(() => {
		window.addEventListener('keydown', windowKey);
		return () => window.removeEventListener('keydown', windowKey);
	});
</script>

<div bind:this={root} class="mx-auto w-full max-w-3xl shrink-0 px-6 pt-2 pb-0 max-md:px-3">
	<div bind:this={viewport} data-dock-viewport="" class="overscroll-contain">
		<div bind:this={body}>
			{#if !expanded}
				<Button
					variant="outline"
					data-testid="practice-dock-bar"
					class="pointer-events-auto w-full justify-start gap-3 rounded-xl bg-card shadow-sm"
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
				data-model-shortcuts
				class="pointer-events-auto rounded-xl border bg-card shadow-sm"
			>
				<div class="flex items-center justify-between gap-2 px-4 pt-2.5 pb-1">
					<div class="text-xs font-medium text-muted-foreground select-none">Problem</div>
					{#if oncollapse}
						<Button
							type="button"
							size="icon-sm"
							variant="ghost"
							class="-my-1.5 -mr-2 text-muted-foreground hover:text-foreground coarse:-my-1"
							aria-label="Collapse problem"
							title="Collapse problem"
							data-testid="dock-collapse"
							onclick={oncollapse}
						>
							<ChevronDown class="size-4" />
						</Button>
					{/if}
				</div>
				<div
					data-dock-scroll-area=""
					class="overscroll-y-[var(--dock-overscroll,contain)] max-h-[var(--dock-max-h,42dvh)] space-y-1 overflow-y-auto px-4 pt-1 pb-4"
				>
					<div bind:this={statementPart}>
						<div data-source-entry-id={entryId}><ToolContent content={statement} /></div>
					</div>
				</div>
				<form
					class="border-t p-2"
					onfocusin={() => {
						if (viewport?.style.overflowY === 'auto') {
							requestAnimationFrame(() => {
								if (viewport) revealFocused(viewport);
							});
						}
					}}
					onsubmit={(event) => {
						event.preventDefault();
						submit();
					}}
				>
					<InputGroup.Root
						class="bg-background/60"
						onpaste={(event) => {
							if (images)
								pasteImages(
									event,
									(files) => images.add(files, acceptsImages),
									(message) => (images.notice = message)
								);
						}}
					>
						<InputGroup.Addon align="block-start" class="text-xs font-medium">
							Your thinking
						</InputGroup.Addon>
						<ReferenceChips
							{references}
							testid="dock-references"
							onremove={(index) => onremovereference?.(index)}
						/>
						{#if images}<PendingImages {images} {acceptsImages} />{/if}
						<MarkdownInput
							bind:this={field}
							bind:value={thinking}
							aria-label="Your thinking"
							placeholder="Work here, think out loud."
							class="max-h-40 min-h-16 px-3"
							onkeydown={fieldKey}
						/>
						<DockFooter
							submitLabel="Submit thinking"
							disabled={!canSubmit}
							{busy}
							{compacting}
							{onstop}
							{models}
							{images}
							{acceptsImages}
						>
							{#snippet actions()}
								{#if onaction}
									<div class="flex items-center gap-1">
										<Button
											type="button"
											size="sm"
											variant="ghost"
											data-testid="practice-action-hint"
											disabled={actionsDisabled}
											title="Ask for a hint without clearing your draft"
											onclick={() => triggerAction('hint')}
										>
											<Lightbulb class="size-3.5" aria-hidden="true" />
											<span>Hint</span>
										</Button>
										<Button
											type="button"
											size="sm"
											variant="ghost"
											data-testid="practice-action-ask"
											disabled={!canAsk}
											title={canAsk ? 'Ask a clarifying question' : 'Type a question first'}
											onclick={() => triggerAction('ask')}
										>
											<MessageCircleQuestion class="size-3.5" aria-hidden="true" />
											<span>Ask</span>
										</Button>
										<DropdownMenu.Root>
											<DropdownMenu.Trigger>
												{#snippet child({ props })}
													<Button
														{...props}
														type="button"
														size="icon-sm"
														variant="ghost"
														data-testid="practice-action-more"
														aria-label="More actions"
														title="More actions"
														disabled={actionsDisabled}
													>
														<MoreHorizontal class="size-4" aria-hidden="true" />
													</Button>
												{/snippet}
											</DropdownMenu.Trigger>
											<DropdownMenu.Content align="end" side="top" class="w-48">
												<DropdownMenu.Item
													data-testid="practice-action-show-solution"
													disabled={actionsDisabled}
													onSelect={() => triggerAction('show-solution')}
												>
													<Eye class="size-3.5" aria-hidden="true" />
													<span>Show solution</span>
												</DropdownMenu.Item>
												<DropdownMenu.Item
													data-testid="practice-action-step-down"
													disabled={actionsDisabled}
													onSelect={() => triggerAction('step-down')}
												>
													<ArrowDownWideNarrow class="size-3.5" aria-hidden="true" />
													<span>Easier</span>
												</DropdownMenu.Item>
												<DropdownMenu.Item
													data-testid="practice-action-flag-bad"
													disabled={actionsDisabled}
													onSelect={() => triggerAction('flag-bad')}
												>
													<Flag class="size-3.5" aria-hidden="true" />
													<span>Flag bad question</span>
												</DropdownMenu.Item>
											</DropdownMenu.Content>
										</DropdownMenu.Root>
									</div>
								{/if}
							{/snippet}
						</DockFooter>
					</InputGroup.Root>
				</form>
			</div>
		</div>
	</div>
</div>
