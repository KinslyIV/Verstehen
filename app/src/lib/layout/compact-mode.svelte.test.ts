import { afterEach, expect, test } from 'vitest';
import { CompactMode } from './compact-mode.svelte.js';

const key = 'verstehen-top-bar-auto-hide';

afterEach(() => localStorage.removeItem(key));

test('compact_mode_is_off_by_default_and_the_choice_is_kept_per_device', () => {
	const mode = new CompactMode();
	expect(mode.on).toBe(false);
	mode.set(true);
	expect(mode.on).toBe(true);
	expect(new CompactMode().on).toBe(true);
	mode.set(false);
	expect(localStorage.getItem(key)).toBeNull();
	expect(new CompactMode().on).toBe(false);
});

test('a_device_that_had_the_top_bar_hidden_starts_in_compact_mode', () => {
	localStorage.setItem(key, 'on');
	expect(new CompactMode().on).toBe(true);
});

test('turning_compact_mode_on_or_off_hides_both_edges_at_once', () => {
	const mode = new CompactMode();
	mode.top.open();
	mode.left.open();
	mode.set(true);
	expect([mode.top.revealed, mode.left.revealed]).toEqual([false, false]);
});
