import type { ITheme } from '@xterm/xterm';
import type { Settings } from '#lib/api/client.js';
import { tokenHex } from '#lib/graph/theme-colors.js';

export type TerminalColors = NonNullable<NonNullable<Settings['terminal']>['colors']>;

const DARK_ANSI: Omit<
	ITheme,
	| 'background'
	| 'foreground'
	| 'cursor'
	| 'cursorAccent'
	| 'selectionBackground'
	| 'selectionInactiveBackground'
> = {
	black: '#1f2328',
	red: '#f7768e',
	green: '#9ece6a',
	yellow: '#e0af68',
	blue: '#7aa2f7',
	magenta: '#bb9af7',
	cyan: '#7dcfff',
	white: '#c0caf5',
	brightBlack: '#565f89',
	brightRed: '#ff899d',
	brightGreen: '#b9f27c',
	brightYellow: '#faba4a',
	brightBlue: '#8db0ff',
	brightMagenta: '#c7a9ff',
	brightCyan: '#a4daff',
	brightWhite: '#ffffff'
};

const LIGHT_ANSI: Omit<
	ITheme,
	| 'background'
	| 'foreground'
	| 'cursor'
	| 'cursorAccent'
	| 'selectionBackground'
	| 'selectionInactiveBackground'
> = {
	black: '#24292f',
	red: '#cf222e',
	green: '#1a7f37',
	yellow: '#9a6700',
	blue: '#0969da',
	magenta: '#8250df',
	cyan: '#1b7c83',
	white: '#6e7781',
	brightBlack: '#57606a',
	brightRed: '#a40e26',
	brightGreen: '#116329',
	brightYellow: '#633c01',
	brightBlue: '#0550ae',
	brightMagenta: '#6639ba',
	brightCyan: '#0e606b',
	brightWhite: '#1f2328'
};

const ANSI_NAMES = [
	'black',
	'red',
	'green',
	'yellow',
	'blue',
	'magenta',
	'cyan',
	'white',
	'brightBlack',
	'brightRed',
	'brightGreen',
	'brightYellow',
	'brightBlue',
	'brightMagenta',
	'brightCyan',
	'brightWhite'
] as const;

function customTheme(colors: TerminalColors): ITheme {
	return {
		background: colors.background,
		foreground: colors.foreground,
		cursor: colors.cursor,
		cursorAccent: colors.background,
		selectionBackground: colors.selection_background,
		selectionInactiveBackground: colors.selection_background,
		selectionForeground: colors.selection_foreground ?? undefined,
		...Object.fromEntries(ANSI_NAMES.map((name, index) => [name, colors.palette[index]]))
	};
}

/** The user's terminal colors, or else the app's CSS tokens (oklch) resolved to #rrggbb hex. */
export function readTerminalTheme(colors: TerminalColors | null = null): ITheme {
	if (colors) return customTheme(colors);
	const dark = document.documentElement.classList.contains('dark');
	const background = tokenHex('--background');
	const foreground = tokenHex('--foreground');
	const mutedForeground = tokenHex('--muted-foreground');
	const primary = tokenHex('--primary');
	return {
		background,
		foreground,
		cursor: primary,
		cursorAccent: background,
		selectionBackground: `${mutedForeground}44`,
		selectionInactiveBackground: `${mutedForeground}26`,
		...(dark ? DARK_ANSI : LIGHT_ANSI)
	};
}

/** Notify when the root theme class or inline style changes; returns a cleanup function. */
export function observeTerminalTheme(onChange: () => void): () => void {
	const observer = new MutationObserver(onChange);
	observer.observe(document.documentElement, {
		attributes: true,
		attributeFilter: ['class', 'style']
	});
	return () => observer.disconnect();
}
