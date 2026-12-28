import type { FileReference, LessonReference, Reference, UserImage } from '#lib/api/client.js';
import { joinQuotes, joinTexts } from './restored-input.js';
import { CONFIDENCE_STOPS, emptyDraft, type QuestionDraft } from '#lib/questions/question-core.js';

export const COMPOSER_DRAFTS_STORAGE_KEY = 'verstehen-composer-drafts';
export const NEW_SESSION_DRAFT_KEY = 'new';
const MAX_STORED_DRAFTS = 100;

/** One open question's unsent answer or one problem's unsent thinking, with its quotes and images. */
export interface DockDraft {
	answer?: QuestionDraft;
	thinking?: string;
	references: Reference[];
	images: UserImage[];
}

/** What the side chat holds unsent, by thread id, with the one passage waiting to be asked about. */
export interface SideDrafts {
	threads: Record<string, { text: string; images: UserImage[]; share?: boolean }>;
	quote?: { segment: string; text: string };
}

/** A composer's unsent text, quotes, and uploaded images. */
export interface ComposerDraft {
	text: string;
	references: Reference[];
	images: UserImage[];
	/** What the session's docks hold unsent, by question key or problem call id. */
	docks?: Record<string, DockDraft>;
	side?: SideDrafts;
}

interface StoredDraft {
	text: string;
	references?: Reference[];
	images?: UserImage[];
	docks?: Record<string, DockDraft>;
	side?: SideDrafts;
	updatedAt: number;
}

export const sessionDraftKey = (id: string) => `session:${id}`;

export const isComposerDraftEmpty = (draft: ComposerDraft): boolean =>
	!draft.text.trim() &&
	draft.references.length === 0 &&
	draft.images.length === 0 &&
	Object.keys(draft.docks ?? {}).length === 0 &&
	!draft.side;

/** JSON with each set, such as an answer's selected options, written as an array. */
const toJson = (value: unknown): string =>
	JSON.stringify(value, (_, item) => (item instanceof Set ? [...item] : item));

/** Stable value fingerprint so untouched tabs skip redundant writes. */
export const composerDraftSignature = (draft: ComposerDraft): string =>
	isComposerDraftEmpty(draft)
		? ''
		: toJson([draft.text, draft.references, draft.images, draft.docks ?? {}, draft.side]);

function asRecord(value: unknown): Record<string, unknown> | undefined {
	return typeof value === 'object' && value !== null && !Array.isArray(value)
		? (value as Record<string, unknown>)
		: undefined;
}

function parseReference(value: unknown): Reference | undefined {
	const item = asRecord(value);
	if (!item) return undefined;
	if ('entry_id' in item) {
		if (typeof item.entry_id !== 'string' || typeof item.quote !== 'string') return undefined;
		const ref: LessonReference = { entry_id: item.entry_id, quote: item.quote };
		return ref;
	}
	if (typeof item.path !== 'string' || typeof item.name !== 'string') return undefined;
	if (item.page !== undefined && item.page !== null && typeof item.page !== 'number')
		return undefined;
	if (item.quote !== undefined && item.quote !== null && typeof item.quote !== 'string')
		return undefined;
	const ref: FileReference = {
		path: item.path,
		name: item.name,
		...(item.page !== undefined ? { page: item.page } : {}),
		...(item.quote !== undefined ? { quote: item.quote } : {})
	};
	return ref;
}

function parseImage(value: unknown): UserImage | undefined {
	const item = asRecord(value);
	if (
		!item ||
		typeof item.sha256 !== 'string' ||
		(item.extension !== 'png' && item.extension !== 'jpeg') ||
		typeof item.width !== 'number' ||
		typeof item.height !== 'number'
	)
		return undefined;
	return {
		sha256: item.sha256,
		extension: item.extension,
		width: item.width,
		height: item.height
	};
}

const parseItems = <T>(value: unknown, parse: (item: unknown) => T | undefined): T[] =>
	(Array.isArray(value) ? value : []).flatMap((item) => parse(item) ?? []);

const asText = (value: unknown): string => (typeof value === 'string' ? value : '');

function parseAnswer(value: unknown): QuestionDraft | undefined {
	const item = asRecord(value);
	const selection = asRecord(item?.selection);
	if (!item || !selection) return undefined;
	const confidence = CONFIDENCE_STOPS.findIndex((_, index) => index === item.confidenceIndex);
	return {
		selection: {
			selected: new Set(
				parseItems(selection.selected, (index) =>
					Number.isInteger(index) ? (index as number) : undefined
				)
			),
			otherSelected: selection.otherSelected === true,
			dontKnow: selection.dontKnow === true
		},
		thinking: asText(item.thinking),
		readingThinking: asText(item.readingThinking),
		other: asText(item.other),
		text: asText(item.text),
		confidenceIndex: confidence < 0 ? emptyDraft().confidenceIndex : confidence
	};
}

function parseDocks(value: unknown): Record<string, DockDraft> | undefined {
	const docks: Record<string, DockDraft> = {};
	for (const [owner, stored] of Object.entries(asRecord(value) ?? {})) {
		const item = asRecord(stored);
		if (!item) continue;
		const answer = parseAnswer(item.answer);
		docks[owner] = {
			...(answer && { answer }),
			...(typeof item.thinking === 'string' && { thinking: item.thinking }),
			references: parseItems(item.references, parseReference),
			images: parseItems(item.images, parseImage)
		};
	}
	return Object.keys(docks).length ? docks : undefined;
}

function parseSide(value: unknown): SideDrafts | undefined {
	const item = asRecord(value);
	const threads: SideDrafts['threads'] = {};
	for (const [id, stored] of Object.entries(asRecord(item?.threads) ?? {})) {
		const thread = asRecord(stored);
		if (!thread) continue;
		threads[id] = {
			text: asText(thread.text),
			images: parseItems(thread.images, parseImage),
			...(typeof thread.share === 'boolean' && { share: thread.share })
		};
	}
	const quote = asRecord(item?.quote);
	const waiting =
		typeof quote?.segment === 'string' && typeof quote.text === 'string'
			? { segment: quote.segment, text: quote.text }
			: undefined;
	if (!waiting && !Object.keys(threads).length) return undefined;
	return { threads, ...(waiting && { quote: waiting }) };
}

function readDraftMap(): Record<string, unknown> {
	try {
		const raw = localStorage.getItem(COMPOSER_DRAFTS_STORAGE_KEY);
		if (!raw) return {};
		return asRecord(JSON.parse(raw)) ?? {};
	} catch {
		return {};
	}
}

function writeDraftMap(map: Record<string, unknown>): void {
	try {
		const entries = Object.entries(map);
		if (entries.length === 0) {
			localStorage.removeItem(COMPOSER_DRAFTS_STORAGE_KEY);
			return;
		}
		if (entries.length > MAX_STORED_DRAFTS) {
			entries.sort(([, a], [, b]) => {
				const timeA =
					typeof asRecord(a)?.updatedAt === 'number' ? (asRecord(a)!.updatedAt as number) : 0;
				const timeB =
					typeof asRecord(b)?.updatedAt === 'number' ? (asRecord(b)!.updatedAt as number) : 0;
				return timeB - timeA;
			});
			entries.length = MAX_STORED_DRAFTS;
		}
		localStorage.setItem(COMPOSER_DRAFTS_STORAGE_KEY, toJson(Object.fromEntries(entries)));
	} catch {
		/* Storage may be unavailable or full; the in-memory draft still works. */
	}
}

/** Reads one saved composer draft from localStorage, or undefined when empty or corrupt. */
export function readComposerDraft(key: string): ComposerDraft | undefined {
	const entry = asRecord(readDraftMap()[key]);
	if (!entry) return undefined;
	const docks = parseDocks(entry.docks);
	const side = parseSide(entry.side);
	const draft: ComposerDraft = {
		text: asText(entry.text),
		references: parseItems(entry.references, parseReference),
		images: parseItems(entry.images, parseImage),
		...(docks && { docks }),
		...(side && { side })
	};
	return isComposerDraftEmpty(draft) ? undefined : draft;
}

/** Saves a composer draft to localStorage, or removes its entry when empty. */
export function saveComposerDraft(key: string, draft: ComposerDraft): void {
	if (isComposerDraftEmpty(draft)) {
		deleteComposerDraft(key);
		return;
	}
	const map = readDraftMap();
	const stored: StoredDraft = {
		text: draft.text,
		...(draft.references.length ? { references: draft.references } : {}),
		...(draft.images.length ? { images: draft.images } : {}),
		...(draft.docks ? { docks: draft.docks } : {}),
		...(draft.side ? { side: draft.side } : {}),
		updatedAt: Date.now()
	};
	map[key] = stored;
	writeDraftMap(map);
}

/** Adds work whose send failed after its lesson was left to what is saved there now. */
export function returnToDraft(key: string, unsent: Partial<ComposerDraft>): void {
	const saved = readComposerDraft(key);
	const quote = saved?.side?.quote ?? unsent.side?.quote;
	const threads = { ...saved?.side?.threads };
	for (const [id, thread] of Object.entries(unsent.side?.threads ?? {})) {
		const known = threads[id];
		threads[id] = {
			...thread,
			text: joinTexts(thread.text, known?.text ?? ''),
			images: [...thread.images, ...(known?.images ?? [])]
		};
	}
	const side = (saved?.side || unsent.side) && {
		threads,
		...(quote && { quote })
	};
	saveComposerDraft(key, {
		text: joinTexts(unsent.text ?? '', saved?.text ?? ''),
		references: joinQuotes(unsent.references ?? [], saved?.references ?? []),
		images: [...(unsent.images ?? []), ...(saved?.images ?? [])],
		docks: { ...saved?.docks, ...unsent.docks },
		...(side && { side })
	});
}

/** Removes one saved composer draft from localStorage if present. */
export function deleteComposerDraft(key: string): void {
	const map = readDraftMap();
	if (!(key in map)) return;
	delete map[key];
	writeDraftMap(map);
}
