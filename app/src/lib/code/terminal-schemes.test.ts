import { expect, test } from 'vitest';
import { findTerminalScheme, TERMINAL_SCHEMES } from './terminal-schemes.js';

test('every_scheme_has_full_colors_and_is_found_whatever_its_background', () => {
	for (const { name, colors } of TERMINAL_SCHEMES) {
		expect(colors.palette).toHaveLength(16);
		const values = [colors.background, colors.foreground, colors.cursor, ...colors.palette];
		expect(values.every((color) => /^#[0-9a-f]{6}$/.test(color))).toBe(true);
		expect(findTerminalScheme({ ...colors, background: '#222222' })).toBe(name);
	}
});

test('colors_that_differ_from_every_scheme_are_custom', () => {
	const { colors } = TERMINAL_SCHEMES[0]!;
	expect(findTerminalScheme({ ...colors, foreground: '#123456' })).toBeUndefined();
});
