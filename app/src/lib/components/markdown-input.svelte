<script lang="ts">
	import {
		defaultValueCtx,
		Editor,
		editorViewCtx,
		editorViewOptionsCtx,
		parserCtx,
		remarkStringifyOptionsCtx,
		rootAttrsCtx,
		rootCtx,
		serializerCtx
	} from '@milkdown/kit/core';
	import { clipboard } from '@milkdown/kit/plugin/clipboard';
	import { history } from '@milkdown/kit/plugin/history';
	import { indent } from '@milkdown/kit/plugin/indent';
	import { commonmark } from '@milkdown/kit/preset/commonmark';
	import { gfm } from '@milkdown/kit/preset/gfm';
	import { baseKeymap, newlineInCode } from '@milkdown/kit/prose/commands';
	import type { Node } from '@milkdown/kit/prose/model';
	import { Plugin, TextSelection, type Transaction } from '@milkdown/kit/prose/state';
	import { Decoration, DecorationSet, type EditorView } from '@milkdown/kit/prose/view';
	import { $prose as prosePlugin } from '@milkdown/kit/utils';
	import {
		blockAt,
		closeFence,
		inertImageSchema,
		isBlankDoc,
		linkInputRule,
		openFence,
		preserveMathDelimiters
	} from './markdown-input.js';
	import { untrack } from 'svelte';
	import { pasteIsImages } from '#lib/session/composer-images.svelte.js';
	import { cn } from '#lib/utils.js';
	import './markdown-input.css';

	let {
		value = $bindable(''),
		placeholder = '',
		disabled = false,
		maxlength,
		class: className,
		'aria-label': ariaLabel,
		'data-testid': testId,
		onkeydown,
		oninput
	}: {
		value?: string;
		placeholder?: string;
		disabled?: boolean;
		/** Longest Markdown source allowed; edits past it are refused. */
		maxlength?: number;
		class?: string;
		'aria-label'?: string;
		'data-testid'?: string;
		onkeydown?: (event: KeyboardEvent) => void;
		oninput?: (value: string) => void;
	} = $props();

	const external = 'markdown-input-external';
	let view: EditorView | undefined;
	let serialize: ((doc: Node) => string) | undefined;
	let parse: ((markdown: string) => Node) | undefined;
	/** The Markdown the document holds now, so an outside `value` change can be told apart. */
	let current = untrack(() => value);
	let syncing = false;

	let pendingFocus: FocusOptions | undefined;

	/** Focuses the editor, or as soon as it is ready. */
	export function focus(options: FocusOptions = {}) {
		if (view) view.dom.focus(options);
		else pendingFocus = options;
	}

	export function blur() {
		pendingFocus = undefined;
		view?.dom.blur();
	}

	const markdownOf = (doc: Node) => (isBlankDoc(doc) ? '' : serialize!(doc).replace(/\n+$/, ''));

	function keydown(view: EditorView, event: KeyboardEvent): boolean {
		if (event.isComposing) return false;
		const block = blockAt(view.state);
		const modified = event.ctrlKey || event.metaKey || event.altKey;
		const enter = event.key === 'Enter' && !modified;
		if (enter && !event.shiftKey) {
			if (block === 'list') return false;
			const fenced = block === 'code' ? closeFence(view) : openFence(view);
			if (fenced) event.preventDefault();
			if (fenced || block === 'code') return fenced;
		}
		onkeydown?.(event);
		if (event.defaultPrevented) return true;
		if (enter && event.shiftKey) {
			if (block === 'code') newlineInCode(view.state, view.dispatch);
			else baseKeymap.Enter(view.state, view.dispatch, view);
			event.preventDefault();
			return true;
		}
		return event.key === 'Tab' && block === 'text';
	}

	const inputPlugin = prosePlugin(
		() =>
			new Plugin({
				filterTransaction: (tr: Transaction) =>
					maxlength === undefined ||
					!tr.docChanged ||
					!!tr.getMeta(external) ||
					markdownOf(tr.doc).length <= maxlength,
				props: {
					decorations: ({ doc }) => {
						const first = doc.firstChild;
						if (doc.childCount !== 1 || !first?.isTextblock || first.content.size) return null;
						return DecorationSet.create(doc, [
							Decoration.node(0, first.nodeSize, {
								class: 'is-empty',
								'data-placeholder': placeholder
							})
						]);
					}
				},
				view: () => ({
					update: (view, previous) => {
						if (syncing || view.state.doc.eq(previous.doc)) return;
						current = markdownOf(view.state.doc);
						if (current === value) return;
						value = current;
						oninput?.(current);
					}
				})
			})
	);

	function setMarkdown(markdown: string) {
		if (!view || !parse) return;
		const doc = parse(preserveMathDelimiters(markdown));
		const { state } = view;
		const tr = state.tr.replaceWith(0, state.doc.content.size, doc.content);
		current = markdown;
		syncing = true;
		try {
			view.dispatch(
				tr
					.setSelection(TextSelection.atEnd(tr.doc))
					.setMeta(external, true)
					.setMeta('addToHistory', false)
			);
		} finally {
			syncing = false;
		}
	}

	$effect(() => {
		if (value !== current) untrack(() => setMarkdown(value));
	});

	$effect(() => {
		void [placeholder, disabled, className, ariaLabel, testId];
		view?.setProps({});
	});

	function mount(root: HTMLElement) {
		let destroyed = false;
		const editor = Editor.make()
			.config((ctx) => {
				ctx.set(rootCtx, root);
				ctx.set(rootAttrsCtx, { class: 'contents' });
				ctx.update(remarkStringifyOptionsCtx, (options) => ({
					...options,
					handlers: { ...options.handlers, text: (node) => (node as { value: string }).value }
				}));
				ctx.set(defaultValueCtx, preserveMathDelimiters(current));
				ctx.update(editorViewOptionsCtx, (options) => ({
					...options,
					editable: () => !disabled,
					attributes: () => ({
						class: cn(
							'markdown-input markdown min-h-16 w-full flex-1 overflow-y-auto bg-transparent px-2.5 py-2 text-base outline-none md:text-sm',
							disabled && 'cursor-not-allowed opacity-50',
							className
						),
						role: 'textbox',
						'aria-multiline': 'true',
						'aria-label': ariaLabel ?? '',
						'aria-placeholder': placeholder,
						'aria-disabled': String(disabled),
						'data-slot': 'input-group-control',
						...(testId ? { 'data-testid': testId } : {})
					}),
					handleDOMEvents: {
						keydown,
						paste: (_view, event) => pasteIsImages(event.clipboardData),
						drop: (_view, event) => !!event.dataTransfer?.types.includes('Files')
					}
				}));
			})
			.use(commonmark)
			.use(inertImageSchema)
			.use(gfm)
			.use(history)
			.use(clipboard)
			.use(indent)
			.use(linkInputRule)
			.use(inputPlugin);
		const created = editor.create().then(() => {
			if (destroyed) return;
			editor.action((ctx) => {
				view = ctx.get(editorViewCtx);
				serialize = ctx.get(serializerCtx);
				parse = ctx.get(parserCtx);
			});
			if (value !== current) setMarkdown(value);
			if (pendingFocus) view!.dom.focus(pendingFocus);
		});
		return () => {
			destroyed = true;
			// prosemirror-history keeps the last edited plugin list for good. Its plugins reach this
			// component and the page around it, so the list is emptied once the editor is gone.
			const plugins = view?.state.plugins as unknown[] | undefined;
			view = undefined;
			void created.then(async () => {
				await editor.destroy();
				plugins?.splice(0);
			});
		};
	}
</script>

<div class="contents" {@attach mount}></div>
