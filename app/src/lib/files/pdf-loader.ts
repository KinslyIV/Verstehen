import type { PDFDocumentLoadingTask, PDFDocumentProxy } from 'pdfjs-dist';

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

/** Opens a PDF; aborting the signal destroys the loading task, even while it is still pending. */
export async function openPdfDocument(
	source: string | Uint8Array,
	signal?: AbortSignal
): Promise<PDFDocumentProxy> {
	const pdfjs = await loadPdfJs();
	signal?.throwIfAborted();
	const worker = new pdfjs.PDFWorker();
	let task: PDFDocumentLoadingTask;
	try {
		task = pdfjs.getDocument({
			...(typeof source === 'string'
				? { url: source, disableAutoFetch: true, disableStream: false, withCredentials: true }
				: { data: source }),
			worker,
			cMapUrl: '/pdfjs/cmaps/',
			cMapPacked: true,
			standardFontDataUrl: '/pdfjs/standard_fonts/',
			iccUrl: '/pdfjs/iccs/',
			wasmUrl: '/pdfjs/wasm/'
		});
	} catch (cause) {
		worker.destroy();
		throw cause;
	}

	const destroyTask = task.destroy.bind(task);
	let destruction: Promise<void> | undefined;
	task.destroy = () => {
		destruction ??= (async () => {
			signal?.removeEventListener('abort', abort);
			try {
				await destroyTask();
			} finally {
				worker.destroy();
			}
		})();
		return destruction;
	};
	const abort = () => void task.destroy().catch(() => {});
	signal?.addEventListener('abort', abort, { once: true });
	try {
		const document = await task.promise;
		signal?.throwIfAborted();
		return document;
	} catch (cause) {
		await task.destroy();
		throw cause;
	}
}
