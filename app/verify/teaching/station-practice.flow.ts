import { test, expect } from '../fixtures';
import { createSession } from '../compaction';
import type { Entry } from '../../src/lib/api/client';

test.use({ script: 'verify/scripts/station-practice.json' });

const tree = {
	nodes: [
		{ id: 'limits', title: 'Limits', summary: 'What a limit says about a function near a point.' },
		{ id: 'derivatives', title: 'Derivatives', summary: 'Rates of change from limits.' },
		{ id: 'integrals', title: 'Integrals', summary: 'Accumulation, taught next lesson.' }
	],
	edges: [
		{ from: 'limits', to: 'derivatives' },
		{ from: 'derivatives', to: 'integrals' }
	],
	version: 1
};
const quiz = (id: string, nodeId: string): Entry => ({
	kind: 'assistant',
	entry_id: id,
	stop_reason: 'stop',
	parts: [
		{ type: 'tool_call', tool_call_id: `${id}-quiz`, tool_name: 'quiz', arguments: { nodeId } }
	]
});
const planned: Entry[] = [
	{
		kind: 'assistant',
		entry_id: 'seed-plan-call',
		stop_reason: 'stop',
		parts: [{ type: 'tool_call', tool_call_id: 'plan', tool_name: 'plan_init', arguments: {} }]
	},
	{
		kind: 'tool_result',
		entry_id: 'seed-plan-result',
		tool_call_id: 'plan',
		tool_name: 'plan_init',
		text: 'Plan saved',
		is_error: false,
		details: { ok: true, tree }
	},
	quiz('seed-limits', 'limits'),
	quiz('seed-derivatives', 'derivatives')
];

test('station-practice', async ({ page, request, appendEntries, seedGraph }) => {
	const lesson = await createSession(request, 'Calculus basics');
	await appendEntries(lesson, planned);
	const idea = (id: string, name: string, statement: string, messageId: string) => ({
		id,
		name,
		statement,
		session: lesson,
		messageId
	});
	await seedGraph({
		nodes: [
			idea(
				'n_limit',
				'Limit',
				'A limit is the value a function approaches near a point.',
				'seed-limits'
			),
			idea(
				'n_continuity',
				'Continuity',
				'A function is continuous at $a$ when its limit there equals $f(a)$.',
				'seed-limits'
			),
			idea('n_power', 'Power rule', 'The derivative of $x^n$ is $n x^{n-1}$.', 'seed-derivatives'),
			idea('n_orphan', 'Orphan idea', 'Taught outside any station.', 'missing')
		],
		chains: []
	});

	// The sidebar button opens the page; a lesson plan lists its stations.
	await page.goto('/');
	const sidebarButton = page.getByTestId('sidebar-stations');
	await sidebarButton.click();
	await expect(page).toHaveURL(/\/stations$/);
	await expect(sidebarButton).toHaveAttribute('aria-current', 'page');
	await expect(page.getByRole('button', { name: 'Toggle right panel' })).toHaveCount(0);
	await expect(page.getByText('Choose a lesson plan.')).toBeVisible();
	await page.getByTestId('station-lesson').filter({ hasText: 'Calculus basics' }).click();
	await expect(page).toHaveURL(new RegExp(`/stations\\?session=${lesson}$`));
	await expect(page.getByTestId('stations-title')).toHaveText('Station Practice');
	await expect(page.getByTestId('station-plan-title')).toHaveText('Calculus basics');
	await expect(page.getByTestId('stations-progress')).toHaveText('0 of 3 stations practiced');
	const card = (title: string) => page.getByTestId('station-card').filter({ hasText: title });
	await expect(card('Limits').getByTestId('station-status')).toHaveText('Ready');
	await expect(card('Derivatives').getByTestId('station-status')).toHaveText('Ready');
	await expect(card('Integrals').getByTestId('station-status')).toHaveText('Upcoming');
	await expect(card('Integrals').getByTestId('station-practice')).toHaveCount(0);
	await expect(card('Not placed')).toContainText('1 idea');
	await expect(card('Not placed').getByTestId('station-practice')).toHaveCount(0);
	await card('Limits')
		.getByRole('button', { name: /Limits/ })
		.click();
	await expect(card('Limits')).toContainText('Continuity');
	await page.screenshot({ path: test.info().outputPath('before.png'), animations: 'disabled' });

	// Practice starts a linked session that poses a problem on the station's ideas.
	await card('Limits').getByTestId('station-practice').click();
	await expect(page).toHaveURL(/\/session\/(?!new)[^/]+$/);
	const limitsPractice = new URL(page.url()).pathname.split('/').at(-1)!;
	const dock = page.getByTestId('practice-dock');
	await expect(dock).toContainText('limit of');
	await expect(page.getByText('Practice: Limits').first()).toBeVisible();
	const field = dock.getByRole('textbox', { name: 'Your thinking' });
	await field.fill('The limit is 6 because $2x$ is continuous.');
	await expect(dock.getByRole('button', { name: 'Submit thinking' })).toBeEnabled();
	await field.press('Enter');
	await expect(page.getByTestId('conclude-outcome')).toHaveText('Solved');
	await expect(page.getByText('Nicely done.')).toBeVisible();
	const practiced = await (await request.get(`/api/sessions/${limitsPractice}`)).json();
	expect(practiced.title).toBe('Practice: Limits');

	// Leave enough content below the first problem to put it outside the bottom viewport.
	await page.getByTestId('next-problem').click();
	await expect(dock).toContainText('one-sided limits');
	await field.fill('The values on the left and right approach different limits. '.repeat(60));
	await field.press('Enter');
	await expect(page.getByText('Both sides checked.')).toBeVisible();

	// Back on the page the station is completed and its ideas show the solved count.
	await sidebarButton.click();
	await page.getByTestId('station-lesson').click();
	await expect(page.getByTestId('stations-progress')).toHaveText('1 of 3 stations practiced');
	await expect(card('Limits').getByTestId('station-status')).toHaveText('Completed');
	await expect(card('Limits').getByRole('button', { name: 'Practice again' })).toBeVisible();
	await card('Limits')
		.getByRole('button', { name: /Limits/ })
		.click();
	await expect(card('Limits').getByTestId('idea-solved')).toHaveText(['2×', '1×']);
	await expect(card('Limits').getByTestId('station-overview')).toContainText('2 problems');
	await expect(card('Limits').getByTestId('station-overview')).toContainText('last');
	const limitIdea = card('Limits').getByTestId('station-idea').first();
	await expect(limitIdea.getByTestId('idea-practice')).toContainText('Recall 1');
	await expect(limitIdea.getByTestId('idea-practice')).toContainText('Independent 1');
	await limitIdea.getByTestId('idea-history-toggle').click();
	await expect(limitIdea.getByTestId('idea-practice')).toContainText('With hints 1');
	const attempts = limitIdea.getByTestId('idea-attempt');
	await expect(attempts).toHaveCount(2);
	await expect(attempts.first()).toContainText('Discrimination');
	await expect(attempts.first()).toContainText('Hint R1');
	await page.screenshot({ path: test.info().outputPath('after.png'), animations: 'disabled' });

	// An attempt opens its original problem in the original session.
	await attempts.last().click();
	await expect(page).toHaveURL(new RegExp(`/session/${limitsPractice}\\?problem=`));
	const focused = page.locator('[data-problem-entry-id][data-focused]');
	await expect(focused).toContainText('State the limit');
	await expect(focused).toBeInViewport();
	await page.setViewportSize({ width: 1000, height: 640 });
	await expect(page.getByTestId('problem-card').last()).not.toBeInViewport();
	await expect(focused).toBeInViewport();
	await page.setViewportSize({ width: 1280, height: 720 });
	await expect(page.getByTestId('problem-card').last()).not.toBeInViewport();
	await expect(focused).toBeInViewport();
	await page.screenshot({ path: test.info().outputPath('attempt.png'), animations: 'disabled' });
	await sidebarButton.click();
	await page.getByTestId('station-lesson').click();

	// A started but unfinished practice session offers Resume.
	await card('Derivatives')
		.getByRole('button', { name: /Derivatives/ })
		.click();
	await expect(card('Derivatives').getByTestId('idea-solved')).toHaveText(['0×']);
	await card('Derivatives').getByTestId('station-practice').click();
	await expect(dock).toContainText('Differentiate');
	const practiceUrl = page.url();
	await sidebarButton.click();
	await page.getByTestId('station-lesson').click();
	await expect(card('Derivatives').getByTestId('station-status')).toHaveText('In progress · 0/1');
	await card('Derivatives').getByTestId('station-resume').click();
	await expect(page).toHaveURL(practiceUrl);
	await expect(dock).toContainText('Differentiate');

	const saved = await (await request.get(`/api/stations/${lesson}`)).json();
	expect(
		saved.stations.map((s: { status: string; resume_session_id: string | null }) => s.status)
	).toEqual(['completed', 'in_progress', 'upcoming']);
	expect(saved.not_placed.map((i: { id: string }) => i.id)).toEqual(['n_orphan']);

	// On the phone the list and the plan are separate screens.
	await page.setViewportSize({ width: 390, height: 844 });
	await page.goto(`/stations?session=${lesson}`);
	await expect(page.getByTestId('station-plan-title')).toBeVisible();
	await expect(page.getByTestId('station-lesson')).toBeHidden();
	await page.screenshot({ path: test.info().outputPath('phone.png'), animations: 'disabled' });
	await page.getByTestId('stations-back').click();
	await expect(page.getByTestId('station-lesson')).toBeVisible();
	await expect(page.getByTestId('station-plan-title')).toBeHidden();
});
