import { registerCacheCleanup } from '#lib/layout/idle-cleanup.js';
import katex from 'katex';
import type { MathMarkup } from 'pele';
import { LruCache } from './lru';

const cache = new LruCache<string, { idPrefix: string; svg: string }>(100);

registerCacheCleanup((evictCaches) => {
	if (evictCaches) cache.clear();
});

function newIdPrefix(): string {
	return `verstehen-mermaid-${crypto.randomUUID()}`;
}

function renderMath(tex: string, size: number): MathMarkup | null {
	let markup: string;
	try {
		markup = katex.renderToString(tex, {
			displayMode: true,
			output: 'mathml',
			strict: false,
			trust: false
		});
	} catch (error) {
		if (error instanceof katex.ParseError) return null;
		throw error;
	}

	const probe = document.createElement('div');
	probe.innerHTML = markup;
	const formula = probe.querySelector('math');
	if (!formula) return null;
	probe.style.cssText = 'position:fixed;visibility:hidden;white-space:nowrap';
	probe.style.fontSize = `${size}px`;
	document.body.append(probe);
	try {
		const { width, height } = formula.getBoundingClientRect();
		return { html: formula.outerHTML, width, height };
	} finally {
		probe.remove();
	}
}

let pele: typeof import('pele') | undefined;

/** Renders at once when the renderer is already loaded, so a diagram can show in its first frame. */
export function renderMermaidNow(chart: string): string | null {
	if (!pele) return null;
	const idPrefix = newIdPrefix();
	const cached = cache.get(chart);
	if (cached) return cached.svg.replaceAll(cached.idPrefix, idPrefix);
	const { svg } = pele.render(chart, {
		idPrefix,
		fontFamily: 'ui-sans-serif, system-ui, sans-serif',
		fontSize: 16,
		links: false,
		images: false,
		math: renderMath
	});
	cache.set(chart, { idPrefix, svg });
	return svg;
}

export async function renderMermaid(chart: string, signal?: AbortSignal): Promise<string> {
	signal?.throwIfAborted();
	pele = await import('pele');
	signal?.throwIfAborted();
	return renderMermaidNow(chart)!;
}
