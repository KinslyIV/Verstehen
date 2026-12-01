import { beforeEach, expect, test, vi } from 'vitest';
import type { Terminal } from '@xterm/xterm';
import { getTerminalFontFile } from '#lib/api/client.js';
import fontDataUrl from './fixtures/verstehen-ligature-test.ttf?inline';
import { joinLigatures, loadLigatureFont } from './ligatures.js';

vi.mock('#lib/api/client.js', () => ({ getTerminalFontFile: vi.fn() }));

/** The test font is a 1.4 kB TrueType font made for this repo (AGPL-3.0) with `calt` rules for => != -> ===. */
const fontFile = (): ArrayBuffer =>
	Uint8Array.from(atob(fontDataUrl.split(',')[1]!), (char) => char.charCodeAt(0)).buffer;

beforeEach(() => {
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
	expect(getTerminalFontFile).toHaveBeenCalledExactlyOnceWith('Test Mono B');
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
