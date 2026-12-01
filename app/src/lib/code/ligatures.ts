import type { Terminal } from '@xterm/xterm';
import type { Font } from 'font-ligatures';
import { getTerminalFontFile } from '#lib/api/client.js';

export type LigatureFont = {
	/** The CSS family the font file was registered under. */
	alias: string;
	findLigatureRanges: (text: string) => [number, number][];
};

const loadedFonts = new Map<string, Promise<LigatureFont | null>>();
const VARIANTS = [
	{ style: 'bold', descriptors: { weight: 'bold' } },
	{ style: 'italic', descriptors: { style: 'italic' } },
	{ style: 'bold-italic', descriptors: { weight: 'bold', style: 'italic' } }
] as const;

/** font-ligatures counts code points; xterm's joiner counts UTF-16 units. */
function toUtf16Ranges(text: string, ranges: [number, number][]): [number, number][] {
	if (ranges.length === 0) return ranges;
	const offsets: number[] = [];
	let offset = 0;
	for (const char of text) {
		offsets.push(offset);
		offset += char.length;
	}
	offsets.push(offset);
	return ranges.map(([from, to]) => [offsets[from] ?? offset, offsets[to] ?? offset]);
}

async function addFace(alias: string, buffer: ArrayBuffer, descriptors: FontFaceDescriptors) {
	document.fonts.add(await new FontFace(alias, buffer, descriptors).load());
}

/** font-ligatures builds lookup trees from the font's `calt` rules and has none for other fonts. */
function hasLigatureRules(parsed: Font): boolean {
	return ((parsed as unknown as { _lookupTrees?: unknown[] })._lookupTrees?.length ?? 0) > 0;
}

async function fetchLigatureFont(family: string): Promise<LigatureFont | null> {
	const buffer = await getTerminalFontFile(family);
	const { loadBuffer } = await import('font-ligatures');
	const parsed = loadBuffer(buffer, { cacheSize: 100_000 });
	if (!hasLigatureRules(parsed)) return null;
	const alias = `Verstehen Terminal ${family}`;
	await addFace(alias, buffer, {});
	await Promise.all(
		VARIANTS.map(async ({ style, descriptors }) => {
			const variant = await getTerminalFontFile(family, style).catch(() => null);
			if (variant?.byteLength) await addFace(alias, variant, descriptors).catch(() => undefined);
		})
	);
	return {
		alias,
		findLigatureRanges: (text) => toUtf16Ranges(text, parsed.findLigatureRanges(text))
	};
}

/** Load and parse the font file of `family` once; null when it is missing, unparseable, or has no ligature rules. */
export function loadLigatureFont(family: string): Promise<LigatureFont | null> {
	let font = loadedFonts.get(family);
	if (!font) {
		font = fetchLigatureFont(family).catch(() => {
			loadedFonts.delete(family);
			return null;
		});
		loadedFonts.set(family, font);
	}
	return font;
}

/** Make `terminal` join the ligatures of `font`; the returned function undoes it. */
export function joinLigatures(terminal: Terminal, font: LigatureFont): () => void {
	const joinerId = terminal.registerCharacterJoiner((text) =>
		font.findLigatureRanges(text).map(([from, to]) => [from, to])
	);
	terminal.refresh(0, terminal.rows - 1);
	return () => {
		terminal.deregisterCharacterJoiner(joinerId);
		terminal.refresh(0, terminal.rows - 1);
	};
}
