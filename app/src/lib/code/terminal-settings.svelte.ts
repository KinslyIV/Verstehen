import { getSettings, type Settings } from '#lib/api/client.js';

export const MIN_FONT_SIZE = 8;
export const MAX_FONT_SIZE = 32;
const MONOSPACE_FALLBACK =
	'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace';

/** The saved terminal appearance, shared by every open terminal and kept current by saves. */
export const terminalSettings = $state({ fontFamily: null as string | null, fontSize: 13 });

export function terminalFontStack(family: string | null): string {
	return family ? `"${family.replaceAll('"', '')}", ${MONOSPACE_FALLBACK}` : MONOSPACE_FALLBACK;
}

function apply(settings: Settings) {
	terminalSettings.fontFamily = settings.terminal?.font_family ?? null;
	terminalSettings.fontSize = settings.terminal?.font_size ?? 13;
}

let watching = false;

/** Load the saved settings once and follow later saves; safe to call from every terminal. */
export function watchTerminalSettings(): void {
	if (watching || typeof window === 'undefined') return;
	watching = true;
	window.addEventListener('verstehen:settings-changed', (event) => {
		const detail = (event as CustomEvent<Settings | undefined>).detail;
		if (detail) apply(detail);
	});
	void getSettings()
		.then(apply)
		.catch(() => {});
}
