import { afterEach, expect, test } from 'vitest';
import { AdaptiveQuestionLayout, parseEnabled } from './adaptive-question-layout.svelte.js';

const key = 'verstehen-adaptive-question-layout';
afterEach(() => localStorage.removeItem(key));

test('adaptation_is_on_unless_the_stored_value_says_off', () => {
	expect(parseEnabled(null)).toBe(true);
	expect(parseEnabled('on')).toBe(true);
	expect(parseEnabled('garbage')).toBe(true);
	expect(parseEnabled('off')).toBe(false);
});

test('turning_adaptation_off_is_stored_per_device_and_on_clears_it', () => {
	const layout = new AdaptiveQuestionLayout();
	expect(layout.enabled).toBe(true);
	layout.set(false);
	expect(layout.enabled).toBe(false);
	expect(localStorage.getItem(key)).toBe('off');
	expect(new AdaptiveQuestionLayout().enabled).toBe(false);
	layout.set(true);
	expect(localStorage.getItem(key)).toBeNull();
	expect(new AdaptiveQuestionLayout().enabled).toBe(true);
});
