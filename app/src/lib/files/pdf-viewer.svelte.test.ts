import '../../routes/layout.css';
import { afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest';
import { page, server, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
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

afterEach(() => {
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
	const scroller =
		screen.container.querySelector<HTMLElement>('[data-page-number="1"]')!.parentElement!
			.parentElement!;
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
