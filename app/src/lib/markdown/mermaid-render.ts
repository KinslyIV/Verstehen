import katex from 'katex';
import type { MathMarkup } from 'pele';

const CACHE_LIMIT = 100;
const cache = new Map<string, { idPrefix: string; svg: string }>();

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

export async function renderMermaid(chart: string, signal?: AbortSignal): Promise<string> {
	signal?.throwIfAborted();
	const { render } = await import('pele');
	signal?.throwIfAborted();
	const idPrefix = newIdPrefix();
	const cached = cache.get(chart);
	if (cached) return cached.svg.replaceAll(cached.idPrefix, idPrefix);
	const { svg } = render(chart, {
		idPrefix,
		fontFamily: 'ui-sans-serif, system-ui, sans-serif',
		fontSize: 16,
		links: false,
		images: false,
		math: renderMath
	});
	cache.set(chart, { idPrefix, svg });
	if (cache.size > CACHE_LIMIT) cache.delete(cache.keys().next().value!);
	return svg;
}
