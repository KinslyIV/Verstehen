import { expect, test } from 'vitest';
import { areaBetween, cropScale, isTinyArea } from './pdf-area.js';

const size = { width: 200, height: 400 };

test('a_drag_in_any_direction_becomes_one_rectangle_in_page_fractions', () => {
	const area = { x: 0.25, y: 0.25, width: 0.5, height: 0.5 };
	expect(areaBetween({ x: 50, y: 100 }, { x: 150, y: 300 }, size)).toEqual(area);
	expect(areaBetween({ x: 150, y: 300 }, { x: 50, y: 100 }, size)).toEqual(area);
	expect(areaBetween({ x: 150, y: 100 }, { x: 50, y: 300 }, size)).toEqual(area);
});

test('a_drag_past_the_page_is_clamped_to_its_edges', () => {
	expect(areaBetween({ x: 100, y: 200 }, { x: -80, y: 900 }, size)).toEqual({
		x: 0,
		y: 0.5,
		width: 0.5,
		height: 0.5
	});
});

test('a_click_or_a_sliver_is_not_an_area', () => {
	const drawn = (width: number, height: number) =>
		isTinyArea(areaBetween({ x: 10, y: 10 }, { x: 10 + width, y: 10 + height }, size), size);
	expect(drawn(0, 0)).toBe(true);
	expect(drawn(100, 7)).toBe(true);
	expect(drawn(7, 100)).toBe(true);
	expect(drawn(9, 9)).toBe(false);
});

test('a_crop_is_scaled_to_1600_pixels_but_never_past_300_dpi', () => {
	expect(cropScale({ width: 612, height: 792 })).toBeCloseTo(1600 / 792);
	expect(cropScale({ width: 800, height: 100 })).toBe(2);
	expect(cropScale({ width: 72, height: 36 })).toBeCloseTo(300 / 72);
});
