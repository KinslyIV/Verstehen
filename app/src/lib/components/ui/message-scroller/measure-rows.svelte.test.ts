import { afterEach, expect, test, vi } from 'vitest';
import { measureRows } from './measure-rows';

const ROW_HEIGHT = 900;

function transcript(rows: number): HTMLElement {
	const viewport = document.createElement('div');
	viewport.style.cssText = 'height: 400px; overflow: auto';
	for (let i = 0; i < rows; i++) {
		const row = document.createElement('div');
		row.dataset.slot = 'message-scroller-item';
		row.style.cssText = 'content-visibility: auto; contain-intrinsic-size: auto 160px';
		row.innerHTML = `<div style="height: ${ROW_HEIGHT}px"></div>`;
		viewport.append(row);
	}
	document.body.append(viewport);
	return viewport;
}

async function settled(viewport: HTMLElement): Promise<void> {
	const rows = viewport.querySelectorAll<HTMLElement>('[data-slot=message-scroller-item]');
	await expect.poll(() => [...rows].every((row) => !row.style.contentVisibility)).toBe(true);
	await new Promise((done) => setTimeout(done, 300));
}

afterEach(() => {
	vi.unstubAllGlobals();
	document.body.replaceChildren();
});

test.each(['idle callback', 'timer'])(
	'off_screen_rows_take_their_real_height_once_measured_with_%s',
	async (scheduler) => {
		if (scheduler === 'timer') {
			vi.stubGlobal('requestIdleCallback', undefined);
			vi.stubGlobal('cancelIdleCallback', undefined);
		}
		const viewport = transcript(12);
		expect(viewport.scrollHeight).toBeLessThan(12 * ROW_HEIGHT);
		const stop = measureRows(viewport);
		try {
			await expect.poll(() => viewport.scrollHeight, { timeout: 5_000 }).toBe(12 * ROW_HEIGHT);
			await settled(viewport);
			expect(viewport.scrollHeight).toBe(12 * ROW_HEIGHT);
		} finally {
			stop();
		}
	}
);

test('stopping_restores_rows_that_were_being_drawn', async () => {
	const viewport = transcript(12);
	const stop = measureRows(viewport);
	await expect
		.poll(() => viewport.querySelector<HTMLElement>('[style*="visible"]') !== null)
		.toBe(true);
	stop();
	expect(viewport.querySelector('[style*="content-visibility: visible"]')).toBeNull();
});
