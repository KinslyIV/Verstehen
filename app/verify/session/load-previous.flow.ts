import type { APIRequestContext, Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import type { Entry } from '../../src/lib/api/client';

test.use({ script: 'verify/scripts/health.json' });

const EXCHANGES = 60;
const lesson: Entry[] = Array.from({ length: EXCHANGES }, (_, i): Entry[] => [
	{ kind: 'user', entry_id: `u${i + 1}`, text: `Question number ${i + 1}: why does it hold?` },
	{
		kind: 'assistant',
		entry_id: `a${i + 1}`,
		stop_reason: 'stop',
		parts: [
			{
				type: 'text',
				text: `Reply number ${i + 1}. The slope is the rise over the run, so doubling both leaves it unchanged.`
			}
		]
	}
]).flat();

async function openLongLesson(
	page: Page,
	request: APIRequestContext,
	appendEntries: (sessionId: string, entries: Entry[]) => Promise<void>
) {
	const created = await request.post('/api/sessions', { data: { title: 'Slopes' } });
	const { id } = await created.json();
	await appendEntries(id, lesson);
	await page.goto(`/session/${id}`);
	await expect(page.getByText(`Reply number ${EXCHANGES}.`)).toBeInViewport();
}

const scrollToTop = (page: Page) =>
	page.getByLabel('Conversation').evaluate((viewport) => (viewport.scrollTop = 0));

test('load-previous', async ({ page, request, appendEntries }) => {
	await openLongLesson(page, request, appendEntries);
	const load = page.getByRole('button', { name: 'Load previous messages' });
	await expect(page.getByText('Question number 40:')).toHaveCount(0);

	await scrollToTop(page);
	const first = page.getByText('Question number 41:');
	await expect(load).toBeInViewport();
	await expect(first).toBeInViewport();
	const before = (await first.boundingBox())!;
	await page.screenshot({ path: test.info().outputPath('button.png'), animations: 'disabled' });

	// Loading adds older exchanges above without moving what is being read.
	await load.press('Enter');
	await expect(page.getByText('Question number 21:')).toHaveCount(1);
	await expect(page.getByText('Question number 20:')).toHaveCount(0);
	await expect(page.getByText('Previous messages loaded')).toHaveCount(1);
	expect(Math.abs((await first.boundingBox())!.y - before.y)).toBeLessThan(1);
	await page.screenshot({ path: test.info().outputPath('loaded.png'), animations: 'disabled' });

	// The rail keeps the whole lesson; a tick for an unloaded message loads it and jumps there.
	const rail = page.getByTestId('turn-minimap');
	await expect(rail.getByTestId('turn-tick')).toHaveCount(EXCHANGES);
	await rail.getByRole('button', { name: 'You: Question number 3:' }).click({ force: true });
	await expect(page.getByText('Question number 3:').first()).toBeInViewport();
	await expect(page.getByText('Question number 1:')).toHaveCount(0);
	await page.screenshot({ path: test.info().outputPath('jumped.png'), animations: 'disabled' });

	await load.press('Enter');
	await expect(page.getByText('Question number 1:')).toHaveCount(1);
	await expect(load).toHaveCount(0);
});

test.describe('on a phone', () => {
	test.use({ viewport: { width: 360, height: 780 }, hasTouch: true, isMobile: true });

	test('load-previous-phone', async ({ page, request, appendEntries }) => {
		await openLongLesson(page, request, appendEntries);
		await scrollToTop(page);
		const load = page.getByRole('button', { name: 'Load previous messages' });
		await expect(load).toBeInViewport();
		expect((await load.boundingBox())!.height).toBeGreaterThanOrEqual(44);
		await page.screenshot({ path: test.info().outputPath('phone.png'), animations: 'disabled' });
		await load.tap();
		await expect(page.getByText('Question number 21:')).toHaveCount(1);
	});
});
