export const MIN_ZOOM = 0.25;
export const MAX_ZOOM = 5;
export const ZOOM_STEP = 1.25;
const INVERT_KEY = 'verstehen-pdf-invert';
const PAGE_PADDING = 32;

export const clampPage = (page: number, numPages: number) =>
	Math.min(Math.max(Math.round(page) || 1, 1), Math.max(numPages, 1));

export const clampZoom = (zoom: number) => Math.min(Math.max(zoom, MIN_ZOOM), MAX_ZOOM);

export const zoomIn = (zoom: number) => clampZoom(zoom * ZOOM_STEP);
export const zoomOut = (zoom: number) => clampZoom(zoom / ZOOM_STEP);

/** Where the learner is reading: how far down `page` the view's top is (0..1), and the page number shown. */
export type PdfPlace = { page: number; into: number; shown: number };

/** Scale at which a page of `pageWidth` points fills `containerWidth` minus padding. */
export const fitWidthScale = (containerWidth: number, pageWidth: number) =>
	clampZoom((containerWidth - PAGE_PADDING) / pageWidth);

export function loadInvert(): boolean {
	try {
		return localStorage.getItem(INVERT_KEY) === '1';
	} catch {
		return false;
	}
}

export function saveInvert(invert: boolean): void {
	try {
		localStorage.setItem(INVERT_KEY, invert ? '1' : '0');
	} catch {
		// Storage can be unavailable; the preference then lasts for this view only.
	}
}
