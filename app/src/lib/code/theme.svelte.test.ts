import { afterEach, expect, test } from 'vitest';
import { readTerminalTheme, type TerminalColors } from './theme.js';

const colors: TerminalColors = {
	background: '#101010',
	foreground: '#eeeeee',
	cursor: '#ffcc00',
	selection_background: '#334455',
	palette: Array.from(
		{ length: 16 },
		(_, index) => `#${(index * 16).toString(16).padStart(2, '0')}00ff`
	)
};

afterEach(() => document.documentElement.classList.remove('dark'));

test('custom_colors_map_the_palette_to_xterms_sixteen_ansi_names_in_both_app_themes', () => {
	for (const dark of [false, true]) {
		document.documentElement.classList.toggle('dark', dark);
		const theme = readTerminalTheme(colors);
		expect(theme).toMatchObject({
			background: '#101010',
			foreground: '#eeeeee',
			cursor: '#ffcc00',
			cursorAccent: '#101010',
			selectionBackground: '#334455',
			black: colors.palette[0],
			red: colors.palette[1],
			white: colors.palette[7],
			brightBlack: colors.palette[8],
			brightWhite: colors.palette[15]
		});
	}
});

test('no_custom_colors_keep_the_app_theme_and_its_light_and_dark_ansi_palettes', () => {
	const light = readTerminalTheme(null);
	document.documentElement.classList.add('dark');
	const dark = readTerminalTheme();
	expect(light.red).toBe('#cf222e');
	expect(dark.red).toBe('#f7768e');
	expect(light.background).not.toBe('#101010');
	expect(light.cursor).toMatch(/^#[0-9a-f]{6}$/);
});
