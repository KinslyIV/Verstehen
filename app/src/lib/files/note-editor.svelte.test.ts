import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page, userEvent } from 'vitest/browser';
import type { NoteSelection } from './note-edits.js';
import NoteEditor from './note-editor.svelte';

test('mermaid_code_blocks_render_svg_previews_alongside_latex_blocks', async () => {
	const markdown = [
		'```mermaid',
		'graph LR',
		'  A[Input] --> B[Output]',
		'```',
		'',
		'$$',
		'E = mc^2',
		'$$',
		''
	].join('\n');

	render(NoteEditor, {
		path: '/tmp/diagram.md',
		text: markdown,
		onchange: vi.fn(),
		onerror: vi.fn(),
		onmathpicker: vi.fn(),
		onai: vi.fn()
	});

	await expect
		.poll(() => document.querySelector('[data-testid="note-mermaid"] svg')?.textContent, {
			timeout: 15000
		})
		.toContain('Input');
	await expect
		.poll(() => document.querySelector('[data-testid="note-editor"] .katex')?.textContent, {
			timeout: 15000
		})
		.toContain('mc2');

	const mermaidBlock = document
		.querySelector('[data-testid="note-mermaid"]')!
		.closest<HTMLElement>('.milkdown-code-block')!;
	const latexBlock = document
		.querySelector('[data-testid="note-editor"] .katex')!
		.closest<HTMLElement>('.milkdown-code-block')!;
	const sourceHidden = (block: HTMLElement) =>
		block.querySelector('.codemirror-host')?.classList.contains('hidden');
	await expect.poll(() => sourceHidden(mermaidBlock)).toBe(true);
	await expect.poll(() => sourceHidden(latexBlock)).toBe(true);
});

test('editing_a_saved_preview_shows_source_and_folds_back_when_leaving_it', async () => {
	const onchange = vi.fn();
	render(NoteEditor, {
		path: '/tmp/math.md',
		text: 'Intro\n\n$$\nE = mc^2\n$$\n\nOutro\n',
		onchange,
		onerror: vi.fn(),
		onmathpicker: vi.fn(),
		onai: vi.fn()
	});
	await expect
		.poll(() => document.querySelector('[data-testid="note-editor"] .katex-display'))
		.toBeTruthy();
	const block = document
		.querySelector('[data-testid="note-editor"] .katex-display')!
		.closest<HTMLElement>('.milkdown-code-block')!;
	const host = () => block.querySelector('.codemirror-host')!;
	await expect.poll(() => host().classList.contains('hidden')).toBe(true);
	const edit = block.querySelector<HTMLButtonElement>('.preview-toggle-button')!;
	await userEvent.click(edit);
	await expect.poll(() => host().classList.contains('hidden')).toBe(false);
	await userEvent.click(block.querySelector<HTMLElement>('.cm-content')!);
	await userEvent.keyboard('{End}+1');
	await expect.poll(() => onchange.mock.lastCall?.[0]).toContain('mc^2+1');
	await expect.poll(() => block.querySelector('.preview')?.textContent).toContain('+1');
	await userEvent.click(page.getByText('Outro'));
	await expect.poll(() => host().classList.contains('hidden')).toBe(true);
	expect(onchange.mock.lastCall?.[0]).toContain('mc^2+1');
});

test('invalid_mermaid_stays_editable_and_folds_after_correction', async () => {
	render(NoteEditor, {
		path: '/tmp/broken.md',
		text: '```mermaid\nnot a valid diagram\n```\n\nOutro\n',
		onchange: vi.fn(),
		onerror: vi.fn(),
		onmathpicker: vi.fn(),
		onai: vi.fn()
	});

	await expect.element(page.getByTestId('note-mermaid-error')).toBeVisible();
	const brokenBlock = document
		.querySelector('[data-testid="note-mermaid-error"]')!
		.closest<HTMLElement>('.milkdown-code-block')!;
	expect(brokenBlock.querySelector('.codemirror-host')?.classList.contains('hidden')).toBe(false);
	await userEvent.click(brokenBlock.querySelector<HTMLElement>('.cm-content')!);
	await userEvent.keyboard('{Home}{Shift>}{End}{/Shift}graph LR; A-->B');
	await expect.element(page.getByTestId('note-mermaid')).toBeVisible();
	const host = brokenBlock.querySelector('.codemirror-host')!;
	expect(host.classList.contains('hidden')).toBe(false);
	await userEvent.click(page.getByText('Outro'));
	await expect.poll(() => host.classList.contains('hidden')).toBe(true);
});

interface EditorHandle {
	captureSelection(): NoteSelection | undefined;
	applyEdit(target: NoteSelection, text: string): boolean;
	insertImage(src: string): boolean;
}

/** Renders a note and waits until its editor can capture a selection. */
async function openNote(text: string) {
	const onchange = vi.fn<(markdown: string) => void>();
	const onai = vi.fn();
	const { component } = await render(NoteEditor, {
		path: '/tmp/note.md',
		text,
		onchange,
		onerror: vi.fn(),
		onmathpicker: vi.fn(),
		onai
	});
	const editor = component as unknown as EditorHandle;
	await expect.poll(() => editor.captureSelection()).toBeDefined();
	return { editor, onchange, onai, markdown: () => onchange.mock.lastCall?.[0] };
}

const prose = () =>
	document.querySelector<HTMLElement>('[data-testid="note-editor"] .ProseMirror')!;

/** The text node holding `text` and the offset where it starts. */
function locate(text: string): [globalThis.Node, number] {
	const walker = document.createTreeWalker(prose(), NodeFilter.SHOW_TEXT);
	for (let node = walker.nextNode(); node; node = walker.nextNode()) {
		const offset = node.textContent!.indexOf(text);
		if (offset !== -1) return [node, offset];
	}
	throw new Error(`"${text}" is not in the note`);
}

/** Selects from the start of `first` to the end of `last`, as a mouse drag would. */
async function select(editor: EditorHandle, first: string, last = first) {
	const [startNode, start] = locate(first);
	const [endNode, end] = locate(last);
	prose().focus();
	getSelection()!.setBaseAndExtent(startNode, start, endNode, end + last.length);
	await expect.poll(() => editor.captureSelection()?.selection).toContain(last.slice(-3));
	return editor.captureSelection()!;
}

async function placeCursor(editor: EditorHandle, after: string) {
	const [node, offset] = locate(after);
	prose().focus();
	getSelection()!.collapse(node, offset + after.length);
	await expect.poll(() => editor.captureSelection()?.before.endsWith(after)).toBe(true);
	return editor.captureSelection()!;
}

test('a_selection_is_captured_as_markdown_with_the_note_around_it', async () => {
	const { editor } = await openNote('# Title\n\nOne **bold** $x^2$ word.\n\nLast.\n');
	const target = await select(editor, 'One ', ' word');
	expect(target.selection).toBe('One **bold** $x^2$ word');
	expect(target.before).toBe('# Title\n\n');
	expect(target.after).toBe('.\n\nLast.\n');
	expect(target.inCode).toBe(false);
});

test('a_one_paragraph_result_replaces_a_selection_inline_and_undoes_in_one_step', async () => {
	const { editor, markdown } = await openNote('Keep the old words here.\n');
	const target = await select(editor, 'old words');
	expect(editor.applyEdit(target, 'new **bold** $a^2$ \\(b\\)\n')).toBe(true);
	await expect.poll(markdown).toBe('Keep the new **bold** $a^2$ $b$ here.\n');
	await userEvent.keyboard('{Control>}z{/Control}');
	await expect.poll(markdown).toBe('Keep the old words here.\n');
});

test('spaces_at_the_edges_of_a_replaced_selection_are_kept', async () => {
	const { editor, markdown } = await openNote('one two three\n');
	const target = await select(editor, ' two ');
	expect(target.selection).toBe(' two ');
	editor.applyEdit(target, '2');
	await expect.poll(markdown).toBe('one 2 three\n');
});

test('a_result_with_blocks_replaces_the_whole_selected_paragraphs', async () => {
	const { editor, markdown } = await openNote('First.\n\nSecond.\n\nThird.\n\nFourth.\n');
	const target = await select(editor, 'Second.', 'Third.');
	expect(target.selection).toBe('Second.\n\nThird.');
	editor.applyEdit(target, '## Heading\n\n$$\ne = mc^2\n$$\n\nText.');
	await expect
		.poll(markdown)
		.toBe('First.\n\n## Heading\n\n$$\ne = mc^2\n$$\n\nText.\n\nFourth.\n');
});

test('text_is_inserted_at_an_empty_cursor_inline_or_as_blocks', async () => {
	const { editor, markdown } = await openNote('Start\n\nEnd\n');
	const inline = await placeCursor(editor, 'Start');
	expect(inline).toMatchObject({ selection: '', after: '\n\nEnd\n' });
	editor.applyEdit(inline, ' and more.');
	await expect.poll(markdown).toBe('Start and more.\n\nEnd\n');
	const blocks = await placeCursor(editor, 'and more.');
	editor.applyEdit(blocks, '- a\n- b');
	await expect.poll(markdown).toMatch(/^Start and more\.\n\n[-*] a\n[-*] b\n\nEnd\n$/);
});

test('blocks_fill_an_empty_note_without_leaving_an_empty_paragraph', async () => {
	const { editor, markdown } = await openNote('');
	editor.applyEdit(editor.captureSelection()!, '# Plan\n\nText.');
	await expect.poll(markdown).toBe('# Plan\n\nText.\n');
});

const LIST = '- one\n- two\n- three\n- four\n';
const TABLE = '| A | B |\n| - | - |\n| one | two |\n\nAfter\n';

test.each([
	['list_items_replace_items', LIST, ['wo', 'thr'], '- 2\n- 3', '- one\n- 2\n- 3\n- four\n'],
	['prose_splits_a_list', LIST, ['two', 'three'], 'Prose.', '- one\n\nProse.\n\n- four\n'],
	['a_whole_list_changes_type', LIST, ['one', 'four'], '1. a\n2. b', '1. a\n2. b\n'],
	[
		'one_item_becomes_two',
		LIST,
		['two', 'two'],
		'- 2\n- 2b',
		'- one\n- 2\n- 2b\n- three\n- four\n'
	],
	['a_cell_stays_one_line', TABLE, ['one', 'one'], 'x\n\ny', /\| x y +\| two \|\n\nAfter\n$/],
	[
		'cells_cover_the_table',
		TABLE,
		['one', 'two'],
		'| A | B |\n| - | - |\n| 1 | 2 |',
		'| A | B |\n| - | - |\n| 1 | 2 |\n\nAfter\n'
	],
	[
		'blocks_split_a_paragraph',
		'Hello big world\n',
		['big', 'big'],
		'# a',
		'Hello\n\n# a\n\nworld\n'
	],
	[
		'partly_selected_paragraphs_are_replaced_whole',
		'## Head\n\ntext more\n\nend\n',
		['ead', 'text'],
		'One.',
		'One.\n\nend\n'
	]
])('structure: %s', async (_name, note, [first, last], reply, expected) => {
	const { editor, markdown } = await openNote(note);
	expect(editor.applyEdit(await select(editor, first, last), reply)).toBe(true);
	await expect.poll(markdown).toMatch(expected);
});

test('list_items_written_at_a_list_cursor_join_the_list', async () => {
	const { editor, markdown } = await openNote(LIST);
	editor.applyEdit(await placeCursor(editor, 'four'), '- five\n- six');
	await expect.poll(markdown).toBe(`${LIST}- five\n- six\n`);
});

test('edits_in_a_code_block_stay_raw', async () => {
	const { editor, markdown } = await openNote('```python\nx = 1\n```\n');
	await expect.poll(() => document.querySelector('.cm-content')?.textContent).toContain('x = 1');
	await userEvent.click(document.querySelector<HTMLElement>('.cm-line')!);
	await userEvent.keyboard('{End}{Shift>}{Home}{/Shift}');
	await expect.poll(() => editor.captureSelection()?.selection).toBe('x = 1');
	const target = editor.captureSelection()!;
	expect(target).toMatchObject({ inCode: true, language: 'python', before: '```python\n' });
	editor.applyEdit(target, '# **not bold**\ny = 2\n');
	await expect.poll(markdown).toBe('```python\n# **not bold**\ny = 2\n```\n');
});

test('an_edit_is_refused_once_the_note_has_changed', async () => {
	const { editor, markdown } = await openNote('Some text\n');
	const target = await select(editor, 'text');
	await userEvent.keyboard('typed');
	await expect.poll(markdown).toBe('Some typed\n');
	expect(editor.applyEdit(target, 'late')).toBe(false);
	expect(markdown()).toBe('Some typed\n');
});

test('ctrl_shift_k_and_the_selection_toolbar_ask_for_an_ai_edit', async () => {
	const { editor, onai } = await openNote('Some text\n');
	await select(editor, 'text');
	await userEvent.keyboard('{Control>}{Shift>}k{/Shift}{/Control}');
	expect(onai).toHaveBeenCalledTimes(1);
	const button = page.getByRole('button', { name: 'Edit with AI' });
	await expect.element(button).toBeVisible();
	await button.click();
	expect(onai).toHaveBeenCalledTimes(2);
});

test.each([
	['**Definition:** a slope.\n', 'Definition:', '', '**Definition:**', ' a slope.\n'],
	['**Definition:** a slope.\n', ' a slope', '**Definition:**', ' a slope', '.\n'],
	['A **(note)** word.\n', '(note)', 'A ', '**(note)**', ' word.\n'],
	['See **"Term"** here.\n', 'See ', '', 'See ', '**"Term"** here.\n'],
	['An *(aside)* word.\n', '(aside)', 'An ', '*(aside)*', ' word.\n'],
	['An _(aside)_ word.\n', 'An ', '', 'An ', '_(aside)_ word.\n'],
	['An _aside_ word.\n', 'aside', 'An ', '_aside_', ' word.\n'],
	['A **bold word** here.\n', 'bold', 'A ', '**bold**', ' word** here.\n']
])('capture beside emphasis: %s → %s', async (note, text, before, selection, after) => {
	const { editor } = await openNote(note);
	expect(await select(editor, text)).toMatchObject({ before, selection, after });
});

test('a_replaced_code_line_keeps_its_line_break', async () => {
	const { editor, markdown } = await openNote('```python\nx = 1\nz = 2\n```\n');
	await expect.poll(() => document.querySelector('.cm-content')?.textContent).toContain('x = 1');
	await userEvent.tripleClick(document.querySelector<HTMLElement>('.cm-line')!);
	await expect.poll(() => editor.captureSelection()?.selection).toBe('x = 1\n');
	editor.applyEdit(editor.captureSelection()!, 'y = 1');
	await expect.poll(markdown).toBe('```python\ny = 1\nz = 2\n```\n');
});

test('code_written_at_a_cursor_keeps_its_leading_newline', async () => {
	const { editor, markdown } = await openNote('```python\ndef f():\n```\n');
	await expect.poll(() => document.querySelector('.cm-content')?.textContent).toContain('def f');
	await userEvent.click(document.querySelector<HTMLElement>('.cm-line')!);
	await userEvent.keyboard('{End}');
	await expect.poll(() => editor.captureSelection()?.before).toBe('```python\ndef f():');
	editor.applyEdit(editor.captureSelection()!, '\n    return 1');
	await expect.poll(markdown).toBe('```python\ndef f():\n    return 1\n```\n');
});

/** Puts the cursor in the gap before the block holding `selector`, where no text can be. */
async function placeGapCursor(selector: string) {
	const element = prose().querySelector(selector)!;
	const container = element.closest('blockquote') ?? prose();
	const index = [...container.childNodes].findIndex((child) => child.contains(element));
	prose().focus();
	getSelection()!.collapse(container, index);
	await expect.poll(() => document.querySelector('.ProseMirror-gapcursor')).not.toBeNull();
}

const TABLE_ONLY = '| A | B |\n| - | - |\n| one | two |\n';

test.each([
	['a divider', '***\n', 'hr'],
	['a table', TABLE_ONLY, 'th'],
	['a divider in a quote', '> ***\n', 'hr']
])('a cursor before %s inserts there and undoes in one step', async (_name, note, block) => {
	const { editor, markdown } = await openNote(note);
	await expect.poll(() => prose().querySelector(block)).not.toBeNull();
	await placeGapCursor(block);
	const target = editor.captureSelection()!;
	expect(target).toMatchObject({ selection: '', inCode: false });
	expect(target.before.trim()).toBe(note.startsWith('>') ? '>' : '');
	expect(target.after.trim()).toContain(note.startsWith('|') ? 'one' : '***');
	expect(editor.applyEdit(target, '# Plan\n\nText.')).toBe(true);
	const prefix = note.startsWith('>') ? '> # Plan\n>\n> Text.\n>\n' : '# Plan\n\nText.\n\n';
	await expect.poll(markdown).toBe(prefix + note);
	await userEvent.keyboard('{Control>}z{/Control}');
	await expect.poll(markdown).toBe(note);
});

async function placeCursorBefore(editor: EditorHandle, before: string) {
	const [node, offset] = locate(before);
	prose().focus();
	getSelection()!.collapse(node, offset);
	await expect.poll(() => editor.captureSelection()?.after.startsWith(before)).toBe(true);
	return editor.captureSelection()!;
}

test('inserting_at_a_cursor_in_a_table_cell_keeps_edge_spaces', async () => {
	const { editor, markdown } = await openNote(TABLE_ONLY);
	editor.applyEdit(await placeCursor(editor, 'one'), ' more');
	await expect.poll(markdown).toMatch(/\| one more +\| two \|/);

	editor.applyEdit(await placeCursorBefore(editor, 'one more'), 'about ');
	await expect.poll(markdown).toMatch(/\| about one more +\| two \|/);

	editor.applyEdit(await placeCursor(editor, 'about one'), ' and');
	await expect.poll(markdown).toMatch(/\| about one and more +\| two \|/);
});

test.each([
	['link', '[the link](https://x.y)\n', 'the ', 'new ', '[the new link](https://x.y)\n'],
	['bold', '**bold text**\n', 'bold ', 'new ', '**bold new text**\n'],
	['inline_code_with_math', '`x + y`\n', 'x ', 'plus $z$ and ', '`x plus `$z$` and + y`\n']
])(
	'inserting_at_a_cursor_inside_%s_keeps_the_mark_intact',
	async (_kind, note, after, reply, expected) => {
		const { editor, markdown } = await openNote(note);
		editor.applyEdit(await placeCursor(editor, after), reply);
		await expect.poll(markdown).toBe(expected);
	}
);

test('an_image_goes_to_the_end_until_the_learner_places_the_cursor', async () => {
	const { editor, markdown } = await openNote('# Title\n\nFirst.\n\nLast.\n');
	expect(editor.insertImage('n.assets/one.png')).toBe(true);
	await expect.poll(markdown).toBe('# Title\n\nFirst.\n\nLast.\n\n![](n.assets/one.png)\n');
	await placeCursor(editor, 'First.');
	editor.insertImage('n.assets/two.png');
	editor.insertImage('n.assets/three.png');
	await expect
		.poll(markdown)
		.toBe(
			'# Title\n\nFirst.\n\n![](n.assets/two.png)\n\n![](n.assets/three.png)\n\nLast.\n\n![](n.assets/one.png)\n'
		);
});

test('images_sent_one_after_another_at_the_end_of_the_note_keep_their_order', async () => {
	const { editor, markdown } = await openNote('Only.\n');
	await placeCursor(editor, 'Only.');
	editor.insertImage('a.png');
	editor.insertImage('b.png');
	await expect.poll(markdown).toBe('Only.\n\n![](a.png)\n\n![](b.png)\n');
});

test('an_image_goes_below_the_table_the_cursor_is_in', async () => {
	const { editor, markdown } = await openNote('| A | B |\n| - | - |\n| one | two |\n\nEnd.\n');
	await placeCursor(editor, 'one');
	editor.insertImage('a.png');
	await expect.poll(markdown).toMatch(/\| one \| two \|\n\n!\[\]\(a\.png\)\n\nEnd\.\n$/);
});

test('images_sent_without_placing_the_cursor_leave_no_blank_line_breaks', async () => {
	const empty = await openNote('');
	empty.editor.insertImage('first.png');
	await expect.poll(empty.markdown).toBe('![](first.png)\n');

	const note = await openNote('Only.\n');
	note.editor.insertImage('a.png');
	note.editor.insertImage('b.png');
	await expect.poll(note.markdown).toBe('Only.\n\n![](a.png)\n\n![](b.png)\n');
});

test('an_image_inserted_in_the_last_list_item_leaves_no_stray_line_break', async () => {
	const { editor, markdown } = await openNote('- one\n- two\n');
	await placeCursor(editor, 'two');
	editor.insertImage('a.png');
	await expect.poll(markdown).not.toContain('<br');
	await expect.poll(markdown).toContain('![](a.png)');
});

test.each([
	['a wikilink', 'See [[my_note#Part|label]] here\n'],
	['an embed', 'here ![[diagram.png|300]]\n'],
	['a wikilink with punctuation', 'here [[C* basics]]\n'],
	['a callout', '> [!note] Title\n> here\n'],
	['a folded callout', '> [!warning]- here\n> body\n'],
	['names starting with an underscore', '#_private [[_Index]] ![[_plot.png]] here\n'],
	['an image path with punctuation', 'here\n\n![](R&D,;@=+$5.assets/image.png)\n'],
	['an empty first nested bullet', '- Parent\n  - <br />\n  - here\n'],
	['numbered lists two lines apart', '1. A\n\n<br />\n\n<br />\n\n1. here\n'],
	['nested numbered lists', '- P\n\n  1. A\n\n  <br />\n\n  1. here\n'],
	['a break in a heading', '## **Step 1**<br />here\n'],
	['numbered lists kept apart', '1. A\n\n<br />\n\n1. here\n'],
	['an empty bullet with nested ones', '- <br />\n\n  - here\n- b\n'],
	['a task', '- [x] done\n- [ ] here\n'],
	['an empty done task', '- [x] <br />\n- [ ] here\n'],
	['an empty table cell', '| A | B |\n| - | ---- |\n|  | here |\n'],
	['a tag', '#ml/attention here\n'],
	['a wikilink in a table', '| A | B |\n| ----------- | ---- |\n| [[N\\|n]] | here |\n'],
	['a described image', 'here\n\n![A plot](plot.png)\n']
])('editing beside %s keeps it readable in Obsidian', async (_name, note) => {
	const { editor, markdown } = await openNote(note);
	editor.applyEdit(await placeCursor(editor, 'here'), '!');
	const squeezed = (text?: string) => text?.replace(/ {2,}|-{2,}/g, ' ');
	await expect.poll(() => squeezed(markdown())).toBe(squeezed(note.replace('here', 'here!')));
});

test('brackets_that_are_not_a_callout_or_wikilink_stay_escaped', async () => {
	const { editor, markdown } = await openNote('\\[!note] here \\[\\[open\n');
	editor.applyEdit(await placeCursor(editor, 'here'), '!');
	await expect.poll(markdown).toBe('\\[!note] here! \\[\\[open\n');
});

test('empty_lines_are_saved_without_html', async () => {
	const { editor, markdown } = await openNote('One\n\nTwo\n');
	await placeCursor(editor, 'One');
	await userEvent.keyboard('{Enter}{Enter}Three');
	await expect.poll(markdown).toMatch(/^One\n+Three\n\nTwo\n$/);
});

test('callouts_show_as_coloured_boxes_and_plain_quotes_do_not', async () => {
	const { editor } = await openNote(
		'Start\n\n> [!warning] Careful\n> Body text\n\n> [!custom]\n> x\n\n> Plain\n'
	);
	const quotes = [...prose().querySelectorAll<HTMLElement>('blockquote')];
	expect(quotes.map((quote) => quote.dataset.calloutColor)).toEqual(['orange', 'blue', undefined]);
	const titles = [...prose().querySelectorAll('.note-callout-title')];
	expect(titles.map((title) => title.textContent)).toEqual(['Careful']);
	const marker = (index: number) =>
		quotes[index].querySelector<HTMLElement>('.note-callout-marker')!;
	expect(marker(1).dataset.label).toBe('Custom');
	expect(getComputedStyle(marker(0)).fontSize).toBe('0px');
	await placeCursor(editor, 'Body');
	await expect.poll(() => getComputedStyle(marker(0)).fontSize).toBe('12px');
	const top = (text: string) => {
		const range = document.createRange();
		range.selectNodeContents(locate(text)[0]);
		return range.getBoundingClientRect().top;
	};
	expect(top('Body text')).toBeGreaterThan(top('Careful'));
	const [warning, custom, plain] = quotes.map((quote) => getComputedStyle(quote));
	expect(warning.backgroundColor).not.toBe(custom.backgroundColor);
	expect(plain.borderLeftWidth).toBe('0px');
});
