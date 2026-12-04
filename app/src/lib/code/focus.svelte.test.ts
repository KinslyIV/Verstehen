import { afterEach, expect, test } from 'vitest';
import { isPlainEnterOutsideFields, questionShortcut } from '#lib/questions/keyboard.js';
import { isTerminalFocused } from './focus.js';

afterEach(() => document.body.replaceChildren());

/** Dispatch a key on `element` and return what the question shortcuts and Enter helper decided. */
function press(element: HTMLElement, key: string) {
	let result: { shortcut: unknown; plainEnter: boolean } | undefined;
	element.addEventListener(
		'keydown',
		(event) => {
			result = {
				shortcut: questionShortcut(event, 3, 0, true, true),
				plainEnter: isPlainEnterOutsideFields(event)
			};
		},
		{ once: true }
	);
	element.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
	return result!;
}

test('shortcuts_are_suppressed_while_a_terminal_pane_is_focused_and_active_after_blur', () => {
	const pane = document.createElement('div');
	pane.dataset.terminalPane = '';
	const input = document.createElement('textarea');
	pane.append(input);
	const outside = document.createElement('div');
	outside.tabIndex = 0;
	document.body.append(pane, outside);

	input.focus();
	expect(isTerminalFocused()).toBe(true);
	expect(press(input, 'Enter')).toEqual({ shortcut: undefined, plainEnter: false });
	expect(press(input, 'ArrowDown')).toEqual({ shortcut: undefined, plainEnter: false });

	outside.focus();
	expect(isTerminalFocused()).toBe(false);
	expect(press(outside, 'Enter')).toEqual({ shortcut: { type: 'submit' }, plainEnter: true });
	expect(press(outside, 'ArrowDown')).toMatchObject({ shortcut: { type: 'walk' } });
});
