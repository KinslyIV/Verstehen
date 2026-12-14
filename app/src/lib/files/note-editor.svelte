<script lang="ts">
	import 'katex/dist/katex.min.css';
	import '@milkdown/crepe/theme/common/style.css';
	import { editorViewCtx } from '@milkdown/kit/core';
	import { listenerConfigCtx } from '@milkdown/kit/plugin/listener';
	import { TextSelection } from '@milkdown/kit/prose/state';
	import { Crepe } from '@milkdown/crepe';
	import { untrack } from 'svelte';
	import { noteImageUrl, saveNoteImage } from '#lib/api/client.js';

	let {
		path,
		text,
		onchange,
		onerror,
		onmathpicker
	}: {
		path: string;
		/** The text the editor starts from; later edits flow out through `onchange` only. */
		text: string;
		onchange: (markdown: string) => void;
		onerror: (message: string) => void;
		onmathpicker: () => void;
	} = $props();

	let crepe: Crepe | undefined;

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

	export function focus() {
		crepe?.editor.action((ctx) => ctx.get(editorViewCtx).focus());
	}

	/** Runs before CodeMirror, whose own Ctrl+Shift+M opens its lint panel in code blocks. */
	function onkeydowncapture(event: KeyboardEvent) {
		if (event.ctrlKey && event.shiftKey && event.key.toLowerCase() === 'm') {
			event.preventDefault();
			event.stopPropagation();
			onmathpicker();
		}
	}

	const isRemote = (src: string) => /^[a-z][a-z0-9+.-]*:/i.test(src) || src.startsWith('//');

	async function upload(file: File): Promise<string> {
		try {
			return await saveNoteImage(path, file);
		} catch (cause) {
			onerror(cause instanceof Error ? cause.message : String(cause));
			throw cause;
		}
	}

	function editor(root: HTMLElement) {
		const instance = new Crepe({
			root,
			defaultValue: untrack(() => text),
			preserveSource: true,
			features: { [Crepe.Feature.TopBar]: false, [Crepe.Feature.AI]: false },
			featureConfigs: {
				[Crepe.Feature.Placeholder]: { text: 'Write, or type / for blocks…' },
				[Crepe.Feature.ImageBlock]: {
					onUpload: upload,
					proxyDomURL: (src: string) =>
						!src || isRemote(src)
							? src
							: noteImageUrl(
									untrack(() => path),
									src
								)
				}
			}
		});
		instance.editor.config((ctx) => ctx.set(listenerConfigCtx, { debounce: 0 }));
		instance.on((listener) =>
			listener.markdownUpdated((_ctx, markdown, previous) => {
				if (markdown !== previous) onchange(markdown);
			})
		);
		const created = instance.create().then(() => (crepe = instance));
		return () => {
			crepe = undefined;
			void created.then(() => instance.destroy());
		};
	}
</script>

<div
	class="note-editor h-full overflow-y-auto"
	data-testid="note-editor"
	role="presentation"
	{onkeydowncapture}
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
		--crepe-color-outline: var(--border);
		--crepe-color-primary: var(--primary);
		--crepe-color-secondary: var(--secondary);
		--crepe-color-on-secondary: var(--secondary-foreground);
		--crepe-color-inverse: var(--foreground);
		--crepe-color-on-inverse: var(--background);
		--crepe-color-inline-code: var(--foreground);
		--crepe-color-error: var(--destructive);
		--crepe-color-hover: var(--accent);
		--crepe-color-selected: var(--accent);
		--crepe-color-inline-area: var(--muted);
		--crepe-base-font-size: 14px;
		--crepe-font-title: 'Inter Variable', sans-serif;
		--crepe-font-default: 'Inter Variable', sans-serif;
		--crepe-font-code: ui-monospace, SFMono-Regular, Menlo, monospace;
		--crepe-shadow-1: 0 1px 2px rgb(0 0 0 / 0.2);
		--crepe-shadow-2: 0 2px 8px rgb(0 0 0 / 0.25);
		background: transparent;
	}
	.note-editor :global(.milkdown .ProseMirror) {
		padding: 16px 20px 48px 44px;
		min-height: 100%;
	}
</style>
