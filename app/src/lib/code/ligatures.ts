import type { Terminal } from '@xterm/xterm';
import { getTerminalFontFile } from '#lib/api/client.js';

export type LigatureFont = {
	/** The CSS family the font file was registered under. */
	alias: string;
	findLigatureRanges: (text: string) => [number, number][];
};

const loadedFonts = new Map<string, Promise<LigatureFont | null>>();

async function fetchLigatureFont(family: string): Promise<LigatureFont | null> {
	const buffer = await getTerminalFontFile(family);
	const { loadBuffer } = await import('font-ligatures');
	const parsed = loadBuffer(buffer, { cacheSize: 100_000 });
	const alias = `Verstehen Terminal ${family}`;
	const face = new FontFace(alias, buffer);
	document.fonts.add(await face.load());
	return { alias, findLigatureRanges: (text) => parsed.findLigatureRanges(text) };
}

/** Load and parse the font file of `family` once; null when it is missing or not parseable. */
export function loadLigatureFont(family: string): Promise<LigatureFont | null> {
	let font = loadedFonts.get(family);
	if (!font) {
		font = fetchLigatureFont(family).catch(() => null);
		loadedFonts.set(family, font);
		void font.then((loaded) => {
			if (!loaded) loadedFonts.delete(family);
		});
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
