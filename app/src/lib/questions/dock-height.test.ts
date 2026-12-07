import { expect, test } from 'vitest';
import { dockHeightBudget } from './dock-height.js';

const normal = {
	columnHeight: 700,
	outsideHeight: 60,
	beforeShellHeight: 0,
	shellBorderHeight: 2,
	contentHeight: 800,
	questionHeight: 600,
	questionPaddingHeight: 12
};

test('the budget_subtracts_answer_controls_outside_height_borders_and_the_breathing_gap', () => {
	expect(dockHeightBudget(normal)).toEqual({
		viewportMaxHeight: 608,
		shellMaxHeight: 608,
		questionMaxHeight: 406,
		scrollWholeContent: false
	});
});

test('the_budget_accounts_for_growing_answer_fields_and_the_separate_reading_draft', () => {
	const result = dockHeightBudget({ ...normal, beforeShellHeight: 170, contentHeight: 880 });
	expect(result.questionMaxHeight).toBe(156);
	expect(result.shellMaxHeight).toBe(438);
});

test('a_computed_zero_cap_deliberately_selects_whole_card_scrolling', () => {
	const result = dockHeightBudget({ ...normal, columnHeight: 292 });
	expect(result.questionMaxHeight).toBe(0);
	expect(result.scrollWholeContent).toBe(true);
});

test('the_card_scrolls_as_a_whole_before_padding_would_leave_a_zero_sized_content_viewport', () => {
	expect(dockHeightBudget({ ...normal, columnHeight: 306 }).scrollWholeContent).toBe(true);
	expect(dockHeightBudget({ ...normal, columnHeight: 307 }).scrollWholeContent).toBe(false);
});

test('pinned_rows_in_the_region_chrome_raise_the_cap_that_still_counts_as_usable', () => {
	const chrome = { ...normal, questionPaddingHeight: 12 + 37.5 };
	expect(dockHeightBudget({ ...chrome, columnHeight: 306 + 37.5 }).scrollWholeContent).toBe(true);
	expect(dockHeightBudget({ ...chrome, columnHeight: 307 + 37.5 }).scrollWholeContent).toBe(false);
});

test('a_clipped_scroll_area_must_keep_about_three_lines_or_the_whole_card_scrolls', () => {
	const min = { ...normal, questionMinContentHeight: 72 };
	expect(dockHeightBudget({ ...min, columnHeight: 307 }).scrollWholeContent).toBe(true);
	const exact = dockHeightBudget({ ...min, columnHeight: 294 + 84 });
	expect(exact.questionMaxHeight).toBe(84);
	expect(exact.scrollWholeContent).toBe(false);
	expect(dockHeightBudget({ ...min, columnHeight: 293 + 84 }).scrollWholeContent).toBe(true);
});

test('a_question_that_fits_under_its_cap_keeps_its_normal_layout_even_when_short', () => {
	const short = {
		...normal,
		questionMinContentHeight: 72,
		questionHeight: 60,
		contentHeight: 260,
		columnHeight: 400
	};
	expect(dockHeightBudget(short).questionMaxHeight).toBeGreaterThanOrEqual(60);
	expect(dockHeightBudget(short).scrollWholeContent).toBe(false);
});

test('hidden_overflow_of_an_already_capped_region_still_counts_toward_scrolling_the_whole_card', () => {
	const capped = {
		...normal,
		questionMinContentHeight: 120,
		questionHeight: 90,
		contentHeight: 290,
		columnHeight: 384
	};
	expect(dockHeightBudget(capped).questionMaxHeight).toBe(90);
	expect(dockHeightBudget(capped).scrollWholeContent).toBe(false);
	expect(dockHeightBudget({ ...capped, questionNaturalHeight: 600 }).scrollWholeContent).toBe(true);
});

test('the_budget_never_creates_negative_caps_even_if_the_outside_exceeds_the_column', () => {
	const result = dockHeightBudget({ ...normal, columnHeight: 20 });
	expect(result).toEqual({
		viewportMaxHeight: 0,
		shellMaxHeight: 0,
		questionMaxHeight: 0,
		scrollWholeContent: true
	});
});

test('a_collapsed_bar_uses_its_visible_height_and_a_tall_reading_draft_can_still_scroll', () => {
	const collapsed = { ...normal, questionHeight: null, contentHeight: 42 };
	expect(dockHeightBudget(collapsed).scrollWholeContent).toBe(false);
	expect(dockHeightBudget({ ...collapsed, beforeShellHeight: 650 }).scrollWholeContent).toBe(true);
});
