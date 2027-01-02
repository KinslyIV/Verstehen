import { expect, test } from 'vitest';
import { measureRows } from './measure-rows.js';
import { ScrollView } from './scroll-view.js';

async function setup() {
	const viewport = document.createElement('div');
	viewport.style.cssText = 'height: 100px; overflow-y: auto;';
	const rows = Array.from({ length: 10 }, (_, index) => {
		const row = document.createElement('div');
		row.dataset.slot = 'message-scroller-item';
		row.style.containIntrinsicSize = 'auto 10rem';
		// Row 8 is eager and off-screen. Row 9 uses content visibility and is on-screen.
		if (index !== 8) row.style.contentVisibility = 'auto';
		const content = document.createElement('div');
		content.style.height = index % 2 ? '130.25px' : '550.75px';
		row.append(content);
		viewport.append(row);
		return row;
	});
	document.body.append(viewport);
	viewport.scrollTop = viewport.scrollHeight;
	await new Promise(requestAnimationFrame);
	await new Promise(requestAnimationFrame);
	viewport.scrollTop = viewport.scrollHeight;

	const view = new ScrollView();
	const noteScroll = () => view.noteScroll(viewport);
	const order: number[] = [];
	const observer = new MutationObserver((records) => {
		for (const { target } of records) {
			if (target instanceof HTMLDivElement && target.style.contentVisibility === 'visible') {
				order.push(rows.indexOf(target));
			}
		}
	});
	observer.observe(viewport, { subtree: true, attributeFilter: ['style'] });
	return { viewport, view, noteScroll, order, observer };
}

test('idle_measurement_starts_nearest_the_bottom_and_skips_eager_and_visible_rows', async () => {
	const { viewport, view, order, observer } = await setup();
	const estimatedHeight = viewport.scrollHeight;
	const lastRow = viewport.lastElementChild!;
	const top = lastRow.getBoundingClientRect().top;
	const stop = measureRows(viewport, view);
	try {
		await expect.poll(() => order.length).toBe(8);
		expect(viewport.scrollHeight).not.toBe(estimatedHeight);
		expect(Math.abs(lastRow.getBoundingClientRect().top - top)).toBeLessThan(1);
		expect(order).toEqual([7, 6, 5, 4, 3, 2, 1, 0]);
	} finally {
		stop();
		observer.disconnect();
		viewport.remove();
	}
});

test('idle_measurement_waits_while_the_learner_scrolls_and_then_resumes', async () => {
	const { viewport, view, noteScroll, order, observer } = await setup();
	await new Promise(requestAnimationFrame);
	viewport.addEventListener('scroll', noteScroll);
	viewport.scrollTop -= 5;
	await new Promise(requestAnimationFrame);
	const stop = measureRows(viewport, view);
	try {
		for (let frame = 0; frame < 20; frame++) {
			viewport.scrollTop -= 5;
			await new Promise(requestAnimationFrame);
		}
		expect(order).toEqual([]);
		await expect.poll(() => order.length).toBeGreaterThan(0);
	} finally {
		stop();
		observer.disconnect();
		viewport.remove();
	}
});

test('a_smooth_scroll_in_flight_pauses_measurement_even_while_autoscrolling', async () => {
	const { viewport, view, noteScroll, order, observer } = await setup();
	viewport.setAttribute('data-autoscrolling', '');
	noteScroll();
	expect(view.scrollPause).toBe(0);
	viewport.scrollTop -= 5;
	noteScroll();
	const stop = measureRows(viewport, view);
	try {
		expect(view.scrollPause).toBeGreaterThan(0);
		await expect.poll(() => order.length).toBe(8);
	} finally {
		stop();
		observer.disconnect();
		viewport.remove();
	}
});
