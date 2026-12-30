import { ABORTED } from '#lib/abort.js';
import { beforeEach, expect, test, vi } from 'vitest';

const mocks = vi.hoisted(() => ({
	destroy: vi.fn(async () => {}),
	workerDestroy: vi.fn(),
	getDocument: vi.fn(),
	worker: {}
}));
vi.mock('pdfjs-dist/legacy/build/pdf.min.mjs', () => ({
	GlobalWorkerOptions: {},
	PDFWorker: class {
		destroy = mocks.workerDestroy;
		constructor() {
			mocks.worker = this;
		}
	},
	getDocument: mocks.getDocument
}));

beforeEach(() => {
	vi.clearAllMocks();
	mocks.getDocument.mockReturnValue({ promise: new Promise(() => {}), destroy: mocks.destroy });
});

test('aborting_while_the_document_is_loading_destroys_the_loading_task_and_worker', async () => {
	const { openPdfDocument } = await import('./pdf-loader.js');
	const controller = new AbortController();
	void openPdfDocument(new Uint8Array(), controller.signal);
	await vi.waitFor(() => expect(mocks.getDocument).toHaveBeenCalled());
	controller.abort(ABORTED);
	await vi.waitFor(() => expect(mocks.workerDestroy).toHaveBeenCalledTimes(1));
	expect(mocks.destroy).toHaveBeenCalledTimes(1);
});

test('url_loading_uses_credentials_and_range_fetching_with_an_owned_worker', async () => {
	const { openPdfDocument } = await import('./pdf-loader.js');
	const task = {
		promise: Promise.resolve({}),
		destroy: mocks.destroy
	};
	mocks.getDocument.mockReturnValue(task);
	await openPdfDocument('/api/files/sessions/s1/content?path=book.pdf');
	expect(mocks.getDocument).toHaveBeenCalledWith(
		expect.objectContaining({
			url: '/api/files/sessions/s1/content?path=book.pdf',
			disableAutoFetch: true,
			disableStream: true,
			withCredentials: true,
			worker: mocks.worker
		})
	);
	await task.destroy();
	await task.destroy();
	expect(mocks.destroy).toHaveBeenCalledTimes(1);
	expect(mocks.workerDestroy).toHaveBeenCalledTimes(1);
});

test('failed_loading_destroys_the_task_and_worker', async () => {
	const { openPdfDocument } = await import('./pdf-loader.js');
	mocks.getDocument.mockReturnValue({
		promise: Promise.reject(new Error('bad PDF')),
		destroy: mocks.destroy
	});
	await expect(openPdfDocument(new Uint8Array())).rejects.toThrow('bad PDF');
	expect(mocks.destroy).toHaveBeenCalledTimes(1);
	expect(mocks.workerDestroy).toHaveBeenCalledTimes(1);
});

test('aborting_an_open_document_also_destroys_its_worker', async () => {
	const { openPdfDocument } = await import('./pdf-loader.js');
	mocks.getDocument.mockReturnValue({ promise: Promise.resolve({}), destroy: mocks.destroy });
	const controller = new AbortController();
	await openPdfDocument(new Uint8Array(), controller.signal);
	controller.abort(ABORTED);
	await vi.waitFor(() => expect(mocks.workerDestroy).toHaveBeenCalledTimes(1));
});

test('synchronous_open_failure_destroys_the_worker', async () => {
	const { openPdfDocument } = await import('./pdf-loader.js');
	mocks.getDocument.mockImplementationOnce(() => {
		throw new Error('empty PDF');
	});
	await expect(openPdfDocument(new Uint8Array())).rejects.toThrow('empty PDF');
	expect(mocks.workerDestroy).toHaveBeenCalledTimes(1);
});
