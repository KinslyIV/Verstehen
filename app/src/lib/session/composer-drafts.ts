import type { FileReference, LessonReference, Reference, UserImage } from '#lib/api/client.js';

export const COMPOSER_DRAFTS_STORAGE_KEY = 'verstehen-composer-drafts';
export const NEW_SESSION_DRAFT_KEY = 'new';
const MAX_STORED_DRAFTS = 100;

/** A composer's unsent text, quotes, and uploaded images. */
export interface ComposerDraft {
	text: string;
	references: Reference[];
	images: UserImage[];
}

interface StoredDraft {
	text: string;
	references?: Reference[];
	images?: UserImage[];
	updatedAt: number;
}

export const sessionDraftKey = (id: string) => `session:${id}`;

export const isComposerDraftEmpty = (draft: ComposerDraft): boolean =>
	!draft.text.trim() && draft.references.length === 0 && draft.images.length === 0;

/** Stable value fingerprint so untouched tabs skip redundant writes. */
export const composerDraftSignature = (draft: ComposerDraft): string =>
	isComposerDraftEmpty(draft) ? '' : JSON.stringify([draft.text, draft.references, draft.images]);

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
		localStorage.setItem(COMPOSER_DRAFTS_STORAGE_KEY, JSON.stringify(Object.fromEntries(entries)));
	} catch {
		/* Storage may be unavailable or full; the in-memory draft still works. */
	}
}

/** Reads one saved composer draft from localStorage, or undefined when empty or corrupt. */
export function readComposerDraft(key: string): ComposerDraft | undefined {
	const entry = asRecord(readDraftMap()[key]);
	if (!entry) return undefined;
	const text = typeof entry.text === 'string' ? entry.text : '';
	const references = Array.isArray(entry.references)
		? entry.references.map(parseReference).filter((item): item is Reference => item !== undefined)
		: [];
	const images = Array.isArray(entry.images)
		? entry.images.map(parseImage).filter((item): item is UserImage => item !== undefined)
		: [];
	const draft: ComposerDraft = { text, references, images };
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
		updatedAt: Date.now()
	};
	map[key] = stored;
	writeDraftMap(map);
}

/** Removes one saved composer draft from localStorage if present. */
export function deleteComposerDraft(key: string): void {
	const map = readDraftMap();
	if (!(key in map)) return;
	delete map[key];
	writeDraftMap(map);
}
