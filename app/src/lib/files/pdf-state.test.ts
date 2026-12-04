import { beforeEach, expect, test } from 'vitest';
import { normalizeText, countMatches, matchLocation, stepMatch } from './pdf-search.js';
import {
	clampPage,
	clampZoom,
	fitWidthScale,
	loadInvert,
	saveInvert,
	zoomIn,
	zoomOut
} from './pdf-state.js';

beforeEach(() => {
	const store = new Map<string, string>();
	globalThis.localStorage = {
		getItem: (key: string) => store.get(key) ?? null,
		setItem: (key: string, value: string) => void store.set(key, value)
	} as Storage;
});

test('pages_are_clamped_between_one_and_the_page_count', () => {
	expect(clampPage(0, 5)).toBe(1);
	expect(clampPage(9, 5)).toBe(5);
	expect(clampPage(Number.NaN, 5)).toBe(1);
	expect(clampPage(3.4, 5)).toBe(3);
});

test('zoom_is_clamped_and_steps_stay_inside_the_limits', () => {
	expect(clampZoom(0.01)).toBe(0.25);
	expect(clampZoom(99)).toBe(5);
	expect(zoomIn(1)).toBeGreaterThan(1);
	expect(zoomOut(1)).toBeLessThan(1);
	expect(zoomIn(5)).toBe(5);
	expect(zoomOut(0.25)).toBe(0.25);
});

test('fit_width_leaves_room_for_page_padding', () => {
	expect(fitWidthScale(632, 300)).toBeCloseTo(2);
	expect(fitWidthScale(100, 1000)).toBe(0.25);
});

test('search_counts_case_insensitive_matches_per_page_and_wraps_navigation', () => {
	const query = normalizeText('Needle');
	expect(countMatches(normalizeText('A needle and NEEDLE\nagain'), query)).toBe(2);
	expect(countMatches('nothing', query)).toBe(0);
	const result = {
		pages: [
			{ page: 1, count: 2 },
			{ page: 3, count: 1 }
		],
		total: 3
	};
	expect(stepMatch(result, 1, 1)).toEqual([2, 1]);
	expect(stepMatch(result, 2, 1)).toEqual([3, 3]);
	expect(stepMatch(result, 3, 1)).toEqual([1, 1]);
	expect(stepMatch(result, 1, -1)).toEqual([3, 3]);
});

test('the_invert_preference_persists', () => {
	expect(loadInvert()).toBe(false);
	saveInvert(true);
	expect(loadInvert()).toBe(true);
});

test('a_match_number_maps_to_its_page_and_occurrence_on_that_page', () => {
	const result = {
		pages: [
			{ page: 1, count: 2 },
			{ page: 3, count: 1 }
		],
		total: 3
	};
	expect(matchLocation(result, 1)).toEqual({ page: 1, occurrence: 0 });
	expect(matchLocation(result, 2)).toEqual({ page: 1, occurrence: 1 });
	expect(matchLocation(result, 3)).toEqual({ page: 3, occurrence: 0 });
	expect(matchLocation(result, 0)).toBeNull();
	expect(matchLocation(result, 4)).toBeNull();
});
