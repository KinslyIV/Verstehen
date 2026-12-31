import type { PDFPageProxy } from 'pdfjs-dist';

/** A rectangle on a page as fractions of its shown size, so it stays put at any zoom. */
export type AreaRect = { x: number; y: number; width: number; height: number };
export type PageArea = AreaRect & { page: number };
export type Point = { x: number; y: number };
export type Size = { width: number; height: number };
export type PageCrop = Size & { blob: Blob };

export const MIN_AREA_PX = 8;
export const MAX_CROP_SIDE = 1600;
export const MAX_CROP_DPI = 300;
/** PDF.js viewports at scale 1 have 72 pixels to the inch. */
const PDF_DPI = 72;

const fraction = (value: number, size: number) => Math.min(1, Math.max(0, value / size));

/** The rectangle between two points of a page of `size` pixels, clamped to its edges. */
export function areaBetween(from: Point, to: Point, size: Size): AreaRect {
	const [left, right] = [from.x, to.x].map((x) => fraction(x, size.width)).sort((a, b) => a - b);
	const [top, bottom] = [from.y, to.y].map((y) => fraction(y, size.height)).sort((a, b) => a - b);
	return { x: left, y: top, width: right - left, height: bottom - top };
}

/** Too small to be meant as a rectangle: a click, or a slip of the pointer. */
export const isTinyArea = (area: AreaRect, size: Size) =>
	area.width * size.width < MIN_AREA_PX || area.height * size.height < MIN_AREA_PX;

/** The render scale of a crop measured at scale 1: a long side near 1600 px, at most 300 dpi. */
export const cropScale = ({ width, height }: Size) =>
	Math.min(MAX_CROP_SIDE / Math.max(width, height), MAX_CROP_DPI / PDF_DPI);

/** Encodes at once: `toBlob` waits for idle time, seconds while a reply streams. */
function encodePng(canvas: HTMLCanvasElement): Blob {
	const [, base64] = canvas.toDataURL('image/png').split(',');
	if (!base64) throw new Error('The browser could not encode the picture.');
	const binary = atob(base64);
	const bytes = new Uint8Array(binary.length);
	for (let index = 0; index < binary.length; index++) bytes[index] = binary.charCodeAt(index);
	return new Blob([bytes], { type: 'image/png' });
}

/** Renders the area from the PDF itself, in its own colors on white, as a PNG. */
export async function renderPageArea(page: PDFPageProxy, area: AreaRect): Promise<PageCrop> {
	const full = page.getViewport({ scale: 1 });
	const scale = cropScale({ width: area.width * full.width, height: area.height * full.height });
	const canvas = document.createElement('canvas');
	const width = Math.max(1, Math.round(area.width * full.width * scale));
	const height = Math.max(1, Math.round(area.height * full.height * scale));
	canvas.width = width;
	canvas.height = height;
	const viewport = page.getViewport({
		scale,
		offsetX: -area.x * full.width * scale,
		offsetY: -area.y * full.height * scale
	});
	try {
		await page.render({ canvas, viewport, background: 'white' }).promise;
		return { blob: encodePng(canvas), width, height };
	} finally {
		canvas.width = 0;
		canvas.height = 0;
	}
}

/** Whether this browser can put a picture on the clipboard (not a plain HTTP page). */
export const canCopyPicture = () =>
	typeof ClipboardItem !== 'undefined' && typeof navigator.clipboard?.write === 'function';

/** Starts the clipboard write at once, within the click, and fills it with the picture when ready. */
export async function copyPicture(picture: Promise<Blob>): Promise<void> {
	return navigator.clipboard.write([new ClipboardItem({ 'image/png': picture })]);
}
