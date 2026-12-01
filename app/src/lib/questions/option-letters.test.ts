import { expect, test } from 'vitest';
import { answeredOptionLetters } from './answer-presentation.js';
import {
	buildAnswer,
	displayedOptionLetter,
	seededRandom,
	shuffleOptions,
	type Question
} from './question-core.js';
import { parseQuestionInput } from './question-input.js';
import { probeArguments } from './question-fixtures.js';

const authored = [
	{ label: 'Mercury', value: 'm' },
	{ label: 'Venus', value: 'v' },
	{ label: 'Earth', value: 'e' }
];
const quizArguments = { ...probeArguments, options: authored, correctAnswer: 'v' };

function shuffledQuiz(id = 'q2'): Question {
	return parseQuestionInput('probe', quizArguments, id)!;
}

test('quiz_letters_follow_the_shuffled_display_order_and_map_back_to_authored_positions', () => {
	const question = shuffledQuiz();
	const displayed = question.options.map(({ value }) => value);
	expect(displayed).not.toEqual(['m', 'v', 'e']);
	expect(question.options).toEqual(
		shuffleOptions(
			authored.map((option) => ({ ...option, description: undefined })),
			seededRandom('q2')
		)
	);
	for (const [i, option] of question.options.entries()) {
		const position = question.optionOrder![String.fromCharCode(65 + i)]!;
		expect(authored[position - 1]!.value).toBe(option.value);
	}
});

test('the_saved_answer_carries_the_order_and_grading_ignores_letters', () => {
	const question = shuffledQuiz();
	const answer = buildAnswer(question, { values: ['v'] });
	expect(answer.option_order).toEqual(question.optionOrder);
	expect(answer.correct).toBe(true);
	expect(answeredOptionLetters(answer).get(answer.answers[0]!.index)).toBe(
		String.fromCharCode(64 + answer.answers[0]!.index)
	);
});

test('ask_options_keep_authored_order_and_other_still_saves_the_order', () => {
	const question = parseQuestionInput(
		'ask_user_question',
		{ question: 'Pick', options: authored },
		'a'
	)!;
	expect(question.optionOrder).toEqual({ A: 1, B: 2, C: 3 });
	expect(buildAnswer(question, { other: 'Mars' }).option_order).toEqual({ A: 1, B: 2, C: 3 });
});

test('multi_select_explain_text_and_oversized_questions_are_unlettered', () => {
	expect(
		parseQuestionInput('probe', { ...quizArguments, multiSelect: true, correctAnswer: ['v'] }, 'q')!
			.optionOrder
	).toBeUndefined();
	expect(
		parseQuestionInput('ask_user_question', {
			question: 'Pick',
			options: authored,
			multiSelect: 'true'
		})!.optionOrder
	).toBeUndefined();
	expect(
		parseQuestionInput('recall', { question: 'Why?', correctAnswer: 'Because' })!.optionOrder
	).toBeUndefined();
	expect(
		parseQuestionInput('ask_user_question', { question: 'Why?' })!.optionOrder
	).toBeUndefined();
	const many = (count: number) =>
		Array.from({ length: count }, (_, i) => ({ label: `Option ${i}`, value: `v${i}` }));
	const max = parseQuestionInput('ask_user_question', { question: 'Pick', options: many(26) })!;
	expect(displayedOptionLetter(max.optionOrder, 26)).toBe('Z');
	expect(displayedOptionLetter(max.optionOrder, 27)).toBeUndefined();
	expect(
		parseQuestionInput('ask_user_question', { question: 'Pick', options: many(27) })!.optionOrder
	).toBeUndefined();
	const unlettered = buildAnswer(parseQuestionInput('ask_user_question', { question: 'Why?' })!, {
		text: 'because'
	});
	expect('option_order' in unlettered).toBe(false);
});

test('older_answers_are_lettered_from_their_saved_rows_only_when_the_call_is_single_select_of_the_same_size', () => {
	const question = shuffledQuiz();
	const old = { ...buildAnswer(question, { values: ['v'] }), option_order: undefined };
	const source = parseQuestionInput('probe', quizArguments)!;
	expect([...answeredOptionLetters(old, source)]).toEqual([
		[1, 'A'],
		[2, 'B'],
		[3, 'C']
	]);
	expect(answeredOptionLetters(old).size).toBe(0);
	const multi = parseQuestionInput('probe', {
		...quizArguments,
		multiSelect: true,
		correctAnswer: ['v']
	})!;
	expect(answeredOptionLetters(old, multi).size).toBe(0);
	const shorter = parseQuestionInput('probe', { ...quizArguments, options: authored.slice(0, 2) })!;
	expect(answeredOptionLetters(old, shorter).size).toBe(0);
	const reordered = { ...old, options: old.options!.slice().reverse() };
	expect(answeredOptionLetters(reordered, source).size).toBe(0);
	expect(answeredOptionLetters({ ...old, dismissed: true }, source).size).toBe(0);
});

test('a_saved_order_letters_only_the_rows_it_maps', () => {
	const question = shuffledQuiz();
	const answer = { ...buildAnswer(question, { values: ['v'] }), option_order: { A: 3, B: 1 } };
	expect([...answeredOptionLetters(answer)]).toEqual([
		[1, 'A'],
		[2, 'B']
	]);
});
