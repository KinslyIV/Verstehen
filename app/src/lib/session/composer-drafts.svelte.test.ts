import { beforeEach, expect, test, vi } from 'vitest';
import type { Reference, UserImage } from '#lib/api/client.js';
import { emptyDraft } from '#lib/questions/question-core.js';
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

test('answers_and_thinking_round_trip_even_when_the_composer_is_empty', () => {
	const docks = {
		q1: {
			answer: {
				...emptyDraft(),
				selection: { selected: new Set([0, 2]), otherSelected: true, dontKnow: false },
				thinking: 'Because',
				other: 'Something else',
				confidenceIndex: 1
			},
			references: sampleReferences,
			images: [sampleImage]
		},
		p1: { thinking: 'Power rule', references: [], images: [] }
	};
	saveComposerDraft(sessionDraftKey('s1'), { text: '', references: [], images: [], docks });
	expect(readComposerDraft(sessionDraftKey('s1'))?.docks).toEqual(docks);
});

test('side_chat_drafts_round_trip_and_malformed_ones_are_dropped', () => {
	const side = {
		threads: { side_a: { text: 'Why?', images: [sampleImage], share: false } },
		quote: { segment: 'a', text: 'A passage' }
	};
	saveComposerDraft(sessionDraftKey('s1'), { text: '', references: [], images: [], side });
	expect(readComposerDraft(sessionDraftKey('s1'))?.side).toEqual(side);

	localStorage.setItem(
		COMPOSER_DRAFTS_STORAGE_KEY,
		JSON.stringify({ [sessionDraftKey('s1')]: { side: { threads: { a: 1 }, quote: 'x' } } })
	);
	expect(readComposerDraft(sessionDraftKey('s1'))).toBeUndefined();
});

test('a_malformed_stored_answer_falls_back_to_safe_values', () => {
	localStorage.setItem(
		COMPOSER_DRAFTS_STORAGE_KEY,
		JSON.stringify({
			[sessionDraftKey('s1')]: {
				docks: {
					q1: { answer: { selection: { selected: [1, 'x'] }, text: 'Kept', confidenceIndex: 99 } },
					q2: 'broken'
				}
			}
		})
	);
	expect(readComposerDraft(sessionDraftKey('s1'))?.docks).toEqual({
		q1: {
			answer: {
				...emptyDraft(),
				selection: { selected: new Set([1]), otherSelected: false, dontKnow: false },
				text: 'Kept'
			},
			references: [],
			images: []
		}
	});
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
