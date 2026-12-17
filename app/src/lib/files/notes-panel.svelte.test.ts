import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import NotesPanel from './notes-panel.svelte';
import { SessionNotesController } from './notes.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSessionNotes: vi.fn(),
	saveSessionNotes: vi.fn(),
	readNote: vi.fn(),
	writeNote: vi.fn(),
	saveNoteImage: vi.fn()
}));

const note = (path: string) => ({ path, name: path.split('/').at(-1)!, exists: true });

beforeEach(() => {
	vi.mocked(api.getSessionNotes).mockResolvedValue({
		notes: ['/n/a.md', '/n/b.md'].map(note),
		active_path: '/n/a.md'
	});
	vi.mocked(api.saveSessionNotes).mockImplementation(async (_id, state) => ({
		notes: state.paths.map(note),
		active_path: state.active_path
	}));
	vi.mocked(api.readNote).mockImplementation(async (path) => ({
		text: `Text of ${path}\n`,
		version: path
	}));
});

test('switching_note_tabs_closes_the_ai_popover_for_good', async () => {
	const notes = new SessionNotesController('s1');
	await render(NotesPanel, { notes, canIncludeLesson: true });
	const popover = page.getByTestId('note-ai-popover');
	const editor = page.getByTestId('note-editor');
	await expect.element(editor).toHaveTextContent('Text of /n/a.md');
	await page.getByRole('button', { name: 'AI', exact: true }).click();
	await expect.element(popover).toBeVisible();

	await page.getByRole('tab', { name: 'b.md' }).click();
	await expect.element(editor).toHaveTextContent('Text of /n/b.md');
	await expect.element(popover).not.toBeInTheDocument();
	await page.getByRole('tab', { name: 'a.md' }).click();
	await expect.element(editor).toHaveTextContent('Text of /n/a.md');
	await expect.element(popover).not.toBeInTheDocument();

	await page.getByRole('button', { name: 'AI', exact: true }).click();
	await expect.element(popover).toBeVisible();
	notes.dispose();
});

test('a_sent_drawing_shows_in_the_open_editor', async () => {
	vi.mocked(api.saveNoteImage).mockResolvedValue('a.assets/drawing.png');
	const notes = new SessionNotesController('s1');
	await render(NotesPanel, { notes, canIncludeLesson: true });
	await expect.element(page.getByTestId('note-editor')).toHaveTextContent('Text of /n/a.md');
	expect(await notes.insertImages([new File(['png'], 'drawing.png')])).toBe(true);
	await expect
		.poll(() => document.querySelector('[data-testid="note-editor"] img')?.getAttribute('src'))
		.toContain('drawing.png');
	expect(notes.active?.text).toMatch(
		/^Text of \/n\/a\.md\n\n!\[[^\]]*\]\(a\.assets\/drawing\.png\)\n$/
	);
	notes.dispose();
});
