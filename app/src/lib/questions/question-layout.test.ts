import { expect, test } from 'vitest';
import {
	WIDTH_STEP,
	curveHeight,
	curveWidths,
	dockContainerMax,
	heightCurve,
	layoutFontKey,
	questionCardGeometry,
	solveColumns,
	solveQuestionLayout,
	stackedWidth,
	twoColumnTriggered,
	widthGrid,
	type ColumnSpec
} from './question-layout.js';

/** A text-like column: a fixed amount of "area" wrapped at the width. */
function textColumn(area: number, opts: Partial<ColumnSpec> = {}): ColumnSpec {
	return {
		min: opts.min ?? 368,
		preferredMin: opts.preferredMin ?? opts.min ?? 368,
		max: opts.max ?? 600,
		height: (w) => Math.ceil(area / w / 24) * 24
	};
}

const flatAnswer: ColumnSpec = { min: 368, preferredMin: 368, max: 600, height: () => 120 };

test('stacked_width_never_goes_below_the_default_widens_for_unbreakable_content_and_caps_at_the_transcript', () => {
	expect(stackedWidth(702, 0, 1800)).toBe(702);
	expect(stackedWidth(702, 900, 1800)).toBe(900);
	expect(stackedWidth(702, 2400, 1800)).toBe(1800);
	expect(stackedWidth(702, 900, 500)).toBe(702);
});

test('two_column_trigger_needs_the_question_at_least_as_tall_as_the_answers_within_one_pixel', () => {
	expect(twoColumnTriggered(300, 200)).toBe(true);
	expect(twoColumnTriggered(200, 200)).toBe(true);
	expect(twoColumnTriggered(199.5, 200)).toBe(true);
	expect(twoColumnTriggered(150, 200)).toBe(false);
});

test('width_grid_ascends_from_min_at_the_step_and_always_includes_max', () => {
	expect(widthGrid(368, 390, 8)).toEqual([368, 376, 384, 390]);
	expect(widthGrid(400, 400, 8)).toEqual([400]);
	expect(widthGrid(400, 300, 8)).toEqual([400]);
});

test('columns_take_the_lowest_height_then_narrow_each_column_as_far_as_that_height_allows', () => {
	const solved = solveColumns(textColumn(600 * 24 * 20), flatAnswer, 1400)!;
	expect(solved.question).toBe(600);
	expect(solved.answer).toBe(368);
	expect(solved.height).toBe(480);
});

test('columns_narrow_the_question_when_the_answers_are_the_taller_side', () => {
	const answer: ColumnSpec = { ...flatAnswer, height: () => 400 };
	const question = textColumn(600 * 24 * 10);
	const solved = solveColumns(question, answer, 1400)!;
	expect(solved.height).toBe(400);
	expect(question.height(solved.question)).toBeLessThanOrEqual(400);
	expect(solved.question === 368 || question.height(solved.question - WIDTH_STEP) > 400).toBe(true);
	expect(solved.answer).toBe(368);
});

test('columns_evaluate_few_widths_because_each_height_is_a_real_layout', () => {
	let calls = 0;
	const count = (spec: ColumnSpec): ColumnSpec => ({
		...spec,
		height: (w) => {
			calls++;
			return spec.height(w);
		}
	});
	solveColumns(count(textColumn(600 * 24 * 20)), count(textColumn(368 * 24 * 6)), 1100);
	expect(calls).toBeLessThanOrEqual(24);
});

test('columns_respect_the_width_budget_and_refuse_when_the_floors_cannot_fit_side_by_side', () => {
	const a = textColumn(100_000);
	const q = textColumn(500_000);
	const solved = solveColumns(q, a, 800)!;
	expect(solved.question + solved.answer).toBeLessThanOrEqual(800);
	expect(solveColumns(q, a, 700)).toBeNull();
});

test('unbreakable_content_raises_a_columns_floor_beyond_23rem', () => {
	const q = textColumn(400_000, { min: 700, max: 700 });
	const a = textColumn(50_000);
	expect(solveColumns(q, a, 1000)).toBeNull();
	expect(solveColumns(q, a, 1100)!.question).toBe(700);
});

test('a_diagram_keeps_its_natural_width_when_it_fits', () => {
	const q = textColumn(300_000, { min: 368, preferredMin: 900, max: 900 });
	expect(solveColumns(q, textColumn(40_000), 1400)!.question).toBeGreaterThanOrEqual(900);
});

test('a_question_diagram_that_cannot_keep_its_natural_width_takes_the_width_beside_the_answer_minimum', () => {
	const q: ColumnSpec = { min: 368, preferredMin: 1090, max: 1090, height: (w) => 200 + w * 0.2 };
	const a = textColumn(40_000);
	const tight = solveColumns(q, a, 1262)!;
	expect({ question: tight.question, answer: tight.answer, binding: tight.binding }).toEqual({
		question: 1262 - 368,
		answer: 368,
		binding: true
	});
	expect(tight.height).toBe(Math.max(q.height(894), a.height(368)));
	const wideAnswer = { ...a, min: 420, preferredMin: 420 };
	expect(solveColumns(q, wideAnswer, 1262)!.question).toBe(1262 - 420);
	expect(solveColumns(q, a, 700)).toBeNull();
});

test('a_question_without_columns_input_stays_stacked', () => {
	expect(solveQuestionLayout({ available: 1400, base: 702, stackedNeed: 0 })).toEqual({
		kind: 'stacked',
		width: 702,
		binding: false
	});
});

test('an_untriggered_question_stays_stacked_and_a_triggered_one_that_fits_goes_to_columns', () => {
	const question = textColumn(600 * 24 * 20);
	const base = { available: 1400, base: 702, stackedNeed: 0 };
	const untriggered = { triggered: false, question, answer: flatAnswer };
	expect(solveQuestionLayout({ ...base, columns: untriggered }).kind).toBe('stacked');
	const layout = solveQuestionLayout({ ...base, columns: { ...untriggered, triggered: true } });
	expect(layout.kind).toBe('columns');
	expect(layout.kind === 'columns' && layout.width).toBe(968);
});

test('a_triggered_question_that_cannot_fit_falls_back_to_the_stacked_rule', () => {
	const columns = { triggered: true, question: textColumn(600 * 24 * 20), answer: flatAnswer };
	expect(solveQuestionLayout({ available: 720, base: 702, stackedNeed: 710, columns })).toEqual({
		kind: 'stacked',
		width: 710,
		binding: true
	});
});

test('results_the_budget_limited_are_marked_binding', () => {
	const columns = { triggered: true, question: textColumn(600 * 24 * 20), answer: flatAnswer };
	const input = { base: 702, stackedNeed: 0 };
	expect(solveQuestionLayout({ ...input, available: 1400, columns }).binding).toBe(false);
	expect(solveQuestionLayout({ ...input, available: 1000, columns }).binding).toBe(true);
	expect(solveQuestionLayout({ available: 1400, base: 702, stackedNeed: 900 }).binding).toBe(false);
	expect(solveQuestionLayout({ available: 800, base: 702, stackedNeed: 900 }).binding).toBe(true);
});

const question = textColumn(600 * 24 * 20, { max: 700 });
function curve(c: ColumnSpec) {
	let calls = 0;
	const widths = curveWidths(c.min, c.preferredMin, c.max);
	const heights = heightCurve(widths, (w) => {
		calls++;
		return c.height(w);
	});
	return {
		column: { min: c.min, preferredMin: c.preferredMin, max: c.max, widths, heights },
		calls
	};
}

test('a_height_curve_equals_the_measured_height_at_every_grid_width_and_skips_flat_stretches', () => {
	const q = curve(question);
	for (const [i, w] of q.column.widths.entries())
		expect(q.column.heights[i]).toBe(question.height(w));
	expect(q.calls).toBeLessThan(q.column.widths.length);
	expect(curve(flatAnswer).calls).toBe(2);
});

test('between_grid_widths_a_curve_reads_the_grid_width_below_and_never_underestimates', () => {
	const { column } = curve(question);
	for (let w = column.min; w <= column.max; w++) {
		expect(curveHeight(column, w)).toBeGreaterThanOrEqual(question.height(w));
	}
	expect(curveHeight(column, column.max)).toBe(question.height(column.max));
	expect(curveHeight(column, column.min + WIDTH_STEP)).toBe(
		question.height(column.min + WIDTH_STEP)
	);
});

test('a_diagrams_natural_width_is_a_measured_width_too', () => {
	expect(curveWidths(368, 500, 560)).toEqual([
		368, 384, 400, 416, 432, 448, 464, 480, 496, 500, 512, 528, 544, 560
	]);
	expect(curveWidths(368, 368, 400)).toEqual([368, 384, 400]);
});

test('deciding_from_the_curves_equals_measuring_every_candidate_width_at_every_budget', () => {
	const text = (lines: number, max: number): ColumnSpec => ({
		min: 368,
		preferredMin: 368,
		max,
		height: (w) => Math.ceil((lines * 368) / w) * 24
	});
	for (const lines of [2, 6, 12, 20, 30]) {
		for (const answerLines of [0, 3, 10]) {
			const q = text(lines, 700);
			const a = answerLines ? text(answerLines, 600) : flatAnswer;
			const qc = curve(q).column;
			const ac = curve(a).column;
			const live = (c: ColumnSpec, m: typeof qc): ColumnSpec => ({ ...c, widths: m.widths });
			const cheap = (m: typeof qc): ColumnSpec => ({ ...m, height: (w) => curveHeight(m, w) });
			for (let available = 700; available <= 1500; available += 3) {
				const input = { available, base: 702, stackedNeed: 0 };
				const exact = solveQuestionLayout({
					...input,
					columns: { triggered: true, question: live(q, qc), answer: live(a, ac) }
				});
				const decided = solveQuestionLayout({
					...input,
					columns: { triggered: true, question: cheap(qc), answer: cheap(ac) }
				});
				expect(decided, `${lines}/${answerLines} lines at ${available}`).toEqual(exact);
			}
		}
	}
});

test('geometry_follows_the_root_font_size_and_a_set_transcript_width_caps_in_rem', () => {
	expect(questionCardGeometry(16)).toEqual({ container: 768, chrome: 50, base: 718, floor: 368 });
	expect(questionCardGeometry(20)).toEqual({ container: 960, chrome: 62, base: 898, floor: 460 });
	expect(dockContainerMax(1330, 16, null)).toBe(1330);
	expect(dockContainerMax(1330, 20, 46)).toBe(920);
});

test('text_metric_styles_are_part_of_the_layout_key', () => {
	const a = { fontFamily: 'Inter', fontSize: '16px' };
	expect(layoutFontKey(a)).not.toBe(layoutFontKey({ ...a, fontSize: '18px' }));
	expect(layoutFontKey(a)).not.toBe(layoutFontKey({ ...a, fontFamily: 'Georgia' }));
});
