<script lang="ts">
	import { Select } from '#lib/components/ui/select/index.js';
	import { untrack } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { LoaderCircle } from '@lucide/svelte';
	import type { SyllabusBlock, SyllabusBlockView } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Textarea } from '#lib/components/ui/textarea/index.js';
	import { slugifyBlockId, wouldCreateCycle } from './syllabus.js';

	let {
		mode,
		block,
		allBlocks,
		onsave,
		onclose
	}: {
		mode: 'create' | 'edit';
		block?: SyllabusBlockView;
		allBlocks: readonly SyllabusBlockView[];
		onsave: (value: SyllabusBlock) => Promise<boolean>;
		onclose: () => void;
	} = $props();

	let title = $state(untrack(() => block?.title ?? ''));
	let sources = $state(untrack(() => block?.sources ?? ''));
	const priorityId = $props.id();
	let priority = $state<'' | 'high' | 'medium' | 'low'>(untrack(() => block?.priority ?? ''));
	let targetDate = $state(untrack(() => block?.target_date ?? ''));
	let optional = $state(untrack(() => block?.optional ?? false));
	let objectivesText = $state(untrack(() => (block?.objectives ?? []).join('\n')));
	let notes = $state(untrack(() => block?.notes ?? ''));
	const dependsOn = new SvelteSet<string>(untrack(() => block?.depends_on ?? []));
	let saving = $state(false);
	let error = $state('');

	const prereqOptions = $derived(allBlocks.filter((item) => item.id !== block?.id));

	function toggleDep(depId: string, checked: boolean) {
		if (checked) dependsOn.add(depId);
		else dependsOn.delete(depId);
	}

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
			const existingIds = new Set(allBlocks.map((item) => item.id));
			const id = block?.id ?? slugifyBlockId(cleanTitle, existingIds);
			const objectives = objectivesText
				.split(/\r?\n/)
				.map((line) => line.trim())
				.filter(Boolean);
			const ok = await onsave({
				id,
				title: cleanTitle,
				sources: sources.trim() || null,
				priority: priority || null,
				target_date: targetDate.trim() || null,
				notes: notes.trim() || null,
				objectives,
				optional,
				depends_on: [...dependsOn],
				status: block?.status ?? 'not_started',
				session_ids: [...(block?.session_ids ?? [])],
				concept_ids: [...(block?.concept_ids ?? [])]
			});
			if (ok) onclose();
			else error = 'Could not save block. Check the fields and try again.';
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause);
		} finally {
			saving = false;
		}
	}
</script>

<Dialog.Root open onOpenChange={(open) => !open && !saving && onclose()}>
	<Dialog.Content
		class="max-h-[90svh] overflow-y-auto sm:max-w-lg"
		data-testid="block-editor-dialog"
	>
		<Dialog.Header>
			<Dialog.Title class="text-sm">{mode === 'create' ? 'Add block' : 'Edit block'}</Dialog.Title>
			<Dialog.Description>
				Define the topic title, source anchors, objectives, and prerequisites.
			</Dialog.Description>
		</Dialog.Header>
		<form class="flex flex-col gap-3" onsubmit={(event) => void submit(event)}>
			<label class="flex flex-col gap-1 text-xs font-medium">
				Title
				<Input
					bind:value={title}
					required
					placeholder="e.g. Block 1: DWH Architecture & OLAP"
					data-testid="block-editor-title"
				/>
			</label>
			<div class="grid gap-3 sm:grid-cols-2">
				<label class="flex flex-col gap-1 text-xs font-medium">
					Sources
					<Input
						bind:value={sources}
						placeholder="e.g. dwh Ch.1–2 · Ex 1"
						data-testid="block-editor-sources"
					/>
				</label>
				<div class="flex flex-col gap-1 text-xs font-medium">
					<label for={priorityId}>Priority</label>
					<Select
						id={priorityId}
						value={priority}
						onValueChange={(value) => (priority = value as typeof priority)}
						data-testid="block-editor-priority"
						options={[
							{ value: '', label: 'None' },
							{ value: 'high', label: 'High' },
							{ value: 'medium', label: 'Medium' },
							{ value: 'low', label: 'Low' }
						]}
					/>
				</div>
			</div>
			<div class="grid gap-3 sm:grid-cols-2">
				<label class="flex flex-col gap-1 text-xs font-medium">
					Target date
					<Input type="date" bind:value={targetDate} data-testid="block-editor-target-date" />
				</label>
				<label class="mt-5 flex items-center gap-2 text-xs font-medium select-none">
					<input
						type="checkbox"
						bind:checked={optional}
						data-testid="block-editor-optional"
						class="size-4 accent-primary"
					/>
					Optional / secondary block
				</label>
			</div>
			{#if prereqOptions.length > 0}
				<fieldset class="flex flex-col gap-1.5">
					<legend class="text-xs font-medium">Prerequisites</legend>
					<div class="max-h-32 space-y-1 overflow-y-auto rounded-md border p-2">
						{#each prereqOptions as candidate (candidate.id)}
							{@const cyclic = wouldCreateCycle(allBlocks, block?.id, candidate.id)}
							<label
								class="flex items-center gap-2 text-xs {cyclic
									? 'text-muted-foreground opacity-50'
									: 'cursor-pointer'}"
							>
								<input
									type="checkbox"
									checked={dependsOn.has(candidate.id)}
									disabled={cyclic}
									class="size-3.5 accent-primary"
									onchange={(event) => toggleDep(candidate.id, event.currentTarget.checked)}
								/>
								<span class="truncate">{candidate.title}</span>
							</label>
						{/each}
					</div>
				</fieldset>
			{/if}
			<label class="flex flex-col gap-1 text-xs font-medium">
				Objectives (one per line)
				<Textarea
					bind:value={objectivesText}
					rows={3}
					placeholder="Compare star and snowflake schemas&#10;Explain OLAP roll-up and drill-down"
					data-testid="block-editor-objectives"
					class="text-xs"
				/>
			</label>
			<label class="flex flex-col gap-1 text-xs font-medium">
				Notes (Markdown)
				<Textarea
					bind:value={notes}
					rows={3}
					placeholder="Key formulas, exam hints, or study notes…"
					data-testid="block-editor-notes"
					class="font-mono text-xs"
				/>
			</label>
			{#if error}
				<p role="alert" class="rounded-md bg-destructive/10 px-3 py-1.5 text-xs text-destructive">
					{error}
				</p>
			{/if}
			<Dialog.Footer>
				<Button type="button" variant="outline" size="sm" disabled={saving} onclick={onclose}>
					Cancel
				</Button>
				<Button type="submit" size="sm" disabled={saving} data-testid="block-editor-save">
					{#if saving}<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />{/if}
					{mode === 'create' ? 'Add block' : 'Save block'}
				</Button>
			</Dialog.Footer>
		</form>
	</Dialog.Content>
</Dialog.Root>
