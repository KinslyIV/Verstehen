<script lang="ts">
	import 'katex/dist/katex.min.css';
	import '@milkdown/crepe/theme/common/style.css';
	import { codeBlockConfig } from '@milkdown/kit/component/code-block';
	import { commandsCtx, editorViewCtx } from '@milkdown/kit/core';
	import { listenerConfigCtx } from '@milkdown/kit/plugin/listener';
	import {
		addBlockTypeCommand,
		clearTextInCurrentBlockCommand,
		codeBlockSchema
	} from '@milkdown/kit/preset/commonmark';
	import { TextSelection } from '@milkdown/kit/prose/state';
	import { Crepe } from '@milkdown/crepe';
	import { untrack } from 'svelte';
	import { noteImageUrl, saveNoteImage } from '#lib/api/client.js';
	import {
		applyNoteEdit,
		captureNoteSelection,
		insertNoteImage,
		isRemoteSrc,
		type NoteSelection
	} from './note-edits.js';
	import { useObsidianMarkdown } from './obsidian-markdown.js';
	import { renderMermaid, renderMermaidNow } from '#lib/markdown/mermaid-render.js';

	let {
		path,
		text,
		onchange,
		onerror,
		onmathpicker,
		onai,
		onteardown
	}: {
		path: string;
		/** The text the editor starts from; later edits flow out through `onchange` only. */
		text: string;
		onchange: (markdown: string) => void;
		onerror: (message: string) => void;
		onmathpicker: () => void;
		onai: () => void;
		/** This editor is going away, so selections captured from it can no longer be edited. */
		onteardown?: () => void;
	} = $props();

	let crepe: Crepe | undefined;
	/** The learner has put the cursor somewhere; until then it only sits at the note's start. */
	let cursorPlaced = false;

	/** Inserts at the cursor kept while the picker had focus: raw in code, inline math in text. */
	export function insertMath(latex: string) {
		crepe?.editor.action((ctx) => {
			const view = ctx.get(editorViewCtx);
			const { state } = view;
			const { pos, nodeBefore, nodeAfter, parent } = state.selection.$to;
			const { tr, schema } = state;
			if (parent.type.spec.code) {
				const separate = /\\[A-Za-z]+$/.test(latex) && /^[A-Za-z]/.test(nodeAfter?.text ?? '');
				tr.insertText(separate ? latex + ' ' : latex, pos);
			} else {
				const math = schema.nodes.math_inline;
				const nodes = [math.create({ value: latex })];
				if (nodeBefore?.type === math) nodes.unshift(schema.text(' '));
				if (nodeAfter?.type === math) nodes.push(schema.text(' '));
				tr.insert(pos, nodes);
			}
			const after = tr.mapping.map(pos);
			view.dispatch(tr.setSelection(TextSelection.near(tr.doc.resolve(after))).scrollIntoView());
			view.focus();
		});
	}

	/** Inserts an image block at the cursor, else at the note's end; false while still loading. */
	export function insertImage(src: string): boolean {
		if (!crepe) return false;
		crepe.editor.action((ctx) => insertNoteImage(ctx, src, cursorPlaced));
		return true;
	}

	/** The selection an AI edit works on, or undefined while the editor is still loading. */
	export function captureSelection(): NoteSelection | undefined {
		return crepe?.editor.action(captureNoteSelection);
	}

	/** Puts an AI edit into the note in one undo step; false when the note has changed since. */
	export function applyEdit(target: NoteSelection, text: string): boolean {
		return crepe?.editor.action((ctx) => applyNoteEdit(ctx, target, text)) ?? false;
	}

	export function focus() {
		crepe?.editor.action((ctx) => ctx.get(editorViewCtx).focus());
	}

	/** Runs before CodeMirror, which has its own Ctrl+Shift+M and Ctrl+Shift+K in code blocks. */
	function onkeydowncapture(event: KeyboardEvent) {
		if (!event.ctrlKey || !event.shiftKey) return;
		const action = { m: onmathpicker, k: onai }[event.key.toLowerCase()];
		if (!action) return;
		event.preventDefault();
		event.stopPropagation();
		action();
	}

	const mermaidIcon =
		'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="6" height="5" rx="1"/><rect x="15" y="3" width="6" height="5" rx="1"/><rect x="9" y="16" width="6" height="5" rx="1"/><path d="M6 8v3a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V8M12 13v3"/></svg>';

	const sparklesIcon =
		'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M12 3l1.9 5.6a2.4 2.4 0 0 0 1.5 1.5L21 12l-5.6 1.9a2.4 2.4 0 0 0-1.5 1.5L12 21l-1.9-5.6a2.4 2.4 0 0 0-1.5-1.5L3 12l5.6-1.9a2.4 2.4 0 0 0 1.5-1.5z"/></svg>';

	/** Minimal entry for Crepe's code-block language picker (no CodeMirror grammar). */
	const mermaidLanguage = {
		name: 'mermaid',
		alias: ['mermaid'],
		load: () => Promise.resolve(undefined)
	};

	function mermaidMarkup(svg: string): string {
		return `<div class="note-mermaid" data-testid="note-mermaid">${svg}</div>`;
	}

	function mermaidError(cause: unknown): string {
		const message = document.createElement('p');
		message.className = 'note-mermaid-error';
		message.dataset.testid = 'note-mermaid-error';
		message.textContent = cause instanceof Error ? cause.message : String(cause);
		return message.outerHTML;
	}

	async function upload(file: File): Promise<string> {
		try {
			return await saveNoteImage(path, file);
		} catch (cause) {
			onerror(cause instanceof Error ? cause.message : String(cause));
			throw cause;
		}
	}

	/** A Mermaid or display-math block whose preview rendered without an error. */
	function validPreview(block: Element): boolean {
		const preview = block.querySelector('.preview');
		return (
			!!preview?.querySelector('[data-testid="note-mermaid"], .katex-display') &&
			!preview.querySelector('[data-testid="note-mermaid-error"], .katex-error')
		);
	}

	function sourceShown(block: Element): boolean {
		return !block.querySelector('.codemirror-host')?.classList.contains('hidden');
	}

	function showPreviewOnly(block: Element) {
		if (sourceShown(block))
			block.querySelector<HTMLButtonElement>('.preview-toggle-button')?.click();
	}

	function editor(root: HTMLElement) {
		let disposed = false;
		const seen = new WeakSet<Element>();

		/** Shows saved Mermaid and display-math blocks as their result; new blocks stay open. */
		function collapseSavedPreviews() {
			for (const block of root.querySelectorAll<HTMLElement>('.milkdown-code-block')) {
				if (seen.has(block)) continue;
				if (validPreview(block)) {
					seen.add(block);
					if (!block.contains(document.activeElement)) showPreviewOnly(block);
				} else if (
					block.contains(document.activeElement) ||
					block.querySelector('[data-testid="note-mermaid-error"], .katex-error') ||
					(block.querySelector('.cm-content') &&
						!block.querySelector('.cm-content')?.textContent?.trim())
				) {
					seen.add(block);
				}
			}
		}

		/** Folds a valid preview block when focus moves to another part of the note. */
		function foldOnLeave(event: FocusEvent) {
			const block = (event.target as Element | null)?.closest?.('.milkdown-code-block');
			if (!block) return;
			const next = event.relatedTarget;
			const movedWithinNote = next instanceof Node && root.contains(next) && !block.contains(next);
			if (movedWithinNote && validPreview(block)) showPreviewOnly(block);
		}

		const observer = new MutationObserver(collapseSavedPreviews);
		observer.observe(root, { childList: true, subtree: true });
		root.addEventListener('focusout', foldOnLeave);
		const instance = new Crepe({
			root,
			defaultValue: untrack(() => text),
			preserveSource: true,
			features: { [Crepe.Feature.TopBar]: false, [Crepe.Feature.AI]: false },
			featureConfigs: {
				[Crepe.Feature.Placeholder]: { text: 'Write, or type / for blocks…' },
				[Crepe.Feature.CodeMirror]: {
					renderPreview: (language, content, applyPreview) => {
						if (language.toLowerCase() !== 'mermaid' || !content.trim()) return null;
						try {
							const svg = renderMermaidNow(content);
							if (svg !== null) return mermaidMarkup(svg);
						} catch (cause) {
							return mermaidError(cause);
						}
						void renderMermaid(content)
							.then((svg) => {
								if (!disposed) applyPreview(mermaidMarkup(svg));
							})
							.catch((cause) => {
								if (!disposed) applyPreview(mermaidError(cause));
							});
						return undefined;
					}
				},
				[Crepe.Feature.Toolbar]: {
					buildToolbar: (builder) => {
						builder.addGroup('ai', 'AI').addItem('ai', {
							label: 'Edit with AI',
							icon: sparklesIcon,
							shortcut: 'Ctrl+Shift+K',
							ariaKeyshortcuts: 'Control+Shift+K',
							active: () => false,
							onRun: () => onai()
						});
					}
				},
				[Crepe.Feature.BlockEdit]: {
					buildMenu: (builder) => {
						builder.getGroup('advanced').addItem('mermaid', {
							label: 'Mermaid',
							icon: mermaidIcon,
							onRun: (ctx) => {
								const commands = ctx.get(commandsCtx);
								const codeBlock = codeBlockSchema.type(ctx);
								commands.call(clearTextInCurrentBlockCommand.key);
								commands.call(addBlockTypeCommand.key, {
									nodeType: codeBlock,
									attrs: { language: 'mermaid' }
								});
							}
						});
					}
				},
				[Crepe.Feature.ImageBlock]: {
					onUpload: upload,
					proxyDomURL: (src: string) =>
						!src || isRemoteSrc(src)
							? src
							: noteImageUrl(
									untrack(() => path),
									src
								)
				}
			}
		});
		instance.editor.config((ctx) => {
			ctx.set(listenerConfigCtx, { debounce: 0 });
			ctx.update(codeBlockConfig.key, (prev) => ({
				...prev,
				languages: [
					...prev.languages,
					mermaidLanguage as unknown as (typeof prev.languages)[number]
				]
			}));
		});
		instance.on((listener) =>
			listener.markdownUpdated((_ctx, markdown, previous) => {
				if (markdown !== previous) onchange(markdown);
			})
		);
		const created = useObsidianMarkdown(instance)
			.then(() => instance.create())
			.then(() => (crepe = instance));
		return () => {
			disposed = true;
			observer.disconnect();
			root.removeEventListener('focusout', foldOnLeave);
			crepe = undefined;
			onteardown?.();
			void created.then(() => instance.destroy());
		};
	}
</script>

<div
	class="note-editor h-full overflow-y-auto"
	data-testid="note-editor"
	role="presentation"
	{onkeydowncapture}
	onfocusin={() => (cursorPlaced = true)}
	{@attach editor}
></div>

<style>
	.note-editor :global(.milkdown) {
		--crepe-color-background: var(--background);
		--crepe-color-on-background: var(--foreground);
		--crepe-color-surface: var(--popover);
		--crepe-color-surface-low: var(--muted);
		--crepe-color-on-surface: var(--popover-foreground);
		--crepe-color-on-surface-variant: var(--muted-foreground);
		--crepe-color-outline: var(--muted-foreground);
		--crepe-color-primary: var(--primary);
		--crepe-color-secondary: var(--secondary);
		--crepe-color-on-secondary: var(--secondary-foreground);
		--crepe-color-inverse: var(--foreground);
		--crepe-color-on-inverse: var(--background);
		--crepe-color-inline-code: var(--foreground);
		--crepe-color-error: var(--destructive);
		--crepe-color-hover: color-mix(in srgb, var(--foreground) 8%, var(--background));
		--crepe-color-selected: color-mix(in srgb, var(--foreground) 16%, var(--background));
		--crepe-color-inline-area: color-mix(in srgb, var(--foreground) 12%, var(--background));
		--crepe-base-font-size: 14px;
		--crepe-font-title: 'Inter Variable', sans-serif;
		--crepe-font-default: 'Inter Variable', sans-serif;
		--crepe-font-code: ui-monospace, SFMono-Regular, Menlo, monospace;
		--crepe-shadow-1: 0 1px 3px rgb(0 0 0 / 0.16), 0 0 0 1px var(--border);
		--crepe-shadow-2: 0 4px 12px rgb(0 0 0 / 0.2), 0 0 0 1px var(--border);
		background: transparent;
	}
	.note-editor:not(:focus-within) :global(.milkdown-toolbar) {
		display: none;
	}
	.note-editor :global(.milkdown .milkdown-table-block th),
	.note-editor :global(.milkdown .milkdown-table-block td) {
		border-color: color-mix(in srgb, var(--crepe-color-outline), transparent 55%);
	}
	.note-editor :global(.milkdown .ProseMirror) {
		padding: 12px 16px 40px 40px;
		min-height: 100%;
	}
	.note-editor :global(.milkdown .ProseMirror .note-callout) {
		--callout-color: #3b82f6;
		margin: 8px 0;
		border-left: 3px solid var(--callout-color);
		border-radius: 6px;
		padding: 8px 12px;
		box-sizing: border-box;
		background: color-mix(in srgb, var(--callout-color) 10%, transparent);
	}
	.note-editor :global(.milkdown .ProseMirror .note-callout::before) {
		content: none;
	}
	.note-editor :global(.milkdown .ProseMirror .note-callout[data-callout-color='cyan']) {
		--callout-color: #06b6d4;
	}
	.note-editor :global(.milkdown .ProseMirror .note-callout[data-callout-color='green']) {
		--callout-color: #22c55e;
	}
	.note-editor :global(.milkdown .ProseMirror .note-callout[data-callout-color='orange']) {
		--callout-color: #f97316;
	}
	.note-editor :global(.milkdown .ProseMirror .note-callout[data-callout-color='red']) {
		--callout-color: #ef4444;
	}
	.note-editor :global(.milkdown .ProseMirror .note-callout[data-callout-color='purple']) {
		--callout-color: #a855f7;
	}
	.note-editor :global(.milkdown .ProseMirror .note-callout[data-callout-color='gray']) {
		--callout-color: #9ca3af;
	}
	.note-editor :global(.note-callout-marker) {
		font-size: 12px;
		color: color-mix(in srgb, var(--callout-color) 70%, var(--foreground));
	}
	.note-editor :global(.note-callout:not(.note-callout-active) .note-callout-marker) {
		font-size: 0;
	}
	.note-editor :global(.note-callout:not(.note-callout-active) .note-callout-marker::before) {
		content: attr(data-label);
		font-size: 14px;
		font-weight: 600;
	}
	.note-editor :global(.note-callout-title) {
		font-weight: 600;
		color: color-mix(in srgb, var(--callout-color) 70%, var(--foreground));
	}
	.note-editor :global(.note-callout-break) {
		display: block;
		height: 0;
	}
	.note-editor :global(.note-mermaid) {
		--pele-bg: var(--background);
		--pele-fg: var(--foreground);
		--pele-muted: var(--muted-foreground);
		--pele-line: var(--muted-foreground);
		--pele-surface: var(--muted);
		--pele-surface-alt: var(--secondary);
		--pele-border: var(--muted-foreground);
		overflow-x: auto;
	}
	.note-editor :global(.note-mermaid svg) {
		display: block;
		max-width: 100%;
		height: auto;
		margin: auto;
	}
	.note-editor :global(.milkdown-code-block:has(.codemirror-host.hidden)) {
		background: transparent;
	}
	.note-editor :global(.milkdown-code-block:has(.codemirror-host.hidden) .tools) {
		position: absolute;
		top: 4px;
		right: 4px;
		z-index: 1;
		opacity: 0;
		transition: opacity 120ms;
	}
	.note-editor :global(.milkdown-code-block:has(.codemirror-host.hidden) .language-picker) {
		display: none;
	}
	.note-editor :global(.milkdown-code-block:has(.codemirror-host.hidden):hover .tools),
	.note-editor :global(.milkdown-code-block:has(.codemirror-host.hidden):focus-within .tools) {
		opacity: 1;
	}
	@media (pointer: coarse) {
		.note-editor :global(.milkdown-code-block:has(.codemirror-host.hidden) .tools) {
			opacity: 1;
		}
	}
	.note-editor :global(.note-mermaid-error) {
		margin: 0;
		font-size: 12px;
		color: var(--destructive);
	}
</style>
