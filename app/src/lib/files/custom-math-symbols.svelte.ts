import { getSettings, type Settings } from '#lib/api/client.js';
import type { MathSymbol } from './math-symbols.js';

/** Custom Notes math symbols from Settings, kept current by saves and Chat proposals. */
export const customMathSymbols = $state({
	items: [] as MathSymbol[]
});

function apply(settings: Settings) {
	customMathSymbols.items = (settings.math_symbols ?? []).map((symbol) => ({
		name: symbol.name,
		latex: symbol.latex,
		aliases: [...(symbol.aliases ?? [])]
	}));
}

let watching = false;

/** Load saved custom symbols and follow later settings changes. */
export function watchCustomMathSymbols(): void {
	if (typeof window === 'undefined') return;
	if (!watching) {
		watching = true;
		window.addEventListener('verstehen:settings-changed', (event) => {
			const detail = (event as CustomEvent<Settings | undefined>).detail;
			if (detail) apply(detail);
		});
	}
	void getSettings()
		.then(apply)
		.catch(() => {});
}
