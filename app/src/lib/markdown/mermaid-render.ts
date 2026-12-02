const CACHE_LIMIT = 100;
const cache = new Map<string, { idPrefix: string; svg: string }>();

function newIdPrefix(): string {
	return `verstehen-mermaid-${crypto.randomUUID()}`;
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
		images: false
	});
	cache.set(chart, { idPrefix, svg });
	if (cache.size > CACHE_LIMIT) cache.delete(cache.keys().next().value!);
	return svg;
}
