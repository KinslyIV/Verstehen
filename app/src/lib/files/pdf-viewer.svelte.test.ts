import '../../routes/layout.css';
import { beforeEach, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import PdfViewer from './pdf-viewer.svelte';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	readSessionFileBytes: vi.fn()
}));

const pageTexts = ['Intro needle alpha', 'Second page text', 'Third page needle'];

/** A minimal valid PDF: one line of Helvetica text per page and a bookmark per page 1 and 3. */
function buildPdf(): Uint8Array {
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
		const content = `BT /F1 24 Tf 50 700 Td (${text}) Tj ET`;
		add(
			`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 ${font} 0 R >> >> /Contents ${4 + index * 2} 0 R >>`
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

beforeEach(() => {
	vi.clearAllMocks();
	document.querySelector('style[data-pdf-test]')?.remove();
	document.head.insertAdjacentHTML(
		'beforeend',
		'<style data-pdf-test>body, body > div:not([style]) { height: 700px }</style>'
	);
	localStorage.removeItem('verstehen-pdf-invert');
	vi.mocked(api.readSessionFileBytes).mockResolvedValue(buildPdf());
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
	await screen.getByRole('button', { name: 'Zoom in' }).click();
	await expect.element(screen.getByTestId('pdf-zoom')).toHaveTextContent('125%');
	await screen.getByTestId('pdf-invert').click();
	await expect.element(screen.getByTestId('pdf-invert')).toHaveAttribute('aria-pressed', 'true');
	expect(localStorage.getItem('verstehen-pdf-invert')).toBe('1');
});

test('text_layer_geometry_scales_with_zoom', async () => {
	const screen = await mount({ zoom: 1 });
	const width = () =>
		screen.container
			.querySelector('[data-page-number="1"] .textLayer span')
			?.getBoundingClientRect().width ?? 0;
	await expect.poll(width, { timeout: 10_000 }).toBeGreaterThan(0);
	const before = width();
	await screen.getByRole('button', { name: 'Zoom in' }).click();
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
	vi.mocked(api.readSessionFileBytes).mockResolvedValue(new TextEncoder().encode('not a pdf'));
	const screen = await mount();
	await expect.element(screen.getByTestId('file-error')).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Retry' })).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Close tab' })).toBeVisible();
});
