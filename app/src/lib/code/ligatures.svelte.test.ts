import { beforeEach, expect, test, vi } from 'vitest';
import type { Terminal } from '@xterm/xterm';
import { getTerminalFontFile } from '#lib/api/client.js';
import fontDataUrl from './fixtures/verstehen-ligature-test.ttf?inline';
import { joinLigatures, loadLigatureFont } from './ligatures.js';

vi.mock('#lib/api/client.js', () => ({ getTerminalFontFile: vi.fn() }));
let ligatureRules: ((text: string) => [number, number][]) | null = null;
vi.mock('font-ligatures', async (importOriginal) => {
	const original = await importOriginal<typeof import('font-ligatures')>();
	return {
		...original,
		loadBuffer: (buffer: ArrayBuffer, options?: Parameters<typeof original.loadBuffer>[1]) =>
			ligatureRules
				? { findLigatureRanges: ligatureRules, _lookupTrees: [{}] }
				: original.loadBuffer(buffer, options)
	};
});

/** The test font is a 1.4 kB TrueType font made for this repo (AGPL-3.0) with `calt` rules for => != -> ===. */
const fontFile = (): ArrayBuffer =>
	Uint8Array.from(atob(fontDataUrl.split(',')[1]!), (char) => char.charCodeAt(0)).buffer;

/** The same font with its GSUB table renamed, so it has glyphs but no substitution rules. */
const fontFileWithoutRules = (): ArrayBuffer => {
	const bytes = new Uint8Array(fontFile());
	const tables = new DataView(bytes.buffer).getUint16(4);
	for (let record = 12; record < 12 + 16 * tables; record += 16) {
		if (String.fromCharCode(...bytes.slice(record, record + 4)) === 'GSUB') {
			bytes.set(
				[...'ZSUB'].map((char) => char.charCodeAt(0)),
				record
			);
		}
	}
	return bytes.buffer;
};

beforeEach(() => {
	ligatureRules = null;
	vi.mocked(getTerminalFontFile).mockReset();
	vi.mocked(getTerminalFontFile).mockImplementation(async () => fontFile());
});

test('the_ligature_test_font_joins_arrows_comparisons_and_triple_equals', async () => {
	const font = await loadLigatureFont('Test Mono A');
	expect(font?.findLigatureRanges('=> != -> ===')).toEqual([
		[0, 2],
		[3, 5],
		[6, 8],
		[9, 12]
	]);
	expect(font?.findLigatureRanges('a = b > c')).toEqual([]);
});

test('a_family_is_fetched_and_parsed_once_across_panes', async () => {
	const [first, second] = await Promise.all([
		loadLigatureFont('Test Mono B'),
		loadLigatureFont('Test Mono B')
	]);
	expect(first).toBe(second);
	expect(vi.mocked(getTerminalFontFile).mock.calls.filter(([, style]) => !style)).toEqual([
		['Test Mono B']
	]);
});

test('ranges_are_utf16_offsets_when_an_emoji_comes_before_the_operator', async () => {
	const font = await loadLigatureFont('Test Mono Emoji');
	expect(font?.findLigatureRanges('😀 =>')).toEqual([[3, 5]]);
});

test('real_bold_and_italic_files_are_registered_under_the_alias_and_missing_ones_are_skipped', async () => {
	vi.mocked(getTerminalFontFile).mockImplementation(async (_family, style) => {
		if (style === 'italic') return new ArrayBuffer(0);
		return fontFile();
	});
	const font = (await loadLigatureFont('Test Mono Variants'))!;
	const faces = [...document.fonts].filter((face) => face.family.includes(font.alias));
	const described = faces.map((face) => `${face.weight}/${face.style}`).sort();
	expect(described).toEqual(['bold/italic', 'bold/normal', 'normal/normal']);
});

test('a_ligature_outside_any_sample_text_is_still_joined', async () => {
	ligatureRules = (text) =>
		text.includes('<~>') ? [[text.indexOf('<~>'), text.indexOf('<~>') + 3]] : [];
	const font = await loadLigatureFont('Test Mono Rare');
	expect(font?.findLigatureRanges('x <~> y')).toEqual([[2, 5]]);
	expect(font?.findLigatureRanges('=> !=')).toEqual([]);
});

test('a_font_without_ligature_rules_gets_no_alias_no_joiner_and_no_variant_requests', async () => {
	vi.mocked(getTerminalFontFile).mockImplementation(async () => fontFileWithoutRules());
	expect(await loadLigatureFont('Plain Mono')).toBeNull();
	expect(vi.mocked(getTerminalFontFile).mock.calls).toEqual([['Plain Mono']]);
	expect([...document.fonts].some((face) => face.family.includes('Plain Mono'))).toBe(false);
});

test('a_missing_or_unparseable_font_file_gives_no_font_and_no_error', async () => {
	vi.mocked(getTerminalFontFile).mockRejectedValueOnce(new Error('404'));
	expect(await loadLigatureFont('Test Mono C')).toBeNull();
	vi.mocked(getTerminalFontFile).mockResolvedValueOnce(new Uint8Array([1, 2, 3]).buffer);
	expect(await loadLigatureFont('Test Mono D')).toBeNull();
});

test('joining_registers_a_joiner_and_undoing_removes_it', async () => {
	const font = (await loadLigatureFont('Test Mono E'))!;
	const joiners = new Map<number, (text: string) => [number, number][]>();
	const terminal = {
		rows: 5,
		registerCharacterJoiner: (joiner: (text: string) => [number, number][]) => {
			joiners.set(1, joiner);
			return 1;
		},
		deregisterCharacterJoiner: (id: number) => void joiners.delete(id),
		refresh: vi.fn()
	};
	const undo = joinLigatures(terminal as unknown as Terminal, font);
	expect(joiners.get(1)!('x => y')).toEqual([[2, 4]]);
	undo();
	expect(joiners.size).toBe(0);
	expect(terminal.refresh).toHaveBeenCalledTimes(2);
});
