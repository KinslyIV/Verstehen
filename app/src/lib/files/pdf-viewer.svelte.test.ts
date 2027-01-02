import '../../routes/layout.css';
import { afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest';
import { page, server, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import { drawingPad } from '#lib/plugins/drawing-pad-link.svelte.js';
import type { DrawingPadItem } from '#lib/plugins/types.js';
import PdfViewer from './pdf-viewer.svelte';
import { openPdfDocument } from './pdf-loader.js';
import { highlightPageMatches } from './pdf-search.js';

declare module 'vitest/browser' {
	interface BrowserCommands {
		refusePdf: (status: number) => Promise<void>;
	}
}

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	sessionFileContentUrl: vi.fn()
}));

const defaultTexts = ['Intro needle alpha', 'Second page text', 'Third page needle'];

/** A minimal valid PDF: one line of Helvetica text per page and a bookmark per page 1 and 3. */
function buildPdf(
	texts: string[] = defaultTexts,
	pageAttributes: string | ((index: number) => string) = '',
	contentOf = (text: string) => `BT /F1 24 Tf 50 700 Td (${text}) Tj ET`
): Uint8Array {
	const pageTexts = texts;
	const objects: string[] = [];
	const add = (body: string) => objects.push(body) && objects.length;
	const pageCount = pageTexts.length;
	const font = 3 + pageCount * 2;
	const outlines = font + 1;
	add(`<< /Type /Catalog /Pages 2 0 R /Outlines ${outlines} 0 R >>`);
	add(
		`<< /Type /Pages /Count ${pageCount} /Kids [${pageTexts.map((_, i) => `${3 + i * 2} 0 R`).join(' ')}] >>`
	);
	pageTexts.forEach((text, index) => {
		const content = contentOf(text);
		add(
			`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 ${font} 0 R >> >> /Contents ${4 + index * 2} 0 R ${typeof pageAttributes === 'function' ? pageAttributes(index) : pageAttributes} >>`
		);
		add(`<< /Length ${content.length} >>\nstream\n${content}\nendstream`);
	});
	add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>');
	add(`<< /Type /Outlines /First ${outlines + 1} 0 R /Last ${outlines + 2} 0 R /Count 2 >>`);
	add(`<< /Title (Intro) /Parent ${outlines} 0 R /Next ${outlines + 2} 0 R /Dest [3 0 R /Fit] >>`);
	add(
		`<< /Title (Closing) /Parent ${outlines} 0 R /Prev ${outlines + 1} 0 R /Dest [${3 + (pageCount - 1) * 2} 0 R /Fit] >>`
	);
	let text = '%PDF-1.4\n';
	const offsets = objects.map((body, index) => {
		const offset = text.length;
		text += `${index + 1} 0 obj\n${body}\nendobj\n`;
		return offset;
	});
	const xref = text.length;
	text += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
	for (const offset of offsets) text += `${String(offset).padStart(10, '0')} 00000 n \n`;
	text += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`;
	return new TextEncoder().encode(text);
}

const urls: string[] = [];
function pdfUrl(bytes: Uint8Array): string {
	const url = URL.createObjectURL(new Blob([new Uint8Array(bytes)]));
	urls.push(url);
	return url;
}

/** The first open makes Vite transform PDF.js's 1.3 MB worker, which takes seconds: no test waits on it. */
beforeAll(async () => {
	const warmed = await openPdfDocument(buildPdf());
	await warmed.loadingTask.destroy();
});

const closePads: (() => void)[] = [];
afterEach(() => {
	for (const close of closePads.splice(0)) close();
	window.getSelection()?.removeAllRanges();
	vi.restoreAllMocks();
	vi.unstubAllGlobals();
	for (const url of urls.splice(0)) URL.revokeObjectURL(url);
});

beforeEach(() => {
	vi.clearAllMocks();
	document.querySelector('style[data-pdf-test]')?.remove();
	document.head.insertAdjacentHTML(
		'beforeend',
		'<style data-pdf-test>body, body > div:not([style]) { height: 700px }</style>'
	);
	localStorage.removeItem('verstehen-pdf-invert');
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(pdfUrl(buildPdf()));
});

function mount(props: Partial<Parameters<typeof render<typeof PdfViewer>>[1]> = {}) {
	return render(PdfViewer, {
		sessionId: 's1',
		path: '/notes/book.pdf',
		onstatechange: vi.fn(),
		...props
	} as never);
}

test('pages_render_a_canvas_and_an_aligned_text_layer_with_page_numbers', async () => {
	const screen = await mount();
	const first = () => screen.container.querySelector('[data-page-number="1"]');
	await expect.poll(() => first()?.querySelector('canvas'), { timeout: 10_000 }).toBeTruthy();
	await expect
		.poll(() => first()?.querySelector('.textLayer span')?.textContent, { timeout: 10_000 })
		.toContain('Intro');
	expect(screen.container.querySelectorAll('[data-testid="pdf-page"]')).toHaveLength(3);
});

test('omitting_onaskpage_hides_the_ask_page_button', async () => {
	const screen = await mount();
	await expect.element(screen.getByTestId('pdf-page-input')).toBeVisible();
	await expect.element(screen.getByTestId('pdf-ask-page')).not.toBeInTheDocument();
});

test('jumping_to_a_page_and_asking_about_it_use_the_current_page', async () => {
	const onaskpage = vi.fn();
	const onstatechange = vi.fn();
	const screen = await mount({ onaskpage, onstatechange });
	await expect.element(screen.getByTestId('pdf-page-input')).toBeVisible();
	await screen.getByTestId('pdf-page-input').fill('3');
	await userEvent.keyboard('{Enter}');
	await expect.element(screen.getByTestId('pdf-ask-page')).toHaveTextContent('Ask p. 3');
	await screen.getByTestId('pdf-ask-page').click();
	expect(onaskpage).toHaveBeenCalledWith(3);
	expect(onstatechange).toHaveBeenCalledWith({ page: 3 });
});

test('zoom_and_invert_update_the_view_and_invert_persists', async () => {
	const screen = await mount({ zoom: 1 });
	await expect.element(screen.getByTestId('pdf-zoom')).toHaveTextContent('100%');
	await screen.getByTestId('pdf-zoom').click();
	await page.getByRole('button', { name: 'Zoom in' }).click();
	await expect.element(screen.getByTestId('pdf-zoom')).toHaveTextContent('125%');
	await page.getByTestId('pdf-invert').click();
	await expect.element(page.getByTestId('pdf-invert')).toHaveAttribute('aria-pressed', 'true');
	expect(localStorage.getItem('verstehen-pdf-invert')).toBe('1');
	await page.getByRole('button', { name: 'Reset zoom' }).click();
	await expect.element(screen.getByTestId('pdf-zoom')).toHaveTextContent('100%');
	await page.getByTestId('pdf-fit-width').click();
	await expect.element(page.getByTestId('pdf-fit-width')).toHaveAttribute('aria-pressed', 'true');
	await userEvent.keyboard('{Escape}');
	await expect.element(screen.getByTestId('pdf-zoom')).toHaveFocus();
});

test('text_layer_geometry_scales_with_zoom', async () => {
	const screen = await mount({ zoom: 1 });
	const width = () =>
		screen.container
			.querySelector('[data-page-number="1"] .textLayer span')
			?.getBoundingClientRect().width ?? 0;
	await expect.poll(width, { timeout: 10_000 }).toBeGreaterThan(0);
	const before = width();
	await screen.getByTestId('pdf-zoom').click();
	await page.getByRole('button', { name: 'Zoom in' }).click();
	await expect.element(screen.getByTestId('pdf-zoom')).toHaveTextContent('125%');
	await expect.poll(() => width() / before, { timeout: 10_000 }).toBeCloseTo(1.25, 1);
});

test('search_finds_matches_across_pages_and_jumps_between_them', async () => {
	const screen = await mount();
	await screen.getByTestId('pdf-search-toggle').click();
	await screen.getByTestId('pdf-search-input').fill('NEEDLE');
	await expect.element(screen.getByTestId('pdf-search-count')).toHaveTextContent('1 / 2');
	await expect.element(screen.getByTestId('pdf-viewer')).toHaveAttribute('data-page', '1');
	await screen.getByRole('button', { name: 'Next match' }).click();
	await expect.element(screen.getByTestId('pdf-search-count')).toHaveTextContent('2 / 2');
	await expect.element(screen.getByTestId('pdf-viewer')).toHaveAttribute('data-page', '3');
});

test('the_outline_lists_bookmarks_and_jumps_to_their_page', async () => {
	const screen = await mount();
	await expect.element(screen.getByTestId('pdf-outline-toggle')).toBeEnabled();
	await screen.getByTestId('pdf-outline-toggle').click();
	await screen.getByRole('button', { name: 'Closing' }).click();
	await expect.element(screen.getByTestId('pdf-viewer')).toHaveAttribute('data-page', '3');
});

test('a_damaged_pdf_shows_an_error_with_retry_and_close', async () => {
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(new TextEncoder().encode('not a pdf'))
	);
	const screen = await mount();
	await expect.element(screen.getByTestId('file-error')).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Retry' })).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Close tab' })).toBeVisible();
});

const spanRect = (screen: { container: Element }, page = 1) =>
	screen.container
		.querySelector(`[data-page-number="${page}"] .textLayer span`)
		?.getBoundingClientRect();

test('a_rotated_page_keeps_its_text_layer_inside_the_rotated_page', async () => {
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(buildPdf(['Rotated words'], '/Rotate 90'))
	);
	const screen = await mount({ zoom: 1 });
	const layer = () => screen.container.querySelector<HTMLElement>('.textLayer');
	await expect.poll(() => layer()?.querySelector('span'), { timeout: 10_000 }).toBeTruthy();
	expect(layer()?.dataset.mainRotation).toBe('90');
	expect(getComputedStyle(layer()!).transform).not.toBe('none');
	const page = screen.container.querySelector('[data-page-number="1"]')!.getBoundingClientRect();
	expect(page.width).toBeGreaterThan(page.height);
	const span = spanRect(screen)!;
	expect(span.left).toBeGreaterThanOrEqual(page.left - 1);
	expect(span.right).toBeLessThanOrEqual(page.right + 1);
	expect(span.top).toBeGreaterThanOrEqual(page.top - 1);
	expect(span.bottom).toBeLessThanOrEqual(page.bottom + 1);
});

test('a_user_unit_page_scales_its_text_layer_by_the_unit', async () => {
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(buildPdf(['Unit words'], '/UserUnit 2'))
	);
	const screen = await mount({ zoom: 1 });
	await expect.poll(() => spanRect(screen)?.width ?? 0, { timeout: 10_000 }).toBeGreaterThan(0);
	const layer = screen.container.querySelector<HTMLElement>('.textLayer')!;
	expect(layer.style.getPropertyValue('--total-scale-factor')).toBe('2');
	const page = screen.container.querySelector('[data-page-number="1"]')!.getBoundingClientRect();
	const span = spanRect(screen)!;
	expect(span.right).toBeLessThanOrEqual(page.right + 1);
	expect(span.width / page.width).toBeCloseTo(0.4, 0);
});

test('search_highlights_every_match_and_steps_between_matches_on_one_page', async () => {
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(
			buildPdf(
				['x'],
				'',
				() =>
					'BT /F1 24 Tf 50 700 Td (find me) Tj ET BT /F1 24 Tf 50 300 Td (then find me again) Tj ET'
			)
		)
	);
	const screen = await mount({ zoom: 1 });
	await screen.getByTestId('pdf-search-toggle').click();
	await screen.getByTestId('pdf-search-input').fill('find');
	await expect.element(screen.getByTestId('pdf-search-count')).toHaveTextContent('1 / 2');
	const active = () => screen.container.querySelector('[data-testid="pdf-search-active"]');
	await expect.poll(() => screen.container.querySelectorAll('mark.pdf-match').length).toBe(2);
	const first = active()!.getBoundingClientRect();
	await screen.getByRole('button', { name: 'Next match' }).click();
	await expect.element(screen.getByTestId('pdf-search-count')).toHaveTextContent('2 / 2');
	await expect.poll(() => active()?.getBoundingClientRect().top).toBeGreaterThan(first.top);
	expect(screen.container.querySelectorAll('mark.pdf-match-active')).toHaveLength(1);
	await screen.getByRole('button', { name: 'Close search' }).click();
	await expect.poll(() => screen.container.querySelectorAll('mark.pdf-match').length).toBe(0);
});

test('stepping_to_a_match_in_the_far_column_scrolls_it_into_horizontal_view', async () => {
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(
			buildPdf(
				['x'],
				'',
				() => 'BT /F1 24 Tf 50 700 Td (find) Tj ET BT /F1 24 Tf 480 700 Td (find) Tj ET'
			)
		)
	);
	const screen = await mount({ zoom: 3 });
	await screen.getByTestId('pdf-search-toggle').click();
	await screen.getByTestId('pdf-search-input').fill('find');
	await expect.element(screen.getByTestId('pdf-search-count')).toHaveTextContent('1 / 2');
	const scroller = screen.container.querySelector<HTMLElement>('[data-testid="pdf-scroller"]')!;
	await screen.getByRole('button', { name: 'Next match' }).click();
	await expect.element(screen.getByTestId('pdf-search-count')).toHaveTextContent('2 / 2');
	await expect.poll(() => scroller.scrollLeft).toBeGreaterThan(0);
	const mark = screen.container.querySelector('[data-testid="pdf-search-active"]')!;
	await expect
		.poll(() => {
			const rect = mark.getBoundingClientRect();
			const box = scroller.getBoundingClientRect();
			return rect.left >= box.left && rect.right <= box.right;
		})
		.toBe(true);
});

test('search_matches_text_whose_lowercase_depends_on_context_like_a_greek_final_sigma', () => {
	const layer = document.createElement('div');
	layer.innerHTML = '<span>ΛΟΓΟΣ</span>';
	document.body.append(layer);
	highlightPageMatches(layer, 'λογος', 0);
	expect(layer.querySelector('mark.pdf-match')?.textContent).toBe('ΛΟΓΟΣ');
	layer.remove();
});

test('search_highlights_correctly_when_lowercasing_expands_characters_like_turkish_i', () => {
	const layer = document.createElement('div');
	layer.innerHTML = `<span>${'İ '.repeat(5000)}İSTANBUL ΛΟΓΟΣ</span>`;
	document.body.append(layer);
	highlightPageMatches(layer, 'λογος', 0);
	expect(layer.querySelector('mark.pdf-match')?.textContent).toBe('ΛΟΓΟΣ');
	highlightPageMatches(layer, 'İSTANBUL', 0);
	expect(layer.querySelector('mark.pdf-match')?.textContent).toBe('İSTANBUL');
	layer.remove();
});

test('opening_a_long_pdf_fetches_only_nearby_pages_and_unloading_releases_canvases', async () => {
	const probe = await openPdfDocument(buildPdf());
	const getPage = vi.spyOn(Object.getPrototypeOf(probe), 'getPage');
	const pdfPage = await probe.getPage(1);
	const cleanup = vi.spyOn(Object.getPrototypeOf(pdfPage), 'cleanup');
	getPage.mockClear();
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(buildPdf(Array.from({ length: 30 }, (_, i) => `Page ${i + 1}`)))
	);
	vi.stubGlobal('devicePixelRatio', 4);
	const screen = await mount({ zoom: 1 });
	const canvas = () =>
		screen.container.querySelector<HTMLCanvasElement>('[data-page-number="1"] canvas');
	await expect.poll(() => canvas()?.width, { timeout: 10_000 }).toBe(1224);
	const firstCanvas = canvas()!;
	expect(getPage.mock.calls.every(([number]) => typeof number === 'number' && number < 10)).toBe(
		true
	);
	await screen.getByTestId('pdf-page-input').fill('25');
	await userEvent.keyboard('{Enter}');
	await expect.poll(() => firstCanvas.width).toBe(0);
	expect(firstCanvas.height).toBe(0);
	expect(cleanup).toHaveBeenCalled();
	await probe.loadingTask.destroy();
});

/** The page at the top of the view, and how far down that page the view's top edge is (0..1). */
function readingPlace(screen: { container: Element }) {
	const scroller = screen.container.querySelector<HTMLElement>('[data-testid="pdf-scroller"]')!;
	const top = scroller.getBoundingClientRect().top;
	const pages = [...screen.container.querySelectorAll<HTMLElement>('[data-page-number]')];
	const first = pages.find((page) => page.getBoundingClientRect().bottom > top)!;
	const box = first.getBoundingClientRect();
	return { page: Number(first.dataset.pageNumber), into: (top - box.top) / box.height };
}

const frames = (count = 4) =>
	new Promise<void>((done) => {
		const step = (left: number) =>
			left ? requestAnimationFrame(() => step(left - 1)) : setTimeout(done, 50);
		step(count);
	});

async function mountReadingPage79() {
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(buildPdf(Array.from({ length: 100 }, (_, i) => `Page ${i + 1}`)))
	);
	const onstatechange = vi.fn();
	const screen = await mount({ onstatechange });
	await expect.element(screen.getByTestId('pdf-page-input')).toBeVisible();
	await screen.getByTestId('pdf-page-input').fill('79');
	await userEvent.keyboard('{Enter}');
	const scroller = screen.container.querySelector<HTMLElement>('[data-testid="pdf-scroller"]')!;
	const pageHeight = screen.container
		.querySelector('[data-page-number="79"]')!
		.getBoundingClientRect().height;
	scroller.scrollTop += pageHeight * 0.4;
	await frames();
	return { screen, scroller, onstatechange, place: readingPlace(screen) };
}

const savedPages = (onstatechange: ReturnType<typeof vi.fn>) =>
	onstatechange.mock.calls.flatMap(([change]) => (change.page === undefined ? [] : [change.page]));

test('hiding_and_showing_the_viewer_keeps_the_same_place_on_the_page', async () => {
	const { screen, onstatechange, place } = await mountReadingPage79();
	expect(place.page).toBe(79);
	for (let round = 0; round < 2; round++) {
		screen.container.setAttribute('hidden', '');
		await frames();
		screen.container.removeAttribute('hidden');
		await frames();
		expect(readingPlace(screen).page).toBe(79);
		expect(readingPlace(screen).into).toBeCloseTo(place.into, 1);
	}
	expect(screen.container.querySelector('[data-testid="pdf-viewer"]')).toHaveAttribute(
		'data-page',
		'79'
	);
	expect(savedPages(onstatechange).at(-1)).toBe(79);
});

test('resizing_the_viewer_keeps_the_same_place_on_the_page', async () => {
	const { screen, onstatechange, place } = await mountReadingPage79();
	const host = screen.container as HTMLElement;
	for (const width of [500, 900, 340, 1100]) {
		host.style.cssText = `width: ${width}px; height: 700px`;
		await frames(8);
		expect(readingPlace(screen).page).toBe(79);
		expect(readingPlace(screen).into).toBeCloseTo(place.into, 1);
	}
	expect(savedPages(onstatechange).at(-1)).toBe(79);
});

test('a_resize_stretches_the_drawn_page_and_redraws_it_once_the_size_settles', async () => {
	const proxy = await pageProxyPrototype();
	const screen = await mount();
	const host = screen.container as HTMLElement;
	const first = () => host.querySelector<HTMLElement>('[data-page-number="1"]')!;
	const drawnWidth = (selector: string) =>
		first().querySelector(selector)!.getBoundingClientRect().width;
	await expect
		.poll(() => first().querySelector('.textLayer span'), { timeout: 10_000 })
		.toBeTruthy();
	await frames();
	const before = first().querySelector('canvas')!;
	const render = vi.spyOn(proxy, 'render');
	for (const width of [360, 320, 280]) {
		host.style.width = `${width}px`;
		await frames(2);
		const pageWidth = first().getBoundingClientRect().width;
		expect(first().querySelector('canvas')).toBe(before);
		expect(before.width).toBeGreaterThan(0);
		expect(Math.abs(drawnWidth('canvas') - pageWidth)).toBeLessThan(2);
		expect(Math.abs(drawnWidth('.textLayer') - pageWidth)).toBeLessThan(2);
	}
	expect(render).not.toHaveBeenCalled();
	await expect.poll(() => first().querySelector('canvas') !== before).toBe(true);
	expect(before.width).toBe(0);
	expect(first().querySelector('canvas')!.style.width).toBe(first().style.width);
	expect(first().querySelectorAll('canvas, .textLayer')).toHaveLength(2);
	await frames(8);
	expect(render.mock.calls.length).toBeLessThanOrEqual(3);
});

test('a_resize_keeps_a_rotated_text_layer_on_its_page', async () => {
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(buildPdf(defaultTexts, '/Rotate 90'))
	);
	const screen = await mount();
	const host = screen.container as HTMLElement;
	const first = () => host.querySelector<HTMLElement>('[data-page-number="1"]')!;
	await expect
		.poll(() => first().querySelector('.textLayer span'), { timeout: 10_000 })
		.toBeTruthy();
	await frames();
	host.style.width = '300px';
	await frames(2);
	const box = first().getBoundingClientRect();
	const layer = first().querySelector('.textLayer')!.getBoundingClientRect();
	for (const side of ['x', 'y', 'width', 'height'] as const)
		expect(Math.abs(layer[side] - box[side])).toBeLessThan(2);
});

test('a_kept_place_survives_pages_turning_out_shorter_than_the_first', async () => {
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(
			buildPdf(
				Array.from({ length: 12 }, (_, i) => `Page ${i + 1}`),
				(index) => (index ? '/CropBox [0 396 612 792]' : '')
			)
		)
	);
	const screen = await mount({ page: 6, place: { page: 6, into: 0.8, shown: 6 } });
	const pageEl = (number: number) =>
		screen.container.querySelector<HTMLElement>(`[data-page-number="${number}"]`)!;
	await expect
		.poll(() => pageEl(6)?.querySelector('.textLayer span'), { timeout: 10_000 })
		.toBeTruthy();
	await frames(8);
	expect(readingPlace(screen).page).toBe(6);
	expect(readingPlace(screen).into).toBeCloseTo(0.8, 1);
});

test('stepping_to_a_match_while_the_page_is_redrawn_moves_the_mark', async () => {
	const proxy = await pageProxyPrototype();
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(
			buildPdf(
				['x'],
				'',
				() =>
					'BT /F1 24 Tf 50 700 Td (find me) Tj ET BT /F1 24 Tf 50 300 Td (then find me again) Tj ET'
			)
		)
	);
	const screen = await mount();
	await screen.getByTestId('pdf-search-toggle').click();
	await screen.getByTestId('pdf-search-input').fill('find');
	await expect.poll(() => screen.container.querySelectorAll('mark.pdf-match').length).toBe(2);
	const active = () => screen.container.querySelector('[data-testid="pdf-search-active"]')!;
	const first = active();
	const redraw = vi
		.spyOn(proxy, 'render')
		.mockReturnValue({ promise: new Promise<void>(() => {}), cancel() {} } as never);
	(screen.container as HTMLElement).style.width = '360px';
	await expect.poll(() => redraw.mock.calls.length).toBe(1);
	const before = active().getBoundingClientRect().top;
	await screen.getByRole('button', { name: 'Next match' }).click();
	await expect.element(screen.getByTestId('pdf-search-count')).toHaveTextContent('2 / 2');
	await expect.poll(() => active().getBoundingClientRect().top).toBeGreaterThan(before);
	expect(active()).not.toBe(first);
});

test('a_page_scrolled_into_view_gets_its_text_layer_once_scrolling_pauses', async () => {
	const proxy = await pageProxyPrototype();
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(buildPdf(Array.from({ length: 30 }, (_, i) => `Page ${i + 1}`)))
	);
	const screen = await mount();
	const pageEl = (number: number) =>
		screen.container.querySelector<HTMLElement>(`[data-page-number="${number}"]`)!;
	await expect
		.poll(() => pageEl(1).querySelector('.textLayer span'), { timeout: 10_000 })
		.toBeTruthy();
	await frames();
	const opened = vi.spyOn(proxy, 'streamTextContent');
	const scroller = screen.container.querySelector<HTMLElement>('[data-testid="pdf-scroller"]')!;
	for (let step = 0; step < 24; step++) {
		scroller.scrollTop += pageEl(1).offsetHeight / 4;
		await new Promise((done) => setTimeout(done, 40));
	}
	const reached = Number(readingPlace(screen).page);
	expect(pageEl(reached + 1).querySelector('canvas')).toBeTruthy();
	expect(pageEl(reached + 1).querySelector('.textLayer span')).toBeNull();
	expect(opened).not.toHaveBeenCalled();
	pageEl(reached).dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
	await new Promise((done) => setTimeout(done));
	expect(opened).toHaveBeenCalled();
	await expect
		.poll(() => pageEl(reached + 1).querySelector('.textLayer span')?.textContent)
		.toContain('Page');
});

test('a_reopened_viewer_lands_at_the_place_kept_within_the_page', async () => {
	const onplacechange = vi.fn();
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(buildPdf(Array.from({ length: 10 }, (_, i) => `Page ${i + 1}`)))
	);
	const first = await mount({ onplacechange });
	await expect.element(first.getByTestId('pdf-page-input')).toBeVisible();
	await first.getByTestId('pdf-page-input').fill('5');
	await userEvent.keyboard('{Enter}');
	const scroller = first.container.querySelector<HTMLElement>('[data-testid="pdf-scroller"]')!;
	scroller.scrollTop += 300;
	await frames();
	const place = readingPlace(first);
	const kept = onplacechange.mock.calls.at(-1)![0];
	expect(kept.shown).toBe(place.page);
	await first.unmount();
	const second = await mount({ page: kept.shown, place: kept });
	await expect.element(second.getByTestId('pdf-page-input')).toBeVisible();
	await frames();
	expect(readingPlace(second).page).toBe(place.page);
	expect(readingPlace(second).into).toBeCloseTo(place.into, 2);
});

test('pages_with_different_dimensions_update_their_placeholder_when_rendered', async () => {
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(buildPdf(defaultTexts, (index) => (index === 1 ? '/Rotate 90' : '')))
	);
	const screen = await mount({ zoom: 1 });
	const second = () => screen.container.querySelector<HTMLElement>('[data-page-number="2"]');
	await expect.poll(() => second()?.querySelector('canvas'), { timeout: 10_000 }).toBeTruthy();
	await expect.poll(() => second()!.getBoundingClientRect().width).toBe(792);
	expect(second()!.getBoundingClientRect().height).toBe(612);
});

for (const [status, message] of [
	[403, 'That file cannot be read.'],
	[404, 'That file no longer exists.'],
	[413, 'That file is larger than 64 MiB.'],
	[415, 'Preview not supported for this file type.']
] as const) {
	test(`http_${status}_shows_a_clear_file_error`, async () => {
		await server.commands.refusePdf(status);
		vi.mocked(api.sessionFileContentUrl).mockReturnValue('/test-pdf-refused');
		const screen = await mount();
		await expect.element(screen.getByText(message, { exact: false })).toBeVisible();
	});
}

const surface = () => page.getByTestId('pdf-area-surface').first();
const rectangle = () => document.querySelector<HTMLElement>('[data-testid="pdf-area"]');

async function drag(from: { x: number; y: number }, to: { x: number; y: number }) {
	await userEvent.dragAndDrop(surface(), surface(), { sourcePosition: from, targetPosition: to });
}

/** Mounts, waits for page 1, and turns **Select area** on. */
async function mountSelecting(props: Parameters<typeof mount>[0] = {}) {
	const screen = await mount({ zoom: 1, ...props });
	await expect
		.poll(() => screen.container.querySelector('[data-page-number="1"] canvas'), {
			timeout: 10_000
		})
		.toBeTruthy();
	await screen.getByTestId('pdf-area-toggle').click();
	await expect
		.element(screen.getByTestId('pdf-area-toggle'))
		.toHaveAttribute('aria-pressed', 'true');
	return screen;
}

/** The rectangle as fractions of page 1, as it looks on screen. */
function drawnFractions() {
	const box = document.querySelector('[data-page-number="1"]')!.getBoundingClientRect();
	const drawn = rectangle()!.getBoundingClientRect();
	return [
		(drawn.left - box.left) / box.width,
		(drawn.top - box.top) / box.height,
		drawn.width / box.width,
		drawn.height / box.height
	];
}

function openPad() {
	const sent: Extract<DrawingPadItem, { kind: 'image' }>[] = [];
	closePads.push(
		drawingPad.register(async (item) => {
			sent.push(item as (typeof sent)[number]);
			return { clients: 1 };
		})
	);
	return sent;
}

/** The sent picture's size and a reader of the color at fractions of it. */
async function pictureOf(dataUrl: string) {
	const image = new Image();
	image.src = dataUrl;
	await image.decode();
	const canvas = document.createElement('canvas');
	canvas.width = image.naturalWidth;
	canvas.height = image.naturalHeight;
	const context = canvas.getContext('2d')!;
	context.drawImage(image, 0, 0);
	const colorAt = (x: number, y: number) =>
		[...context.getImageData(x * (canvas.width - 1), y * (canvas.height - 1), 1, 1).data].join();
	return { width: canvas.width, height: canvas.height, colorAt };
}

const RED = '255,0,0,255';
const WHITE = '255,255,255,255';

test('an_area_is_cropped_from_the_pdf_itself_at_any_zoom_and_with_invert_on', async () => {
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(buildPdf(['x'], '', () => '1 0 0 rg 0 0 306 792 re f'))
	);
	localStorage.setItem('verstehen-pdf-invert', '1');
	const sent = openPad();
	await mountSelecting({ zoom: 0.5 });
	await drag({ x: 31, y: 40 }, { x: 275, y: 158 });
	await page.getByRole('button', { name: 'Send to Drawing Pad' }).click();
	await expect.poll(() => sent.length, { timeout: 10_000 }).toBe(1);
	expect(sent[0]).toMatchObject({ kind: 'image', mimeType: 'image/png', label: 'book.pdf · p. 1' });
	const picture = await pictureOf(sent[0].dataUrl);
	// The long side is 1600 px although the page is shown only 306 px wide.
	expect(picture.width).toBe(1600);
	expect(picture.height).toBeCloseTo(1600 * (118 / 244), -1.5);
	expect([sent[0].width, sent[0].height]).toEqual([picture.width, picture.height]);
	expect(picture.colorAt(0.02, 0.5)).toBe(RED);
	expect(picture.colorAt(0.98, 0.5)).toBe(WHITE);
	await expect.element(page.getByText('Sent to pad')).toBeVisible();
	expect(rectangle()).not.toBeNull();
});

test('a_small_area_of_a_rotated_page_is_cropped_as_shown_at_no_more_than_300_dpi', async () => {
	vi.mocked(api.sessionFileContentUrl).mockReturnValue(
		pdfUrl(buildPdf(['x'], '/Rotate 90', () => '1 0 0 rg 0 0 40 60 re f'))
	);
	const sent = openPad();
	await mountSelecting();
	// `toBlob` encodes only when the browser is idle, which a busy lesson may never be.
	vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(() => {});
	await expect
		.poll(() => document.querySelector('[data-page-number="1"]')!.getBoundingClientRect().width)
		.toBe(792);
	await drag({ x: 1, y: 1 }, { x: 121, y: 81 });
	await page.getByRole('button', { name: 'Send to Drawing Pad' }).click();
	await expect.poll(() => sent.length, { timeout: 10_000 }).toBe(1);
	const picture = await pictureOf(sent[0].dataUrl);
	expect(picture.width).toBeCloseTo(120 * (300 / 72), -1);
	expect(picture.height).toBeCloseTo(80 * (300 / 72), -1);
	// The page's bottom-left 40 x 60 shows as 60 x 40 at the top left once rotated.
	expect(picture.colorAt(0.25, 0.25)).toBe(RED);
	expect(picture.colorAt(0.75, 0.25)).toBe(WHITE);
	expect(picture.colorAt(0.25, 0.75)).toBe(WHITE);
});

test('one_rectangle_follows_zoom_and_esc_clears_it_before_leaving_the_mode', async () => {
	const outer = vi.fn();
	window.addEventListener('keydown', outer);
	closePads.push(() => window.removeEventListener('keydown', outer));
	const screen = await mountSelecting({ onaskarea: vi.fn() });
	await drag({ x: 300, y: 300 }, { x: 400, y: 350 });
	await drag({ x: 200, y: 100 }, { x: 50, y: 40 });
	await expect.poll(() => document.querySelectorAll('[data-testid="pdf-area"]').length).toBe(1);
	const before = drawnFractions();
	expect(before[0]).toBeCloseTo(50 / 612, 2);
	expect(before[2]).toBeCloseTo(150 / 612, 2);

	await screen.getByTestId('pdf-zoom').click();
	await page.getByRole('button', { name: 'Zoom in' }).click();
	await expect.element(screen.getByTestId('pdf-zoom')).toHaveTextContent('125%');
	await userEvent.keyboard('{Escape}');
	drawnFractions().forEach((value, index) => expect(value).toBeCloseTo(before[index], 2));

	await surface().click({ position: { x: 20, y: 20 } });
	expect(rectangle()).toBeNull();
	await drag({ x: 50, y: 40 }, { x: 200, y: 100 });
	await screen.getByTestId('pdf-search-toggle').click();
	screen.getByTestId('pdf-viewer').element().focus();
	outer.mockClear();
	await userEvent.keyboard('{Escape}');
	expect(rectangle()).toBeNull();
	await expect.element(screen.getByTestId('pdf-area-surface').first()).toBeInTheDocument();
	await userEvent.keyboard('{Escape}');
	await expect.element(screen.getByTestId('pdf-area-surface')).not.toBeInTheDocument();
	await expect.element(screen.getByTestId('pdf-search-input')).toBeVisible();
	expect(outer).not.toHaveBeenCalled();
});

test('turning_select_area_off_clears_the_rectangle_and_on_drops_any_text_selection', async () => {
	const screen = await mount({ zoom: 1, onaskarea: vi.fn() });
	const span = () => screen.container.querySelector('.textLayer span');
	await expect.poll(span, { timeout: 10_000 }).toBeTruthy();
	window.getSelection()!.selectAllChildren(span()!);
	await screen.getByTestId('pdf-area-toggle').click();
	expect(window.getSelection()!.isCollapsed).toBe(true);
	expect(getComputedStyle(span()!).userSelect).toBe('none');
	await drag({ x: 50, y: 40 }, { x: 200, y: 100 });
	await expect.element(page.getByTestId('pdf-area-actions')).toBeVisible();
	await screen.getByTestId('pdf-area-toggle').click();
	await expect.element(page.getByTestId('pdf-area-actions')).not.toBeInTheDocument();
	await screen.getByTestId('pdf-area-toggle').click();
	expect(rectangle()).toBeNull();
});

test('the_area_bar_disables_with_the_reason_and_a_refusal_keeps_the_rectangle', async () => {
	const onaskarea = vi.fn();
	const onsidechatarea = vi
		.fn()
		.mockReturnValueOnce({ ok: false, reason: 'At most 5 images per message.' })
		.mockReturnValue({ ok: true, target: 'side-chat' });
	const screen = await mountSelecting({
		onaskarea,
		onsidechatarea,
		askAreaReason: 'Current model does not accept images'
	});
	await drag({ x: 50, y: 40 }, { x: 200, y: 100 });
	await expect.element(page.getByTestId('pdf-area-ask')).toBeDisabled();
	await expect
		.element(page.getByTestId('pdf-area-reason'))
		.toHaveTextContent('Current model does not accept images');
	await page.getByTestId('pdf-area-side-chat').click();
	await expect.element(page.getByRole('alert')).toHaveTextContent('At most 5 images per message.');
	expect(rectangle()).not.toBeNull();

	await page.getByTestId('pdf-area-side-chat').click();
	await expect.element(page.getByTestId('pdf-area-actions')).not.toBeInTheDocument();
	await expect
		.element(screen.getByTestId('pdf-area-toggle'))
		.toHaveAttribute('aria-pressed', 'false');
	const [picture, number] = onsidechatarea.mock.lastCall!;
	expect(picture).toBeInstanceOf(File);
	expect([picture.type, picture.name, number]).toEqual(['image/png', 'page-1-area.png', 1]);
	expect(onaskarea).not.toHaveBeenCalled();
});

test('the_area_bar_stays_inside_the_scroller_and_hides_while_text_is_selected', async () => {
	await mountSelecting({ onaskarea: vi.fn(), onsidechatarea: vi.fn() });
	await drag({ x: 2, y: 2 }, { x: 40, y: 30 });
	const bar = () => document.querySelector('[data-testid="pdf-area-actions"]')!;
	const inside = () => {
		const box = bar().getBoundingClientRect();
		const view = document.querySelector('[data-testid="pdf-scroller"]')!.getBoundingClientRect();
		return (
			box.left >= view.left &&
			box.right <= view.right &&
			box.top >= view.top &&
			box.bottom <= view.bottom
		);
	};
	await expect.poll(inside).toBe(true);
	document.querySelector('[data-testid="pdf-scroller"]')!.scrollTop = 900;
	await expect.poll(inside).toBe(true);
	const words = document.createElement('p');
	words.textContent = 'Lesson words';
	document.body.append(words);
	window.getSelection()!.selectAllChildren(words);
	await expect.element(page.getByTestId('pdf-area-actions')).not.toBeInTheDocument();
	window.getSelection()!.removeAllRanges();
	await expect.element(page.getByTestId('pdf-area-actions')).toBeVisible();
	words.remove();
});

/** The page proxy class, to step into the next render the viewer starts. */
async function pageProxyPrototype() {
	const probe = await openPdfDocument(buildPdf());
	const prototype = Object.getPrototypeOf(await probe.getPage(1));
	await probe.loadingTask.destroy();
	return prototype as {
		render: (...args: unknown[]) => { promise: Promise<void> };
		streamTextContent: () => ReadableStream;
	};
}

test('without_ask_or_side_chat_the_toggle_offers_copy_and_the_pad_only_when_it_is_open', async () => {
	const screen = await mount({ zoom: 1 });
	await expect.element(screen.getByTestId('pdf-page-input')).toBeVisible();
	await screen.getByTestId('pdf-area-toggle').click();
	await drag({ x: 50, y: 40 }, { x: 200, y: 100 });
	await expect.element(page.getByTestId('pdf-area-copy')).toBeVisible();
	await expect.element(page.getByTestId('send-to-pad')).not.toBeInTheDocument();
	await expect.element(page.getByTestId('pdf-area-ask')).not.toBeInTheDocument();
	await expect.element(page.getByTestId('pdf-area-side-chat')).not.toBeInTheDocument();
	openPad();
	await expect.element(page.getByRole('button', { name: 'Send to Drawing Pad' })).toBeVisible();
});

test('without_an_image_clipboard_copy_is_hidden_and_the_toggle_needs_a_drawing_pad', async () => {
	vi.stubGlobal('ClipboardItem', undefined);
	const screen = await mount({ zoom: 1 });
	await expect.element(screen.getByTestId('pdf-page-input')).toBeVisible();
	await expect.element(screen.getByTestId('pdf-area-toggle')).not.toBeInTheDocument();
	openPad();
	await screen.getByTestId('pdf-area-toggle').click();
	await drag({ x: 50, y: 40 }, { x: 200, y: 100 });
	await expect.element(page.getByRole('button', { name: 'Send to Drawing Pad' })).toBeVisible();
	await expect.element(page.getByTestId('pdf-area-copy')).not.toBeInTheDocument();
});

/** Replaces the clipboard write; each picture it is given is read when the crop has rendered. */
function captureClipboard(outcome: 'accept' | 'refuse' | 'fail' = 'accept') {
	const written: Blob[] = [];
	const write = vi.spyOn(navigator.clipboard, 'write').mockImplementation(async (items) => {
		if (outcome === 'refuse') throw new DOMException('Denied', 'NotAllowedError');
		if (outcome === 'fail') throw new Error('Disk full');
		written.push(await items[0].getType('image/png'));
	});
	return { written, write };
}

test('copy_puts_the_crop_on_the_clipboard_as_a_png_and_keeps_the_rectangle', async () => {
	const { written } = captureClipboard();
	const onaskarea = vi.fn();
	const screen = await mountSelecting({ onaskarea });
	await drag({ x: 31, y: 40 }, { x: 275, y: 158 });
	const copy = page.getByTestId('pdf-area-copy');
	await expect.element(copy).toHaveTextContent('Copy');
	await copy.click();
	await expect.element(copy).toHaveTextContent('Copied');
	expect(written).toHaveLength(1);
	expect(written[0].type).toBe('image/png');
	const picture = await createImageBitmap(written[0]);
	// At most 300 dpi: 244 shown pixels become 244 * 300 / 72.
	expect(picture.width).toBeCloseTo(244 * (300 / 72), -1);
	expect(picture.height).toBeCloseTo(118 * (300 / 72), -1);
	expect(rectangle()).not.toBeNull();
	await expect
		.element(screen.getByTestId('pdf-area-toggle'))
		.toHaveAttribute('aria-pressed', 'true');
	expect(onaskarea).not.toHaveBeenCalled();
});

test('copy_starts_the_clipboard_write_within_the_click_before_the_crop_is_rendered', async () => {
	const prototype = await pageProxyPrototype();
	const render = prototype.render;
	const { written, write } = captureClipboard();
	await mountSelecting();
	await drag({ x: 40, y: 70 }, { x: 250, y: 110 });
	let release = () => {};
	const held = new Promise<void>((resolve) => (release = resolve));
	const rendering = vi.fn();
	vi.spyOn(prototype, 'render').mockImplementationOnce(function (this: unknown, ...args) {
		rendering();
		const task = render.apply(this, args);
		return { promise: task.promise.then(() => held) };
	});
	await page.getByTestId('pdf-area-copy').click();
	await expect.poll(() => rendering.mock.calls.length).toBe(1);
	expect(write).toHaveBeenCalledTimes(1);
	expect(written).toHaveLength(0);
	release();
	await expect.element(page.getByTestId('pdf-area-copy')).toHaveTextContent('Copied');
	expect(written).toHaveLength(1);
});

test('a_clipboard_write_the_browser_does_not_allow_says_so_and_keeps_the_rectangle', async () => {
	captureClipboard('refuse');
	await mountSelecting();
	await drag({ x: 40, y: 70 }, { x: 250, y: 110 });
	await page.getByTestId('pdf-area-copy').click();
	await expect
		.element(page.getByRole('alert'))
		.toHaveTextContent('Your browser or system did not allow copying the picture.');
	await expect.element(page.getByTestId('pdf-area-copy')).toHaveTextContent('Copy');
	expect(rectangle()).not.toBeNull();
});

test('another_clipboard_failure_keeps_the_generic_message', async () => {
	captureClipboard('fail');
	await mountSelecting();
	await drag({ x: 40, y: 70 }, { x: 250, y: 110 });
	await page.getByTestId('pdf-area-copy').click();
	await expect
		.element(page.getByRole('alert'))
		.toHaveTextContent('The picture could not be copied. Try again.');
	expect(rectangle()).not.toBeNull();
});

test('a_crop_failing_after_the_clipboard_refused_the_write_is_not_an_unhandled_rejection', async () => {
	const prototype = await pageProxyPrototype();
	captureClipboard('refuse');
	const unhandled = vi.fn();
	const listen = (event: PromiseRejectionEvent) => unhandled(event.reason);
	window.addEventListener('unhandledrejection', listen);
	try {
		await mountSelecting();
		await drag({ x: 40, y: 70 }, { x: 250, y: 110 });
		vi.spyOn(prototype, 'render').mockImplementationOnce(() => ({
			promise: new Promise<void>((_, reject) =>
				setTimeout(() => reject(new Error('no canvas')), 150)
			)
		}));
		await page.getByTestId('pdf-area-copy').click();
		await expect
			.element(page.getByRole('alert'))
			.toHaveTextContent('Your browser or system did not allow copying the picture.');
		await new Promise((resolve) => setTimeout(resolve, 500));
		expect(unhandled).not.toHaveBeenCalled();
	} finally {
		window.removeEventListener('unhandledrejection', listen);
	}
});

test('a_crop_that_cannot_be_rendered_for_copy_says_so_and_copies_nothing', async () => {
	const prototype = await pageProxyPrototype();
	const { written } = captureClipboard();
	await mountSelecting();
	await drag({ x: 40, y: 70 }, { x: 250, y: 110 });
	vi.spyOn(prototype, 'render').mockImplementationOnce(() => {
		throw new Error('no canvas');
	});
	await page.getByTestId('pdf-area-copy').click();
	await expect
		.element(page.getByRole('alert'))
		.toHaveTextContent('That area could not be captured. Try again.');
	expect(written).toHaveLength(0);
});

test('a_crop_survives_its_page_being_unloaded_and_rendered_again_meanwhile', async () => {
	const prototype = await pageProxyPrototype();
	const render = prototype.render;
	const sent = openPad();
	const screen = await mountSelecting();
	await drag({ x: 40, y: 70 }, { x: 250, y: 110 });
	await screen.getByTestId('pdf-zoom').click();
	const zoom = page.getByRole('button', { name: 'Zoom in' });
	await expect.element(zoom).toBeVisible();
	const zoomButton = zoom.element() as HTMLElement;
	vi.spyOn(prototype, 'render').mockImplementationOnce(function (this: unknown, ...args) {
		const task = render.apply(this, args);
		zoomButton.click();
		return task;
	});
	document.querySelector<HTMLElement>('[aria-label="Send to Drawing Pad"]')!.click();
	await expect.poll(() => sent.length, { timeout: 10_000 }).toBe(1);
	await expect.element(screen.getByTestId('pdf-zoom')).toHaveTextContent('125%');
	const picture = await pictureOf(sent[0].dataUrl);
	expect(picture.width).toBeCloseTo(210 * (300 / 72), -1);
	await expect
		.poll(() => screen.container.querySelector('[data-page-number="1"] .textLayer span'), {
			timeout: 10_000
		})
		.toBeTruthy();
});

test('esc_from_a_focused_area_button_keeps_focus_in_the_viewer_and_stops_the_pad_picture', async () => {
	const prototype = await pageProxyPrototype();
	const render = prototype.render;
	const sent = openPad();
	const screen = await mountSelecting();
	await drag({ x: 40, y: 70 }, { x: 250, y: 110 });
	let release = () => {};
	const held = new Promise<void>((resolve) => (release = resolve));
	const cropping = vi.fn();
	vi.spyOn(prototype, 'render').mockImplementationOnce(function (this: unknown, ...args) {
		cropping();
		const task = render.apply(this, args);
		return { promise: task.promise.then(() => held) };
	});
	const send = page.getByRole('button', { name: 'Send to Drawing Pad' });
	(send.element() as HTMLElement).focus();
	await userEvent.keyboard('{Enter}');
	await expect.poll(() => cropping.mock.calls.length).toBe(1);
	await expect.element(send).toBeDisabled();
	await userEvent.keyboard('{Escape}');
	expect(rectangle()).toBeNull();
	release();

	// Only the area drawn afterwards arrives, so the cancelled one never did.
	await drag({ x: 40, y: 70 }, { x: 140, y: 110 });
	await send.click();
	await expect.poll(() => sent.length, { timeout: 10_000 }).toBe(1);
	expect((await pictureOf(sent[0].dataUrl)).width).toBeCloseTo(100 * (300 / 72), -1);

	(send.element() as HTMLElement).focus();
	await userEvent.keyboard('{Escape}');
	await expect.element(screen.getByTestId('pdf-viewer')).toHaveFocus();
	await userEvent.keyboard('{Escape}');
	await expect.element(surface()).not.toBeInTheDocument();
	expect(sent).toHaveLength(1);
});

test('a_crop_that_cannot_be_rendered_says_so_and_keeps_the_rectangle', async () => {
	const prototype = await pageProxyPrototype();
	const onaskarea = vi.fn();
	await mountSelecting({ onaskarea });
	await drag({ x: 40, y: 70 }, { x: 250, y: 110 });
	vi.spyOn(prototype, 'render').mockImplementationOnce(() => {
		throw new Error('no canvas');
	});
	await page.getByTestId('pdf-area-ask').click();
	await expect
		.element(page.getByRole('alert'))
		.toHaveTextContent('That area could not be captured. Try again.');
	expect(rectangle()).not.toBeNull();
	expect(onaskarea).not.toHaveBeenCalled();
});

test('ctrl_f_opens_the_pdf_search_and_ctrl_shift_f_is_left_to_the_session_search', async () => {
	const screen = await mount({ zoom: 1 });
	await expect.element(screen.getByTestId('pdf-viewer')).toBeVisible();
	const viewer = screen.getByTestId('pdf-viewer').element() as HTMLElement;
	const press = (shiftKey: boolean) => {
		const event = new KeyboardEvent('keydown', {
			key: shiftKey ? 'F' : 'f',
			ctrlKey: true,
			shiftKey,
			bubbles: true,
			cancelable: true
		});
		viewer.dispatchEvent(event);
		return event.defaultPrevented;
	};
	expect(press(true)).toBe(false);
	await expect.element(screen.getByTestId('pdf-search-input')).not.toBeInTheDocument();
	expect(press(false)).toBe(true);
	await expect.element(screen.getByTestId('pdf-search-input')).toBeVisible();
});
