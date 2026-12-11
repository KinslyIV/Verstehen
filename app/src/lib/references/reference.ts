import type { FileReference, LessonReference, Reference } from '#lib/api/client.js';

export const MAX_REFERENCES = 5;

export const isLessonReference = (reference: Reference): reference is LessonReference =>
	'entry_id' in reference;

export function sameReference(a: Reference, b: Reference): boolean {
	if (isLessonReference(a) || isLessonReference(b)) {
		return (
			isLessonReference(a) &&
			isLessonReference(b) &&
			a.entry_id === b.entry_id &&
			a.quote === b.quote
		);
	}
	return referenceKey(a) === referenceKey(b);
}

const referenceKey = (reference: FileReference) =>
	`${reference.path}|${reference.page ?? ''}|${reference.quote ?? ''}`;

export const quoteCount = (count: number) => `${count} ${count === 1 ? 'quote' : 'quotes'}`;
