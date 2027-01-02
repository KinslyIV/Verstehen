import { getSettings, type Settings } from '#lib/api/client.js';
import type { TerminalColors } from './theme.js';

export type BoldWeight = NonNullable<Settings['terminal']>['bold_weight'];

export const MIN_FONT_SIZE = 8;
export const MAX_FONT_SIZE = 32;
export const MIN_SCROLLBACK_LINES = 1_000;
export const MAX_SCROLLBACK_LINES = 50_000;
const MONOSPACE_FALLBACK =
	'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace';

/** The saved terminal appearance, shared by every open terminal and kept current by saves. */
export const terminalSettings = $state({
	fontFamily: null as string | null,
	fontSize: 13,
	boldWeight: 700 as BoldWeight,
	brightBold: true,
	ligatures: false,
	gpuRendering: false,
	scrollbackLines: 10_000,
	screenReader: false,
	colors: null as TerminalColors | null
});

/** The CSS font stack; `ligatureAlias` is the loaded font file of `family`, tried first. */
export function terminalFontStack(
	family: string | null,
	ligatureAlias: string | null = null
): string {
	const names = [ligatureAlias, family].filter((name) => name !== null);
	const quoted = names.map((name) => `"${name.replaceAll('"', '')}"`);
	return [...quoted, MONOSPACE_FALLBACK].join(', ');
}

function apply(settings: Settings) {
	terminalSettings.fontFamily = settings.terminal?.font_family ?? null;
	terminalSettings.fontSize = settings.terminal?.font_size ?? 13;
	terminalSettings.boldWeight = settings.terminal?.bold_weight ?? 700;
	terminalSettings.brightBold = settings.terminal?.bright_bold ?? true;
	terminalSettings.ligatures = settings.terminal?.ligatures ?? false;
	terminalSettings.gpuRendering = settings.terminal?.gpu_rendering ?? false;
	terminalSettings.scrollbackLines = settings.terminal?.scrollback_lines ?? 10_000;
	terminalSettings.screenReader = settings.terminal?.screen_reader ?? false;
	terminalSettings.colors = settings.terminal?.colors ?? null;
}

let watching = false;
let loaded = false;
const whenLoaded: (() => void)[] = [];

/** Run `callback` once the saved settings have been read, or could not be. */
export function onTerminalSettingsLoaded(callback: () => void): void {
	if (loaded) callback();
	else whenLoaded.push(callback);
}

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
		.catch(() => {})
		.then(() => {
			loaded = true;
			for (const callback of whenLoaded.splice(0)) callback();
		});
}
