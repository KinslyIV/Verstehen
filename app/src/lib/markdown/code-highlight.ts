import { plainLines, type HighlightedCode } from './code-lines';
import { LruCache } from './lru';

const tokenCache = new LruCache<string, HighlightedCode['lines']>(200);
const cacheKey = (source: string, language: string) => `${language}\0${source}`;

/** The highlight for exactly this code if it was computed before, so remounts do not flash. */
export function cachedHighlight(source: string, language: string): HighlightedCode | null {
	const lines = tokenCache.get(cacheKey(source, language));
	return lines ? { source, language, lines } : null;
}

/** Highlights with Shiki; code Shiki cannot tokenize stays uncolored and is not cached. */
export async function highlightCode(source: string, language: string): Promise<HighlightedCode> {
	try {
		const { codeTokens } = await import('./shiki.js');
		const { tokens } = await codeTokens(source, language);
		tokenCache.set(cacheKey(source, language), tokens);
		return { source, language, lines: tokens };
	} catch {
		return { source, language, lines: plainLines(source) };
	}
}
