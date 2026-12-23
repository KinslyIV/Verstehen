<script lang="ts">
	import { untrack } from 'svelte';
	import { LoaderCircle, Trash2 } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Textarea } from '#lib/components/ui/textarea/index.js';
	import { cn } from '#lib/utils.js';
	import { TEACHING_STYLE_META, type TeachingStyle } from './syllabus.js';

	const TEACHING_STYLES: readonly TeachingStyle[] = ['first_principles', 'problem_first'];

	let {
		mode,
		initialTitle,
		initialDescription = '',
		initialExamDate = '',
		initialTeachingStyle = 'first_principles',
		onsave,
		ondelete,
		onclose
	}: {
		mode: 'create' | 'edit';
		initialTitle: string;
		initialDescription?: string | null;
		initialExamDate?: string | null;
		initialTeachingStyle?: TeachingStyle | null;
		onsave: (meta: {
			title: string;
			description: string | null;
			exam_date: string | null;
			teaching_style: TeachingStyle;
		}) => Promise<boolean>;
		ondelete?: () => Promise<boolean>;
		onclose: () => void;
	} = $props();

	let title = $state(untrack(() => initialTitle));
	let description = $state(untrack(() => initialDescription ?? ''));
	let examDate = $state(untrack(() => initialExamDate ?? ''));
	let teachingStyle = $state<TeachingStyle>(
		untrack(() => initialTeachingStyle ?? 'first_principles')
	);
	let saving = $state(false);
	let confirmingDelete = $state(false);
	let error = $state('');

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		const cleanTitle = title.trim();
		if (!cleanTitle) {
			error = 'Title is required.';
			return;
		}
		saving = true;
		error = '';
		try {
			const ok = await onsave({
				title: cleanTitle,
				description: description.trim() || null,
				exam_date: examDate.trim() || null,
				teaching_style: teachingStyle
			});
			if (ok) onclose();
			else error = 'Could not save syllabus.';
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause);
		} finally {
			saving = false;
		}
	}

	async function remove() {
		if (!ondelete) return;
		saving = true;
		error = '';
		try {
			const ok = await ondelete();
			if (ok) onclose();
			else error = 'Could not delete syllabus.';
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause);
		} finally {
			saving = false;
		}
	}
</script>

<Dialog.Root open onOpenChange={(open) => !open && !saving && onclose()}>
	<Dialog.Content class="sm:max-w-md" data-testid="syllabus-meta-dialog">
		<Dialog.Header>
			<Dialog.Title class="text-sm">
				{mode === 'create' ? 'Create syllabus' : 'Edit syllabus'}
			</Dialog.Title>
			<Dialog.Description>
				Set a title, optional description, and optional exam date countdown.
			</Dialog.Description>
		</Dialog.Header>
		<form class="flex flex-col gap-3" onsubmit={(event) => void submit(event)}>
			<label class="flex flex-col gap-1 text-xs font-medium">
				Title
				<Input bind:value={title} required data-testid="syllabus-meta-title" />
			</label>
			<label class="flex flex-col gap-1 text-xs font-medium">
				Description
				<Textarea
					bind:value={description}
					rows={2}
					placeholder="Optional short overview of the course…"
					data-testid="syllabus-meta-description"
				/>
			</label>
			<label class="flex flex-col gap-1 text-xs font-medium">
				Exam date
				<Input type="date" bind:value={examDate} data-testid="syllabus-meta-exam-date" />
			</label>
			<div class="flex flex-col gap-1.5 text-xs">
				<span class="font-medium">Teaching style</span>
				<div
					role="group"
					aria-label="Teaching style"
					class="grid grid-cols-2 rounded-md border bg-background p-0.5"
				>
					{#each TEACHING_STYLES as style (style)}
						<button
							type="button"
							data-testid={`syllabus-meta-style-${style}`}
							aria-pressed={teachingStyle === style}
							onclick={() => (teachingStyle = style)}
							class={cn(
								'rounded px-2 py-1.5 text-xs font-medium transition-colors',
								teachingStyle === style
									? 'bg-accent text-foreground'
									: 'text-muted-foreground hover:text-foreground'
							)}
						>
							{TEACHING_STYLE_META[style].label}
						</button>
					{/each}
				</div>
				<p class="text-xs text-muted-foreground">
					{TEACHING_STYLE_META[teachingStyle].description}
				</p>
			</div>
			{#if error}
				<p role="alert" class="rounded-md bg-destructive/10 px-3 py-1.5 text-xs text-destructive">
					{error}
				</p>
			{/if}
			{#if mode === 'edit' && ondelete}
				<div class="rounded-md border border-destructive/30 p-3">
					{#if confirmingDelete}
						<p class="mb-2 text-xs text-muted-foreground">
							Delete this syllabus? Linked sessions and Knowledge Graph concepts stay intact.
						</p>
						<div class="flex gap-2">
							<Button
								type="button"
								variant="destructive"
								size="xs"
								disabled={saving}
								data-testid="syllabus-delete-confirm"
								onclick={() => void remove()}
							>
								Delete syllabus
							</Button>
							<Button
								type="button"
								variant="outline"
								size="xs"
								disabled={saving}
								onclick={() => (confirmingDelete = false)}
							>
								Cancel
							</Button>
						</div>
					{:else}
						<Button
							type="button"
							variant="ghost"
							size="xs"
							class="text-destructive hover:text-destructive"
							data-testid="syllabus-delete-button"
							onclick={() => (confirmingDelete = true)}
						>
							<Trash2 class="size-3.5" aria-hidden="true" /> Delete syllabus
						</Button>
					{/if}
				</div>
			{/if}
			<Dialog.Footer>
				<Button type="button" variant="outline" size="sm" disabled={saving} onclick={onclose}>
					Cancel
				</Button>
				<Button type="submit" size="sm" disabled={saving} data-testid="syllabus-meta-save">
					{#if saving}<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />{/if}
					{mode === 'create' ? 'Create' : 'Save'}
				</Button>
			</Dialog.Footer>
		</form>
	</Dialog.Content>
</Dialog.Root>
