<script lang="ts">
	import { bundledLanguages, codeToTokens } from 'shiki';
	import CopyButton from '#lib/markdown/copy-button.svelte';
	import FileText from './file-text.svelte';
	import { languageForPath } from './preview.js';
	import { scrollState } from './scroll-state.js';

	let {
		sessionId,
		ownerKind = 'session',
		path,
		scrollTop,
		onstatechange,
		onclose
	}: {
		sessionId: string;
		ownerKind?: 'session' | 'folder';
		path: string;
		scrollTop?: number | null;
		onstatechange: (position: { scroll_top: number }) => void;
		onclose: () => void;
	} = $props();
	const language = $derived(languageForPath(path));

	const highlight = (text: string) =>
		codeToTokens(text.replace(/\n$/, ''), {
			lang: language in bundledLanguages ? (language as keyof typeof bundledLanguages) : 'text',
			themes: { light: 'github-light', dark: 'github-dark' }
		});
</script>

<FileText {sessionId} {ownerKind} {path} {onclose}>
	{#snippet children(text)}
		<div class="relative h-full" data-testid="code-viewer">
			<div class="absolute top-1 right-3 z-10">
				<CopyButton {text} label="Copy file" />
			</div>
			<div
				class="h-full overflow-auto"
				use:scrollState={{ top: scrollTop, onscroll: (top) => onstatechange({ scroll_top: top }) }}
			>
				<pre class="w-max min-w-full p-3 text-xs leading-6"><code
						>{#await highlight(text)}<span>{text}</span
							>{:then result}{#each result.tokens as line, i (i)}<span class="code-line"
									><span
										class="code-line-number mr-4 inline-block min-w-8 text-right text-muted-foreground select-none"
										data-line={i + 1}
										data-line-number
										aria-hidden="true"></span>{#each line as token, j (j)}<span
											style:color={token.color}
											style:--shiki-dark={token.htmlStyle?.['--shiki-dark']}>{token.content}</span
										>{/each}</span
								>{/each}{/await}</code
					></pre>
			</div>
		</div>
	{/snippet}
</FileText>

<style>
	.code-line {
		display: block;
		min-height: 1.5rem;
	}
	.code-line-number::before {
		content: attr(data-line);
	}
	:global(.dark) .code-line span {
		color: var(--shiki-dark, inherit) !important;
	}
</style>
