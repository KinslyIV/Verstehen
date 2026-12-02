import type { PDFDocumentProxy } from 'pdfjs-dist';

export type OutlineItem = {
	title: string;
	dest: string | unknown[] | null;
	items: OutlineItem[];
};

export type PdfJs = typeof import('pdfjs-dist');

let loading: Promise<PdfJs> | undefined;

/** Loads the legacy PDF.js build (QtWebEngine 140 lacks newer APIs) on first use only. */
export function loadPdfJs(): Promise<PdfJs> {
	loading ??= import('pdfjs-dist/legacy/build/pdf.min.mjs').then((pdfjs) => {
		pdfjs.GlobalWorkerOptions.workerSrc = new URL(
			'pdfjs-dist/legacy/build/pdf.worker.min.mjs',
			import.meta.url
		).href;
		return pdfjs;
	});
	return loading;
}

export async function openPdfDocument(data: Uint8Array): Promise<PDFDocumentProxy> {
	const pdfjs = await loadPdfJs();
	return pdfjs.getDocument({
		data,
		cMapUrl: '/pdfjs/cmaps/',
		cMapPacked: true,
		standardFontDataUrl: '/pdfjs/standard_fonts/',
		iccUrl: '/pdfjs/iccs/',
		wasmUrl: '/pdfjs/wasm/'
	}).promise;
}
