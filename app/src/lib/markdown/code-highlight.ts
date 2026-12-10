import { registerCacheCleanup } from '#lib/layout/idle-cleanup.js';
import { codeToTokens, bundledLanguages } from 'shiki';
import { plainLines, type HighlightedCode } from './code-lines';
import { LruCache } from './lru';

const tokenCache = new LruCache<string, HighlightedCode['lines']>(200);

registerCacheCleanup((evictCaches) => {
	if (evictCaches) tokenCache.clear();
});
const cacheKey = (source: string, language: string) => `${language}\0${source}`;

/** The highlight for exactly this code if it was computed before, so remounts do not flash. */
export function cachedHighlight(source: string, language: string): HighlightedCode | null {
	const lines = tokenCache.get(cacheKey(source, language));
	return lines ? { source, language, lines } : null;
}

/** Highlights with Shiki; code Shiki cannot tokenize stays uncolored and is not cached. */
export async function highlightCode(source: string, language: string): Promise<HighlightedCode> {
	try {
		const { tokens } = await codeToTokens(source, {
			lang: language in bundledLanguages ? (language as keyof typeof bundledLanguages) : 'text',
			themes: { light: 'github-light', dark: 'github-dark' }
		});
		tokenCache.set(cacheKey(source, language), tokens);
		return { source, language, lines: tokens };
	} catch {
		return { source, language, lines: plainLines(source) };
	}
}
