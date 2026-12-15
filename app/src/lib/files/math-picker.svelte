<script lang="ts">
	import LatexGlyph from '#lib/graph/latex-glyph.svelte';
	import { cn } from '#lib/utils.js';
	import { customMathSymbols, watchCustomMathSymbols } from './custom-math-symbols.svelte.js';
	import { searchMathSymbols, type MathSymbol } from './math-symbols.js';

	let {
		oninsert,
		oncancel,
		onleave
	}: {
		oninsert: (symbol: MathSymbol) => void;
		/** Escape: close and give focus back to the note. */
		oncancel: () => void;
		/** Focus moved elsewhere: close without taking focus back. */
		onleave: () => void;
	} = $props();

	watchCustomMathSymbols();
	let query = $state('');
	let active = $state(0);
	const results = $derived(searchMathSymbols(query, customMathSymbols.items));
	const activeIndex = $derived(Math.min(active, results.length - 1));

	function onkeydown(event: KeyboardEvent) {
		if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
			event.preventDefault();
			const step = event.key === 'ArrowDown' ? 1 : -1;
			active = (activeIndex + step + results.length) % Math.max(results.length, 1);
		} else if (event.key === 'Enter') {
			event.preventDefault();
			if (results[activeIndex]) oninsert(results[activeIndex]);
		} else if (event.key === 'Escape') {
			event.preventDefault();
			event.stopPropagation();
			oncancel();
		}
	}

	function onfocusout(event: FocusEvent) {
		const picker = event.currentTarget as HTMLElement;
		if (!picker.contains(event.relatedTarget as Node | null)) onleave();
	}

	const revealWhen = (isActive: boolean) => (option: HTMLElement) => {
		if (isActive) option.scrollIntoView({ block: 'nearest' });
	};
</script>

<div
	class="absolute top-2 right-2 z-20 flex max-h-[min(24rem,calc(100%-1rem))] w-80 flex-col overflow-hidden rounded-md border bg-popover text-popover-foreground shadow-lg"
	data-testid="math-picker"
	{onfocusout}
>
	<input
		{@attach (input) => input.focus()}
		bind:value={query}
		oninput={() => (active = 0)}
		{onkeydown}
		role="combobox"
		aria-label="Search math symbols"
		aria-expanded="true"
		aria-controls="math-symbol-list"
		aria-activedescendant={results.length ? `math-symbol-${activeIndex}` : undefined}
		placeholder="Search: gradient, \eta, element of…"
		class="shrink-0 border-b bg-transparent px-3 py-2 text-sm outline-none placeholder:text-muted-foreground"
	/>
	<div id="math-symbol-list" role="listbox" aria-label="Math symbols" class="overflow-y-auto p-1">
		{#each results as symbol, index (symbol.latex)}
			<button
				type="button"
				id="math-symbol-{index}"
				role="option"
				tabindex="-1"
				aria-selected={index === activeIndex}
				class={cn(
					'flex w-full cursor-pointer items-center gap-3 rounded-sm px-2 py-1 text-left text-sm',
					index === activeIndex && 'bg-accent text-accent-foreground'
				)}
				onmousedown={(event) => event.preventDefault()}
				onmousemove={() => (active = index)}
				onclick={() => oninsert(symbol)}
				{@attach revealWhen(index === activeIndex)}
			>
				<LatexGlyph
					command={symbol.latex}
					class="flex w-12 shrink-0 justify-center"
					testid="math-symbol-preview"
				/>
				<span class="min-w-0 flex-1 truncate">{symbol.name}</span>
				<code class="shrink-0 text-xs text-muted-foreground">{symbol.latex}</code>
			</button>
		{:else}
			<p class="px-2 py-3 text-center text-xs text-muted-foreground">No matching symbol.</p>
		{/each}
	</div>
</div>
