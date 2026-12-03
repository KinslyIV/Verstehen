import { expect, test, vi } from 'vitest';

const destroy = vi.fn();
vi.mock('pdfjs-dist/legacy/build/pdf.min.mjs', () => ({
	GlobalWorkerOptions: {},
	getDocument: () => ({ promise: new Promise(() => {}), destroy })
}));

test('aborting_while_the_document_is_loading_destroys_the_loading_task', async () => {
	const { openPdfDocument } = await import('./pdf-loader.js');
	const controller = new AbortController();
	void openPdfDocument(new Uint8Array(), controller.signal);
	await vi.waitFor(() => expect(destroy).not.toHaveBeenCalled());
	await new Promise((resolve) => setTimeout(resolve, 0));
	controller.abort();
	expect(destroy).toHaveBeenCalledTimes(1);
});
