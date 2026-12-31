import type { Terminal } from '@xterm/xterm';
import type { Font } from 'font-ligatures';
import { getTerminalFontFile, type TerminalFontStyle } from '#lib/api/client.js';
import type { BoldWeight } from './terminal-settings.svelte.js';

export type LigatureFont = {
	/** The CSS family the font file was registered under. */
	alias: string;
	findLigatureRanges: (text: string) => [number, number][];
};

const loadedFonts = new Map<string, Promise<LigatureFont | null>>();
const boldFaces = new Map<string, Promise<void>>();
const BOLD_STYLES = { 500: 'medium', 600: 'semibold', 700: 'bold' } as const;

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

/** Register the family's file for `style`; false when the family has no such file. */
async function addVariant(
	alias: string,
	family: string,
	style: TerminalFontStyle,
	descriptors: FontFaceDescriptors
): Promise<boolean> {
	try {
		const buffer = await getTerminalFontFile(family, style);
		if (!buffer.byteLength) return false;
		await addFace(alias, buffer, descriptors);
		return true;
	} catch {
		return false;
	}
}

/** Load the faces for bold text once per weight; a family without that weight uses its bold file. */
function loadBoldFaces(alias: string, family: string, weight: BoldWeight): Promise<void> {
	const key = `${weight} ${family}`;
	let faces = boldFaces.get(key);
	if (!faces) {
		const add = async (italic: '' | '-italic') => {
			const descriptors = { weight: String(weight), style: italic ? 'italic' : 'normal' };
			const found = await addVariant(alias, family, `${BOLD_STYLES[weight]}${italic}`, descriptors);
			if (!found && weight !== 700) await addVariant(alias, family, `bold${italic}`, descriptors);
		};
		faces = Promise.all([add(''), add('-italic')]).then(() => undefined);
		boldFaces.set(key, faces);
	}
	return faces;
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
	await addVariant(alias, family, 'italic', { style: 'italic' });
	return {
		alias,
		findLigatureRanges: (text) => toUtf16Ranges(text, parsed.findLigatureRanges(text))
	};
}

/** Load and parse the font file of `family` once; null when it is missing, unparseable, or has no ligature rules. */
export async function loadLigatureFont(
	family: string,
	boldWeight: BoldWeight
): Promise<LigatureFont | null> {
	let font = loadedFonts.get(family);
	if (!font) {
		font = fetchLigatureFont(family).catch(() => {
			loadedFonts.delete(family);
			return null;
		});
		loadedFonts.set(family, font);
	}
	const loaded = await font;
	if (loaded) await loadBoldFaces(loaded.alias, family, boldWeight);
	return loaded;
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
