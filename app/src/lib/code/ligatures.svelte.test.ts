import { afterEach, expect, test, vi } from 'vitest';
import { getTerminalFontFile } from '#lib/api/client.js';
import fontData from './fixtures/verstehen-ligature-test.ttf?inline';
import { loadLigatureFont } from './ligatures.js';

vi.mock('#lib/api/client.js', () => ({ getTerminalFontFile: vi.fn() }));

afterEach(() => vi.mocked(getTerminalFontFile).mockReset());

function serveStyles(...styles: string[]) {
	const binary = atob(fontData.split(',')[1]!);
	const file = Uint8Array.from(binary, (char) => char.charCodeAt(0)).buffer;
	vi.mocked(getTerminalFontFile).mockImplementation(async (_family, style = 'regular') =>
		styles.includes(style) ? file.slice(0) : new ArrayBuffer(0)
	);
	return () => vi.mocked(getTerminalFontFile).mock.calls.map(([, style]) => style ?? 'regular');
}

function weights(alias: string) {
	return [...document.fonts]
		.filter((face) => face.family.replaceAll('"', '') === alias)
		.map((face) => face.weight)
		.sort();
}

test('only_the_chosen_bold_weight_is_loaded_and_each_weight_once', async () => {
	const requested = serveStyles('regular', 'semibold', 'bold');
	const font = await loadLigatureFont('Alpha', 600);
	expect(font).not.toBeNull();
	expect(requested()).not.toContain('bold');
	expect(weights(font!.alias)).toEqual(['600', 'normal']);
	await loadLigatureFont('Alpha', 700);
	await loadLigatureFont('Alpha', 600);
	expect(requested().filter((style) => style === 'semibold')).toHaveLength(1);
	expect(weights(font!.alias)).toEqual(['600', '700', 'normal']);
});

test('a_family_without_the_chosen_weight_uses_its_bold_file', async () => {
	const requested = serveStyles('regular', 'bold');
	const font = await loadLigatureFont('Beta', 600);
	expect(requested()).toContain('bold');
	expect(weights(font!.alias)).toContain('600');
});
