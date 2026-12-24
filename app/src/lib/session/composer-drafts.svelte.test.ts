import { beforeEach, expect, test, vi } from 'vitest';
import type { Reference, UserImage } from '#lib/api/client.js';
import {
	COMPOSER_DRAFTS_STORAGE_KEY,
	NEW_SESSION_DRAFT_KEY,
	deleteComposerDraft,
	readComposerDraft,
	saveComposerDraft,
	sessionDraftKey
} from './composer-drafts.js';

const sampleImage: UserImage = {
	sha256: 'abc123',
	extension: 'png',
	width: 640,
	height: 480
};

const sampleReferences: Reference[] = [
	{ path: '/notes/calc.md', name: 'calc.md', page: 2, quote: 'chain rule' },
	{ path: '/notes/book.pdf', name: 'book.pdf', page: 5, quote: null },
	{ path: '/notes/plain.md', name: 'plain.md', page: null, quote: null },
	{ entry_id: 'e1', quote: 'slope of a tangent' }
];

beforeEach(() => {
	localStorage.removeItem(COMPOSER_DRAFTS_STORAGE_KEY);
});

test('saves_and_reads_text_references_and_images_per_key', () => {
	saveComposerDraft(sessionDraftKey('s1'), {
		text: 'Explain **eigenvectors**',
		references: sampleReferences,
		images: [sampleImage]
	});
	saveComposerDraft(NEW_SESSION_DRAFT_KEY, {
		text: 'New topic draft',
		references: [],
		images: []
	});

	expect(readComposerDraft(sessionDraftKey('s1'))).toEqual({
		text: 'Explain **eigenvectors**',
		references: sampleReferences,
		images: [sampleImage]
	});
	expect(readComposerDraft(NEW_SESSION_DRAFT_KEY)).toEqual({
		text: 'New topic draft',
		references: [],
		images: []
	});
	expect(readComposerDraft(sessionDraftKey('s2'))).toBeUndefined();
});

test('saving_empty_or_whitespace_only_draft_removes_entry_and_clears_empty_storage', () => {
	saveComposerDraft(sessionDraftKey('s1'), {
		text: 'Hello',
		references: [],
		images: []
	});
	expect(localStorage.getItem(COMPOSER_DRAFTS_STORAGE_KEY)).not.toBeNull();

	saveComposerDraft(sessionDraftKey('s1'), {
		text: '   \n\t  ',
		references: [],
		images: []
	});
	expect(readComposerDraft(sessionDraftKey('s1'))).toBeUndefined();
	expect(localStorage.getItem(COMPOSER_DRAFTS_STORAGE_KEY)).toBeNull();
});

test('ignores_corrupt_storage_and_malformed_items', () => {
	localStorage.setItem(COMPOSER_DRAFTS_STORAGE_KEY, '{not json');
	expect(readComposerDraft(sessionDraftKey('s1'))).toBeUndefined();

	localStorage.setItem(
		COMPOSER_DRAFTS_STORAGE_KEY,
		JSON.stringify({
			[sessionDraftKey('s1')]: {
				text: 'Keep me',
				references: [
					{ entry_id: 'e1', quote: 'valid lesson quote' },
					{ entry_id: 123, quote: 'bad' },
					{ path: '/a.md' }
				],
				images: [sampleImage, { sha256: 'bad', extension: 'gif', width: 10, height: 10 }]
			}
		})
	);
	expect(readComposerDraft(sessionDraftKey('s1'))).toEqual({
		text: 'Keep me',
		references: [{ entry_id: 'e1', quote: 'valid lesson quote' }],
		images: [sampleImage]
	});
});

test('prunes_oldest_entries_past_the_storage_cap', () => {
	let now = 1000;
	const spy = vi.spyOn(Date, 'now').mockImplementation(() => ++now);
	try {
		for (let i = 0; i < 105; i++) {
			saveComposerDraft(sessionDraftKey(`s${i}`), {
				text: `Draft ${i}`,
				references: [],
				images: []
			});
		}
		expect(readComposerDraft(sessionDraftKey('s0'))).toBeUndefined();
		expect(readComposerDraft(sessionDraftKey('s4'))).toBeUndefined();
		expect(readComposerDraft(sessionDraftKey('s5'))?.text).toBe('Draft 5');
		expect(readComposerDraft(sessionDraftKey('s104'))?.text).toBe('Draft 104');
	} finally {
		spy.mockRestore();
	}
});

test('delete_removes_only_the_target_key', () => {
	saveComposerDraft(sessionDraftKey('s1'), { text: 'One', references: [], images: [] });
	saveComposerDraft(sessionDraftKey('s2'), { text: 'Two', references: [], images: [] });

	deleteComposerDraft(sessionDraftKey('s1'));
	expect(readComposerDraft(sessionDraftKey('s1'))).toBeUndefined();
	expect(readComposerDraft(sessionDraftKey('s2'))?.text).toBe('Two');
});
