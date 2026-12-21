import { beforeEach, expect, onTestFinished, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page, userEvent } from 'vitest/browser';
import { streamNoteEdit, type NoteEditEvent, type NoteEditInput } from '#lib/api/client.js';
import NoteAiPopover from './note-ai-popover.svelte';
import type { NoteSelection } from './note-edits.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof import('#lib/api/client.js')>()),
	streamNoteEdit: vi.fn()
}));

interface Call {
	input: NoteEditInput;
	send: (event: NoteEditEvent) => void;
	signal: AbortSignal;
	close: (done: boolean) => void;
	fail: (cause: Error) => void;
}
let calls: Call[] = [];

beforeEach(() => {
	calls = [];
	vi.mocked(streamNoteEdit).mockImplementation(
		(input, send, signal) =>
			new Promise((close, fail) => {
				calls.push({ input, send, signal, close, fail });
				signal.addEventListener('abort', () => fail(new DOMException('', 'AbortError')));
			})
	);
});

const selection = {
	before: 'Before',
	selection: 'old text',
	after: 'After',
	inCode: false,
	language: '',
	from: 1,
	to: 9
} as NoteSelection;

async function open(props: Partial<Parameters<typeof render<typeof NoteAiPopover>>[1]> = {}) {
	const onaccept = vi.fn<(text: string) => boolean>(() => true);
	const onclose = vi.fn();
	const view = await render(NoteAiPopover, {
		sessionId: 's1',
		path: '/notes/a.md',
		source: selection,
		canIncludeLesson: true,
		onaccept,
		onclose,
		...props
	});
	return { onaccept, onclose, unmount: () => view.unmount() };
}

const button = (name: string) => page.getByRole('button', { name, exact: true });
const prompt = page.getByRole('textbox', { name: 'Instruction' });
const result = page.getByTestId('note-ai-result');

async function ask(text: string): Promise<Call> {
	const count = calls.length;
	await prompt.fill(text);
	await userEvent.keyboard('{Enter}');
	await expect.poll(() => calls.length).toBe(count + 1);
	return calls[count];
}

function finish(call: Call, text: string) {
	call.send({ type: 'text', text });
	call.send({ type: 'done', text });
	call.close(true);
}

test('enter_streams_a_rendered_preview_and_accept_hands_over_the_markdown', async () => {
	const { onaccept } = await open();
	await expect.element(prompt).toHaveFocus();
	const call = await ask('Rewrite');
	expect(call.input).toEqual({
		session_id: 's1',
		instruction: 'Rewrite',
		before: 'Before',
		selection: 'old text',
		after: 'After',
		in_code: false,
		turns: [],
		slot: 'cheap',
		include_lesson: false
	});
	call.send({ type: 'text', text: 'A **bol' });
	await expect.element(result.getByText('bol')).toBeVisible();
	expect(result.element().querySelector('strong')).not.toBeNull();
	await expect.element(button('Accept')).not.toBeInTheDocument();
	finish(call, 'A **bold** $x^2$');
	await expect.poll(() => result.element().querySelector('.katex')).not.toBeNull();
	await button('Raw').click();
	await expect.element(page.getByTestId('note-ai-raw')).toHaveTextContent('A **bold** $x^2$');
	await button('Accept').click();
	expect(onaccept).toHaveBeenCalledWith('A **bold** $x^2$');
});

test('shift_enter_adds_a_line_instead_of_sending', async () => {
	await open();
	await prompt.fill('one');
	await userEvent.keyboard('{Shift>}{Enter}{/Shift}two');
	await expect.element(prompt).toHaveValue('one\ntwo');
	expect(calls).toHaveLength(0);
});

test('the_model_and_lesson_choices_are_sent_and_refinements_replay_earlier_results', async () => {
	await open();
	await button('Main').click();
	await button('Include lesson').click();
	const first = await ask('Shorten');
	expect(first.input).toMatchObject({ slot: 'main', include_lesson: true });
	finish(first, 'short');
	await expect.element(button('Refine')).toBeVisible();
	await expect.element(prompt).toHaveValue('');
	const second = await ask('In French');
	expect(second.input.turns).toEqual([{ instruction: 'Shorten', result: 'short' }]);
});

test('include_lesson_is_hidden_where_there_is_no_lesson', async () => {
	await open({ canIncludeLesson: false });
	await expect.element(button('Main')).toBeVisible();
	await expect.element(button('Include lesson')).not.toBeInTheDocument();
});

test('escape_stops_a_running_edit_and_keeps_its_text_then_discards', async () => {
	const { onclose } = await open();
	const call = await ask('Write');
	call.send({ type: 'text', text: 'Partial' });
	await expect.element(result.getByText('Partial')).toBeVisible();
	await userEvent.keyboard('{Escape}');
	expect(call.signal.aborted).toBe(true);
	expect(onclose).not.toHaveBeenCalled();
	await expect.element(button('Accept')).toBeVisible();
	await expect.element(result.getByText('Partial')).toBeVisible();
	await userEvent.keyboard('{Escape}');
	expect(onclose).toHaveBeenCalledOnce();
});

test.each(['Write', 'Refine'])('escape_stops_an_edit_started_by_clicking_%s', async (name) => {
	const { onclose } = await open();
	if (name === 'Refine') finish(await ask('First'), 'First text');
	await prompt.fill('Go on');
	const count = calls.length;
	await button(name).click();
	await expect.element(button('Stop')).toBeVisible();
	await userEvent.keyboard('{Escape}');
	expect(calls[count].signal.aborted).toBe(true);
	expect(onclose).not.toHaveBeenCalled();
});

test('a_finished_or_stopped_edit_announces_its_usage', async () => {
	const announced = vi.fn((event: Event) => (event as CustomEvent<string>).detail);
	window.addEventListener('verstehen:note-edit-finished', announced);
	onTestFinished(() => window.removeEventListener('verstehen:note-edit-finished', announced));
	await open();
	const call = await ask('Write');
	call.send({ type: 'text', text: 'Partial' });
	expect(announced).not.toHaveBeenCalled();
	finish(call, 'Text');
	await expect.poll(() => announced.mock.results.map(({ value }) => value)).toEqual(['s1']);
	(await ask('More')).send({ type: 'text', text: 'Partial' });
	await userEvent.keyboard('{Escape}');
	await expect.poll(() => announced.mock.calls.length).toBe(2);
});

test('a_failed_refinement_shows_the_error_and_keeps_the_last_result_and_the_prompt', async () => {
	await open();
	finish(await ask('First'), 'Good text');
	await expect.element(button('Refine')).toBeVisible();
	const failing = await ask('Break it');
	failing.send({ type: 'text', text: 'half' });
	failing.send({ type: 'error', error: 'The model broke.' });
	failing.close(true);
	await expect.element(page.getByRole('alert')).toHaveTextContent('The model broke.');
	await expect.element(result.getByText('Good text')).toBeVisible();
	await expect.element(prompt).toHaveValue('Break it');
	const refused = await ask('Again');
	expect(refused.input.turns).toHaveLength(1);
	refused.fail(new Error('No model configured'));
	await expect.element(page.getByRole('alert')).toHaveTextContent('No model configured');
});

test('a_connection_that_closes_early_is_an_error', async () => {
	await open();
	const call = await ask('Write');
	call.send({ type: 'text', text: 'half' });
	call.close(false);
	await expect
		.element(page.getByRole('alert'))
		.toHaveTextContent('The connection closed before the edit finished.');
	await expect.element(button('Accept')).not.toBeInTheDocument();
});

test('accepting_into_a_changed_note_explains_why_and_keeps_the_text', async () => {
	await open({ onaccept: () => false });
	finish(await ask('Write'), 'Text');
	await button('Accept').click();
	await expect
		.element(page.getByRole('alert'))
		.toHaveTextContent(
			'The note changed while this edit was open. Copy the text from Raw, or start again.'
		);
	await expect.element(result.getByText('Text')).toBeVisible();
});

test('closing_the_popover_aborts_the_running_edit', async () => {
	const { unmount } = await open();
	const call = await ask('Write');
	await unmount();
	expect(call.signal.aborted).toBe(true);
});

test('a_math_block_edit_previews_as_math', async () => {
	await open({ source: { ...selection, inCode: true, language: 'LaTeX' } });
	const call = await ask('Square it');
	expect(call.input.in_code).toBe(true);
	finish(call, 'x^2');
	await expect.poll(() => result.element().querySelector('.katex-display, .katex')).not.toBeNull();
});

test('folder_mode_sends_folder_id_without_session_id', async () => {
	await open({ sessionId: 'f1', ownerKind: 'folder', canIncludeLesson: false });
	const call = await ask('Clarify');
	expect(call.input.folder_id).toBe('f1');
	expect(call.input.session_id).toBeUndefined();
	expect(call.input.include_lesson).toBe(false);
});
