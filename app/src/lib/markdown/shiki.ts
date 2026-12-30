import {
	createBundledHighlighter,
	createSingletonShorthands,
	guessEmbeddedLanguages
} from 'shiki/core';
import { createJavaScriptRegexEngine } from 'shiki/engine/javascript';
import { bundledLanguages } from 'shiki/langs';
import { bundledThemes } from 'shiki/themes';

/** Shiki on its JavaScript regex engine: the desktop's CSP refuses WebAssembly. */
const { codeToTokens } = createSingletonShorthands(
	createBundledHighlighter({
		langs: bundledLanguages,
		themes: bundledThemes,
		engine: () => createJavaScriptRegexEngine({ forgiving: true })
	}),
	{ guessEmbeddedLanguages }
);

/** Colors for both themes; a language Shiki does not bundle stays plain text. */
export function codeTokens(source: string, language: string) {
	return codeToTokens(source, {
		lang: language in bundledLanguages ? (language as keyof typeof bundledLanguages) : 'text',
		themes: { light: 'github-light', dark: 'github-dark' }
	});
}
