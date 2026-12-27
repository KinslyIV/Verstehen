import { expect, test } from 'vitest';
import '../../routes/layout.css';
import { render } from 'vitest-browser-svelte';
import { selectedText, selectionSource } from '#lib/sidechat/selection.js';
import AnsweredCard from './answered-card.svelte';
import { buildAnswer, dismissedAnswer } from './question-core.js';
import { parseQuestionInput } from './question-input.js';
import { probeArguments } from './question-fixtures.js';

for (const [values, verdict] of [
	[['two'], 'correct'],
	[['three'], 'incorrect']
] as const) {
	test(`quiz_card_shows_${verdict}_verdict_key_confidence_and_tucked_why`, async () => {
		const source = parseQuestionInput('probe', probeArguments)!;
		const screen = await render(AnsweredCard, {
			source,
			answer: buildAnswer(source, {
				values: [...values],
				confidence: 70
			})
		});
		await expect.element(screen.getByText(verdict, { exact: true })).toBeVisible();
		await expect.element(screen.getByLabelText('Correct option')).toBeVisible();
		await expect
			.element(screen.getByTestId('answered-confidence'))
			.toHaveTextContent('Your confidence 70%');
		await expect.element(screen.getByText(probeArguments.explanation)).not.toBeInTheDocument();
		await screen.getByRole('button', { name: 'Explanation' }).click();
		await expect.element(screen.getByText(probeArguments.explanation)).toBeVisible();
	});
}

test('dont_know_card_shows_the_key_without_confidence', async () => {
	const source = parseQuestionInput('probe', probeArguments)!;
	const screen = await render(AnsweredCard, {
		source,
		answer: buildAnswer(source, { dontKnow: true })
	});
	await expect.element(screen.getByText("didn't know", { exact: true })).toBeVisible();
	await expect.element(screen.getByLabelText('Correct option')).toBeVisible();
	await expect.element(screen.getByTestId('answered-confidence')).not.toBeInTheDocument();
});

test('recall_card_reveals_the_commitment_without_a_verdict', async () => {
	const source = parseQuestionInput('recall', {
		question: 'What is two plus two?',
		correctAnswer: 'Four'
	})!;
	const screen = await render(AnsweredCard, {
		source,
		answer: buildAnswer(source, { text: 'I think four.' })
	});
	await expect.element(screen.getByText('The answer:')).toBeVisible();
	await expect.element(screen.getByText('Four', { exact: true })).toBeVisible();
	await expect.element(screen.getByText('I think four.')).toBeVisible();
	await expect.element(screen.getByText(/^(correct|incorrect)$/)).not.toBeInTheDocument();
});

test('ask_card_quotes_other_and_tucks_the_learner_thinking', async () => {
	const source = parseQuestionInput('ask_user_question', {
		question: 'Preference?',
		options: probeArguments.options
	})!;
	const screen = await render(AnsweredCard, {
		source,
		answer: buildAnswer(source, { other: 'Five', thinking: 'One more.' })
	});
	await expect.element(screen.getByText('“Five”')).toBeVisible();
	await expect.element(screen.getByText('One more.')).not.toBeVisible();
	await screen.getByText('Your thinking').click();
	await expect.element(screen.getByText('One more.')).toBeVisible();
	await expect.element(screen.getByLabelText('Correct option')).not.toBeInTheDocument();
});

test('dismissed_card_displays_the_skipped_question', async () => {
	const screen = await render(AnsweredCard, {
		answer: dismissedAnswer('quiz', 'What is two plus two?')
	});
	await expect
		.element(screen.getByTestId('answered-card'))
		.toHaveTextContent('What is two plus two? — skipped');
});

test('selecting_why_or_committed_answer_quotes_the_tutor_explanation_without_ui_labels', async () => {
	const source = parseQuestionInput('probe', probeArguments)!;
	const screen = await render(AnsweredCard, {
		source,
		entryId: 'tutor-q1',
		answer: buildAnswer(source, { values: ['two'], confidence: 70 })
	});
	await screen.getByRole('button', { name: 'Explanation' }).click();
	const why = screen.getByTestId('answered-why').element();
	const selection = window.getSelection()!;
	selection.selectAllChildren(why);
	const found = selectionSource(selection, screen.container);
	expect(found?.entryId).toBe('tutor-q1');
	expect(selectedText(found!.range)).toBe(probeArguments.explanation);
	selection.removeAllRanges();
});

const tags = (container: HTMLElement) =>
	[...container.querySelectorAll('[data-testid="answered-option-tag"]')].map((tag) =>
		tag.textContent?.trim()
	);

test('a_wrong_answer_at_high_confidence_labels_the_pick_and_the_readable_correct_answer', async () => {
	const source = parseQuestionInput('probe', probeArguments)!;
	const screen = await render(AnsweredCard, {
		source,
		answer: buildAnswer(source, { values: ['three'], confidence: 100 })
	});
	expect(tags(screen.container)).toEqual(['Correct answer', 'Your answer']);
	const missed = screen.getByText('Two', { exact: true }).element().closest('.rounded-lg')!;
	expect(missed.className).not.toContain('text-muted-foreground');
	await expect.element(screen.getByLabelText('Incorrect selection')).toBeVisible();
	await expect
		.element(screen.getByTestId('answered-confidence'))
		.toHaveTextContent('Your confidence 100%');
});

test('a_partial_multi_select_labels_each_pick_and_each_missed_key', async () => {
	const source = parseQuestionInput('probe', {
		question: 'Which are even?',
		options: [
			{ label: 'Two', value: 'two' },
			{ label: 'Three', value: 'three' },
			{ label: 'Four', value: 'four' }
		],
		correctAnswer: ['two', 'four'],
		multiSelect: true,
		explanation: 'Both divide by two.'
	})!;
	const screen = await render(AnsweredCard, {
		source,
		answer: buildAnswer(source, { values: ['two', 'three'], confidence: 30 })
	});
	expect(tags(screen.container)).toEqual([
		'Your answer · correct',
		'Your answer',
		'Correct answer'
	]);
});

test('ungraded_and_unknown_answers_stay_neutral', async () => {
	const ask = parseQuestionInput('ask_user_question', {
		question: 'Preference?',
		options: probeArguments.options
	})!;
	const asked = await render(AnsweredCard, {
		source: ask,
		answer: buildAnswer(ask, { values: ['two'] })
	});
	expect(tags(asked.container)).toEqual(['Your answer']);
	expect(asked.container.querySelector('.text-destructive')).toBeNull();
	asked.unmount();

	const probe = parseQuestionInput('probe', probeArguments)!;
	const unknown = await render(AnsweredCard, {
		source: probe,
		answer: buildAnswer(probe, { dontKnow: true })
	});
	expect(tags(unknown.container)).toEqual(['Correct answer']);
	await expect.element(unknown.getByLabelText('Incorrect selection')).not.toBeInTheDocument();
});

test('withdrawn_recall_keeps_the_learner_response_and_labels_the_original_key', async () => {
	const source = parseQuestionInput('recall', {
		question: 'What is two plus two?',
		correctAnswer: 'Five'
	})!;
	const screen = await render(AnsweredCard, {
		source,
		answer: buildAnswer(source, { text: 'I think four.' }),
		correction: { reason: 'The key counted one extra.', correction: 'Four' }
	});
	await expect.element(screen.getByText('I think four.')).toBeVisible();
	await expect.element(screen.getByText('Assessment withdrawn')).toBeVisible();
	await expect.element(screen.getByText('Four', { exact: true })).toBeVisible();
	await expect.element(screen.getByText('The answer:')).not.toBeInTheDocument();
	await screen.getByText('Original answer key (withdrawn)').click();
	await expect.element(screen.getByText('Five', { exact: true })).toBeVisible();
});

test('narrow_option_rows_stack_the_answered_tag_below_the_label_so_text_is_not_squeezed', async () => {
	const source = parseQuestionInput('probe', {
		...probeArguments,
		options: [
			{ label: 'It can be arbitrarily worse than the optimal route', value: 'two' },
			{ label: 'It always finds the shortest route', value: 'three' }
		]
	})!;
	const screen = await render(AnsweredCard, {
		source,
		answer: buildAnswer(source, { values: ['two'], confidence: 90 })
	});
	const container = screen.container as HTMLElement;
	container.style.width = '300px';
	const tag = screen.getByTestId('answered-option-tag').element();
	const label = tag.previousElementSibling as HTMLElement;
	await expect.poll(() => label.getBoundingClientRect().width).toBeGreaterThan(180);
	expect(tag.getBoundingClientRect().top).toBeGreaterThanOrEqual(
		label.getBoundingClientRect().bottom - 1
	);

	container.style.width = '640px';
	await expect
		.poll(() => tag.getBoundingClientRect().left)
		.toBeGreaterThanOrEqual(label.getBoundingClientRect().right - 1);
});
