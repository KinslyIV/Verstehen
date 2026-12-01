const CACHE_LIMIT = 100;
const cache = new Map<string, { id: string; svg: string }>();
let mermaidModule: Promise<typeof import('mermaid')> | undefined;
let queue: Promise<unknown> = Promise.resolve();

function newId(): string {
	return `verstehen-mermaid-${crypto.randomUUID()}`;
}

function fromCache(key: string): string | undefined {
	const hit = cache.get(key);
	return hit && hit.svg.replaceAll(hit.id, newId());
}

/** Renders one diagram at a time; a job whose signal aborted while queued never reaches mermaid. */
export function renderMermaid(chart: string, dark: boolean, signal?: AbortSignal): Promise<string> {
	const key = `${dark}\n${chart}`;
	const hit = fromCache(key);
	if (hit !== undefined) return Promise.resolve(hit);
	const result = queue.then(async () => {
		signal?.throwIfAborted();
		const cached = fromCache(key);
		if (cached !== undefined) return cached;
		mermaidModule ??= import('mermaid').catch((reason: unknown) => {
			mermaidModule = undefined;
			throw reason;
		});
		const { default: mermaid } = await mermaidModule;
		mermaid.initialize({
			startOnLoad: false,
			securityLevel: 'strict',
			suppressErrorRendering: true,
			fontFamily: 'ui-sans-serif, system-ui, sans-serif',
			fontSize: 16,
			theme: dark ? 'dark' : 'default'
		});
		const id = newId();
		const { svg } = await mermaid.render(id, chart);
		cache.set(key, { id, svg });
		if (cache.size > CACHE_LIMIT) cache.delete(cache.keys().next().value!);
		return svg;
	});
	queue = result.catch(() => undefined);
	return result;
}
