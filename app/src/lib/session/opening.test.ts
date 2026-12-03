import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Entry } from '#lib/api/client.js';
import { awaitsOpening, clearOpeningNotice, readOpening, stashOpening } from './opening.js';

const marker = (marker_type: string) => ({ kind: 'marker', marker_type, content: '' }) as Entry;

describe('session opening', () => {
	it('awaits the opening message when empty or holding only the graph-context marker', () => {
		expect(awaitsOpening([])).toBe(true);
		expect(awaitsOpening([marker('graph-context')])).toBe(true);
	});

	it('has begun once anything else is in the session', () => {
		expect(awaitsOpening([marker('graph-context'), { kind: 'user', text: 'hi' } as Entry])).toBe(
			false
		);
		expect(awaitsOpening([marker('compaction')])).toBe(false);
	});
});

describe('stashed opening images', () => {
	const image = { sha256: 'a'.repeat(64), extension: 'png' as const, width: 4, height: 3 };

	beforeEach(() => {
		const stored = new Map<string, string>();
		vi.stubGlobal('sessionStorage', {
			getItem: (key: string) => stored.get(key) ?? null,
			setItem: (key: string, value: string) => stored.set(key, value)
		});
	});

	it('round-trips the uploaded images and keeps them when the notice is cleared', () => {
		stashOpening('s_images', '', false, 'Folder gone.', [image]);
		expect(readOpening('s_images')).toEqual({
			text: '',
			attempted: false,
			notice: 'Folder gone.',
			images: [image]
		});
		clearOpeningNotice('s_images');
		expect(readOpening('s_images')).toEqual({ text: '', attempted: false, images: [image] });
	});

	it('omits images when there are none', () => {
		stashOpening('s_text', 'Hello');
		expect(readOpening('s_text')).toEqual({ text: 'Hello', attempted: false });
	});
});
