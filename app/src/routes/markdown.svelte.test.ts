import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import { tick } from 'svelte';
import { setMode } from 'mode-watcher';
import { render as renderWithPele } from 'pele';
import Assistant from '#lib/markdown/assistant-message.svelte';
import Learner from '#lib/markdown/learner-message.svelte';
import { completeFixture, streamingFixture } from '#lib/markdown/fixtures.js';
import { registerCacheCleanup, scheduleCleanup } from '#lib/layout/idle-cleanup.js';
import './layout.css';

vi.mock('pele', { spy: true });

function annotations() {
	return [...document.querySelectorAll('annotation')].map((n) => n.textContent);
}

test('single_newlines_break_but_code_and_lists_keep_structure', async () => {
	await render(Assistant, { content: 'one\ntwo\n\n- alpha\n- beta\n\n```text\na\nb\n```' });
	expect(document.querySelectorAll('br')).toHaveLength(1);
	expect(document.querySelectorAll('li')).toHaveLength(2);
	await expect.element(page.getByTestId('md-code')).toBeVisible();
});

test('cjk_emphasis_and_literal_link_boundaries_match_lh', async () => {
	await render(Assistant, {
		content: '中文**「重点」**。日本語**「大切」**。한국어**「중요」**.\nhttps://example.com。后续'
	});
	expect(document.querySelectorAll('strong')).toHaveLength(3);
	await page.getByRole('link', { name: 'https://example.com', exact: true }).click();
	await expect
		.element(page.getByRole('link', { name: 'Open link' }))
		.toHaveAttribute('href', 'https://example.com/');
});

test('single_dollar_legacy_and_less_than_math_preserve_tex_and_currency', async () => {
	await render(Assistant, {
		content: String.raw`$a<b$ \(x^2\) \[y^2\] A price: $5.`,
		streaming: false
	});
	expect(annotations()).toEqual(['a<b', 'x^2', 'y^2']);
	expect(document.body.textContent).toContain('$5');
	expect(document.querySelectorAll('.katex-error')).toHaveLength(0);
});

test('hardening_removes_scripts_events_unsafe_links_and_all_images', async () => {
	await render(Assistant, {
		content:
			'<script>alert(1)</script><b onclick="alert(1)">safe</b>\n\n[unsafe](javascript:alert) ![remote](https://example.com/a) ![data](data:image/png;base64,AAAA)'
	});
	expect(
		document.querySelectorAll('.markdown script, .markdown [onclick], .markdown img')
	).toHaveLength(0);
	expect(document.body.textContent).toContain('[blocked]');
	expect(document.body.textContent).not.toContain('alert(1)');
});

test('learner_text_renders_markdown_through_the_sanitized_pipeline', async () => {
	await render(Learner, { content: '**bold** $a$ <img src=x onerror="alert(1)">' });
	await expect.poll(() => document.querySelector('strong')?.textContent).toBe('bold');
	await expect.poll(() => document.querySelectorAll('.katex').length).toBeGreaterThan(0);
	expect(document.querySelector('[onerror]')).toBeNull();
});

for (const theme of ['dark', 'light'] as const)
	test(`streaming_prefixes_update_the_same_renderer_without_losing_less_than_text_${theme}`, async () => {
		setMode(theme);
		document.documentElement.classList.toggle('dark', theme === 'dark');
		await tick();
		const screen = await render(Assistant, { content: '' });
		for (const source of [
			'$a',
			'$a<',
			'$a<b',
			'$a<b TAIL',
			'$a<b$ TAIL',
			'before <b TAIL',
			'**bold TAIL'
		]) {
			await screen.rerender({ content: source });
			if (source.includes('TAIL'))
				await expect.poll(() => document.body.textContent).toContain('TAIL');
			if (source.includes('<b')) await expect.poll(() => document.body.textContent).toContain('<b');
		}
		await expect.poll(() => document.querySelector('strong')?.textContent).toBe('bold TAIL');
		for (let i = 0; i <= streamingFixture.length; i++) {
			await screen.rerender({ content: streamingFixture.slice(0, i) });
			await tick();
			expect(
				document.querySelectorAll('.markdown script, .markdown img, .katex-error')
			).toHaveLength(0);
		}
		await expect.poll(annotations).toEqual(['a<b']);
	});

for (const theme of ['dark', 'light']) {
	for (const [name, content] of [
		['complete', completeFixture],
		['streaming', streamingFixture]
	]) {
		test(`markdown_fixture_${name}_${theme}`, async () => {
			await page.viewport(1280, 1400);
			setMode(theme as 'dark' | 'light');
			document.documentElement.classList.toggle('dark', theme === 'dark');
			await tick();
			const screen = await render(Assistant, { content });
			screen.container.style.cssText =
				'max-width:760px;margin:32px auto;padding:24px;background:var(--background);color:var(--foreground)';
			if (name === 'complete')
				await expect
					.poll(() => document.querySelector('[data-testid="md-mermaid"] svg'), { timeout: 15000 })
					.toBeTruthy();
			expect(document.documentElement.classList.contains('dark')).toBe(theme === 'dark');
			await document.fonts.ready;
			await page.screenshot({
				path: `../../markdown-output/${name}-${theme}.png`,
				element: screen.container
			});
			expect(document.querySelectorAll('.katex-error')).toHaveLength(0);
		});
	}
}

test('formula_exponents_and_indices_are_smaller_than_their_base', async () => {
	await render(Assistant, { content: String.raw`$x^2 + y_i$` });
	const size = (element: Element) => parseFloat(getComputedStyle(element).fontSize);
	const base = size(document.querySelector('.katex-html')!);
	const scripts = [...document.querySelectorAll('.katex-html .mtight > .mord')];
	expect(scripts).toHaveLength(2);
	for (const script of scripts) expect(size(script)).toBeCloseTo(base * 0.7, 1);
});

test('mermaid_renders_a_valid_graph', async () => {
	const { renderMermaid } = await import('#lib/markdown/mermaid-render.js');
	const svg = await renderMermaid('graph LR\n A --> B');
	expect(svg).toContain('pele-flowchart');
});

test('mermaid_typesets_math_in_node_and_edge_labels', async () => {
	await render(Assistant, {
		content:
			'```mermaid\n' +
			String.raw`flowchart LR
A["Square $$x^2$$"] -->|"$$\frac{a}{b}$$"| B["Result"]
B --> C["Invalid $$\notARealCommand$$"]
B --> D["$$\href{https://example.com}{x}$$"]` +
			'\n```'
	});

	const diagram = page.getByTestId('md-mermaid');
	await expect.element(diagram.getByText('Square', { exact: true })).toBeVisible();
	await expect.element(diagram.getByText('Result', { exact: true })).toBeVisible();
	await expect.element(diagram.getByText(/Invalid.*notARealCommand/)).toBeVisible();
	const svg = document.querySelector('[data-testid="md-mermaid"] svg')!;
	for (const selector of ['math msup', 'math mfrac']) {
		const bounds = svg.querySelector(selector)?.getBoundingClientRect();
		expect(bounds?.width).toBeGreaterThan(0);
		expect(bounds?.height).toBeGreaterThan(0);
	}
	expect(svg.querySelector('a, [href], [src]')).toBeNull();
});

test('mermaid_cache_returns_the_same_diagram_with_a_fresh_id', async () => {
	const { renderMermaid } = await import('#lib/markdown/mermaid-render.js');
	const render = vi.mocked(renderWithPele);
	render.mockClear();
	const idPattern = /verstehen-mermaid-[0-9a-f-]{36}/;
	const chart = 'sankey-beta\nSource,Target,5';
	const [first, second] = await Promise.all([renderMermaid(chart), renderMermaid(chart)]);
	expect(render).toHaveBeenCalledTimes(1);
	const firstId = idPattern.exec(first)![0];
	const secondId = idPattern.exec(second)![0];
	expect(first).toContain(`url(#${firstId}-sankey-`);
	expect(secondId).not.toBe(firstId);
	expect(second).not.toContain(firstId);
	expect(second.replaceAll(secondId, firstId)).toBe(first);
});

test('mermaid_skips_renders_aborted_before_layout', async () => {
	const { renderMermaid } = await import('#lib/markdown/mermaid-render.js');
	const render = vi.mocked(renderWithPele);
	render.mockClear();
	const controller = new AbortController();
	const stale = renderMermaid('graph LR\n Stale --> Job', controller.signal);
	controller.abort(new Error('stale'));
	await expect(stale).rejects.toThrow('stale');
	expect(render).not.toHaveBeenCalled();
});

test('mermaid_renders_nodes_without_loading_images_or_enabling_links', async () => {
	const { renderMermaid } = await import('#lib/markdown/mermaid-render.js');
	const svg = await renderMermaid(
		'flowchart LR\nA@{ img: "https://example.com/image.png", label: "Diagram node" } --> B\nclick B "https://example.com"'
	);
	expect(svg).toContain('Diagram node');
	expect(svg).not.toMatch(/<(?:a|image)\b|https:\/\/example\.com/);
});

test('mermaid_updates_colors_in_place_when_the_theme_changes', async () => {
	setMode('dark');
	document.documentElement.classList.add('dark');
	await render(Assistant, { content: '```mermaid\nsequenceDiagram\nAlice->>Bob: Hello\n```' });
	const diagram = () => document.querySelector<SVGElement>('[data-testid="md-mermaid"] svg');
	await expect.poll(diagram).toBeTruthy();
	const svg = diagram()!;
	const darkColor = getComputedStyle(svg).color;
	setMode('light');
	document.documentElement.classList.remove('dark');
	await tick();
	expect(diagram()).toBe(svg);
	expect(getComputedStyle(svg).color).not.toBe(darkColor);
});

test('block_controls_copy_literal_code_display_math_and_markdown_table', async () => {
	const copy = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
	const source = 'const a = 1;\nconst b = 2;';
	const screen = await render(Assistant, {
		content:
			'```js startLine=7\n' + source + '\n```\n\n$$\nx^2\n$$\n\n| a | b |\n|---|---|\n| 1 | 2 |'
	});
	await expect.poll(() => document.querySelector('.code-line')?.textContent).toBe('7const a = 1;');
	await page.getByRole('button', { name: 'Copy code', exact: true }).click();
	expect(copy).toHaveBeenLastCalledWith(source);
	await page.getByRole('button', { name: 'Copy TeX', exact: true }).click();
	expect(copy).toHaveBeenLastCalledWith('$$\nx^2\n$$');
	await page.getByRole('button', { name: 'Copy table', exact: true }).click();
	expect(copy).toHaveBeenLastCalledWith('| a | b |\n| --- | --- |\n| 1 | 2 |');
	await screen.rerender({ content: '```unknown-language noLineNumbers\n' + source + '\n```' });
	await expect.poll(() => document.querySelector('.code-line')?.textContent).toBe('const a = 1;');
	copy.mockRestore();
});

test('copy_table_preserves_katex_math_and_inline_code_without_duplicating_text', async () => {
	const copy = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
	await render(Assistant, {
		content: [
			'| $A$ | $B$ | $F$ | $G$ | $F \\to G$ |',
			'| --- | --- | --- | --- | --- |',
			'| 0 | a \\| b | `foo` | $\\|x\\|$ | $A \\land B$ |'
		].join('\n')
	});
	await page.getByRole('button', { name: 'Copy table', exact: true }).click();
	expect(copy).toHaveBeenLastCalledWith(
		[
			'| $A$ | $B$ | $F$ | $G$ | $F \\to G$ |',
			'| --- | --- | --- | --- | --- |',
			'| 0 | a \\| b | `foo` | $\\|x\\|$ | $A \\land B$ |'
		].join('\n')
	);
	copy.mockRestore();
});

test('copied_display_math_renders_again_as_display_math', async () => {
	const copy = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
	const screen = await render(Assistant, { content: '$$\n\\int_0^1 x^2\\,dx\n$$' });
	await page.getByRole('button', { name: 'Copy TeX', exact: true }).click();
	const copied = copy.mock.lastCall![0];
	expect(copied).toBe('$$\n\\int_0^1 x^2\\,dx\n$$');
	await screen.rerender({ content: copied });
	expect(document.querySelectorAll('.katex-display')).toHaveLength(1);
	copy.mockRestore();
});

test('mermaid_copies_its_whole_fence_including_info_string_meta', async () => {
	const copy = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
	const markdown = '```mermaid title="Proof chart"\nflowchart LR\nAlpha --> Beta\n```';
	await render(Assistant, { content: markdown });
	await expect.poll(() => document.querySelector('[data-testid="md-mermaid"] svg')).toBeTruthy();
	await page.getByRole('button', { name: 'Copy diagram source', exact: true }).click();
	expect(copy).toHaveBeenLastCalledWith(markdown);
	copy.mockRestore();
});

test('mermaid_copy_outruns_backtick_fences_in_its_source', async () => {
	const copy = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
	await render(Assistant, { content: '````mermaid\ngraph LR\n  A --> B\n```\n````' });
	await expect.element(page.getByRole('button', { name: 'Copy diagram source' })).toBeVisible();
	await page.getByRole('button', { name: 'Copy diagram source', exact: true }).click();
	expect(copy).toHaveBeenLastCalledWith('````mermaid\ngraph LR\n  A --> B\n```\n````');
	copy.mockRestore();
});

test('copy_table_keeps_inline_formatting_links_and_alignment', async () => {
	const copy = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
	const table = [
		'| Expression | New objects | Shared with the original |',
		'| :--- | :---: | ---: |',
		'| `a.copy()`, `a[:]` | the **outer list** | *every* ~~old~~ element |',
		'| $x^2$ | [Guide](https://example.com/guide) | a\\|b snake\\_case |'
	].join('\n');
	const screen = await render(Assistant, { content: table });
	await page.getByRole('button', { name: 'Copy table', exact: true }).click();
	const copied = copy.mock.lastCall![0];
	expect(copied).toBe(table.replace('snake\\_case', 'snake_case'));
	await screen.rerender({ content: copied });
	expect(document.querySelector('td strong')?.textContent).toBe('outer list');
	expect(document.querySelector('td em')?.textContent).toBe('every');
	expect(document.querySelector('td del')?.textContent).toBe('old');
	expect(document.querySelector('td a')?.getAttribute('href')).toBe('https://example.com/guide');
	copy.mockRestore();
});

test('mermaid_expand_opens_the_diagram_full_window', async () => {
	await render(Assistant, { content: '```mermaid\ngraph LR\n  A --> B\n```' });
	await page.getByRole('button', { name: 'Expand diagram' }).click();
	const zoomed = page.getByTestId('md-mermaid-zoomed');
	await expect.element(zoomed).toBeVisible();
	const box = zoomed.element().getBoundingClientRect();
	expect(box.width).toBe(window.innerWidth);
	expect(box.height).toBe(window.innerHeight);
	await page.getByRole('button', { name: 'Close zoomed view' }).click();
	await expect.element(zoomed).not.toBeInTheDocument();
});

test('expanded_mermaid_zooms_pans_and_fits_back', async () => {
	await render(Assistant, { content: '```mermaid\ngraph LR\n  A --> B\n```' });
	await page.getByRole('button', { name: 'Expand diagram' }).click();
	const view = page.getByTestId('md-mermaid-view').element() as HTMLElement;
	const zoomOf = () => Number(view.dataset.zoom);
	await expect.poll(zoomOf).toBeGreaterThan(0.02);
	const fitted = zoomOf();
	await page.getByRole('button', { name: 'Zoom in' }).click();
	await expect.poll(zoomOf).toBeCloseTo(Math.min(4, fitted * 1.25));
	const region = page.getByRole('region', { name: /Diagram viewport/ }).element() as HTMLElement;
	Object.assign(region, { setPointerCapture() {} });
	const zoomed = view.style.transform;
	const fire = (type: string, x: number) =>
		region.dispatchEvent(
			new PointerEvent(type, { bubbles: true, button: 0, pointerId: 3, clientX: x, clientY: 50 })
		);
	fire('pointerdown', 50);
	fire('pointermove', 90);
	await expect.poll(() => view.style.transform).not.toBe(zoomed);
	const zoomInButton = page.getByRole('button', { name: 'Zoom in' }).element() as HTMLElement;
	zoomInButton.dispatchEvent(
		new WheelEvent('wheel', {
			bubbles: true,
			cancelable: true,
			deltaY: -200,
			clientX: 10,
			clientY: 10
		})
	);
	await expect.poll(zoomOf).toBeGreaterThan(fitted * 1.25);
	const afterControlsWheel = zoomOf();
	const closeButton = page
		.getByRole('button', { name: 'Close zoomed view' })
		.element() as HTMLElement;
	closeButton.dispatchEvent(
		new WheelEvent('wheel', {
			bubbles: true,
			cancelable: true,
			deltaY: -200,
			clientX: 10,
			clientY: 10
		})
	);
	await expect.poll(zoomOf).toBeGreaterThan(afterControlsWheel);
	await page.getByRole('button', { name: 'Fit diagram to screen' }).click();
	await expect.poll(zoomOf).toBe(fitted);
	await page.getByRole('button', { name: 'Zoom out' }).click();
	expect(zoomOf()).toBe(fitted);
});

test('expanded_mermaid_uses_distinct_svg_ids_from_inline_diagram', async () => {
	await render(Assistant, { content: '```mermaid\nsankey-beta\nA,B,10\nB,C,5\n```' });
	await page.getByRole('button', { name: 'Expand diagram' }).click();
	const view = page.getByTestId('md-mermaid-view').element() as HTMLElement;
	const inlineIds = [
		...document.querySelectorAll('[data-testid="md-mermaid"] > .diagram [id]')
	].map((el) => el.id);
	const zoomedIds = [...view.querySelectorAll('[id]')].map((el) => el.id);
	expect(inlineIds.length).toBeGreaterThan(0);
	expect(zoomedIds.length).toBe(inlineIds.length);
	for (const id of zoomedIds) expect(inlineIds).not.toContain(id);
});

test('expanded_mermaid_keeps_last_valid_svg_during_malformed_streaming_update', async () => {
	const screen = await render(Assistant, {
		content: '```mermaid\ngraph LR\n  A --> B',
		streaming: true
	});
	await expect.poll(() => document.querySelector('[data-testid="md-mermaid"] svg')).toBeTruthy();
	await page.getByRole('button', { name: 'Expand diagram' }).click();
	const view = page.getByTestId('md-mermaid-view');
	await expect.element(view).toBeVisible();
	await screen.rerender({
		content: '```mermaid\ngraph LR\n  A --> B["',
		streaming: true
	});
	await expect.element(view).toBeVisible();
	expect(view.element().querySelector('svg')).toBeTruthy();
});

test('mermaid_streaming_updates_render_latest_source_and_recover_after_error', async () => {
	const screen = await render(Assistant, {
		content: '```mermaid\ngraph LR\n A --> B',
		streaming: true
	});
	await expect.poll(() => document.querySelector('[data-testid="md-mermaid"] svg')).toBeTruthy();
	await screen.rerender({ content: '```mermaid\ngraph LR\n A --> C' });
	await expect
		.poll(() => document.querySelector('[data-testid="md-mermaid"] svg')?.textContent)
		.toContain('C');
	await screen.rerender({ content: '```mermaid\nnot a diagram', streaming: false });
	await expect.element(page.getByText('Diagram failed to render')).toBeVisible();
	await page.getByRole('button', { name: 'Retry', exact: true }).click();
	await expect.element(page.getByText('Diagram failed to render')).toBeVisible();
	await screen.rerender({ content: '```mermaid\ngraph LR\n A --> D', streaming: true });
	await expect
		.poll(() => document.querySelector('[data-testid="md-mermaid"] svg')?.textContent)
		.toContain('D');
});

test('long_stream_keeps_finalized_dom_stable', async () => {
	const prefix =
		Array.from({ length: 50 }, (_, i) => `Paragraph ${i}: **Explain the idea** with $x^2$.`).join(
			'\n\n'
		) + '\n\n';
	const screen = await render(Assistant, { content: prefix });
	const first = document.querySelector('.markdown p');
	for (let i = 0; i <= 50; i++)
		await screen.rerender({ content: prefix + streamingFixture.slice(0, i) });
	expect(document.querySelector('.markdown p')).toBe(first);
	expect(document.querySelectorAll('.katex-error')).toHaveLength(0);
	await expect.poll(annotations).toHaveLength(51);
});

test('all_five_alert_markers_are_case_insensitive_and_require_a_marker_line', async () => {
	const content =
		['note', 'TIP', 'Important', 'warning', 'CAUTION']
			.map((kind) => `> [!${kind}]\n> Explain why.`)
			.join('\n\n') + '\n\n> [!NOTE] inline prose stays a quote';
	await render(Assistant, { content });
	expect(document.querySelectorAll('.markdown aside')).toHaveLength(5);
	expect(document.querySelector('blockquote')?.textContent).toContain('[!NOTE] inline prose');
});

test('streaming_code_prefixes_keep_dollars_and_legacy_delimiters_literal', async () => {
	const screen = await render(Assistant, { content: '' });
	const source = '```text\n$a<b$ and \\(x\\)\n```';
	for (let i = 8; i <= source.length; i++) {
		await screen.rerender({ content: source.slice(0, i) });
		expect(annotations()).toEqual([]);
	}
	await expect
		.poll(() => document.querySelector('[data-testid="md-code"] code')?.textContent)
		.toContain('$a<b$ and \\(x\\)');
});

test('mounted_messages_keep_their_dom_when_quiet_cleanup_clears_the_trees', async () => {
	await render(Assistant, { content: completeFixture, streaming: false });
	await expect.poll(() => document.querySelector('[data-testid=md-code] span[style]')).toBeTruthy();
	await expect.poll(() => document.querySelector('[data-testid=md-mermaid] svg')).toBeTruthy();
	const cleaned = vi.fn();
	registerCacheCleanup(cleaned);
	const observer = new MutationObserver(() => {});
	observer.observe(document.body, { subtree: true, childList: true, characterData: true });
	vi.useFakeTimers();
	scheduleCleanup();
	vi.advanceTimersByTime(5_000);
	vi.useRealTimers();
	await tick();
	expect(cleaned).toHaveBeenCalledWith(false);
	expect(observer.takeRecords()).toEqual([]);
	observer.disconnect();
});
