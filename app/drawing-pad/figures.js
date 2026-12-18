import {
	CaptureUpdateAction,
	convertToExcalidrawElements,
	getCommonBounds
} from '@excalidraw/excalidraw';

const MAX_IMAGE_SIDE = 720;
const GAP = 64;

/** Excalidraw only reads base64 data URLs, and the desktop percent-encodes its SVGs. */
async function base64DataUrl(dataUrl, mimeType) {
	const comma = dataUrl.indexOf(',');
	if (dataUrl.slice(0, comma).endsWith(';base64')) return dataUrl;
	return blobToDataUrl(
		new Blob([decodeURIComponent(dataUrl.slice(comma + 1))], { type: mimeType })
	);
}

function blobToDataUrl(blob) {
	return new Promise((resolve, reject) => {
		const reader = new FileReader();
		reader.onload = () => resolve(reader.result);
		reader.onerror = () => reject(reader.error);
		reader.readAsDataURL(blob);
	});
}

function decodeSvgText(dataUrl) {
	const comma = dataUrl.indexOf(',');
	const raw = dataUrl.slice(comma + 1);
	if (!dataUrl.slice(0, comma).endsWith(';base64')) return decodeURIComponent(raw);
	const bytes = Uint8Array.from(atob(raw), (char) => char.charCodeAt(0));
	return new TextDecoder().decode(bytes);
}

const EXPLICIT_LENGTH = /^\s*\d+(?:\.\d+)?(?:px)?\s*$/i;

/** Excalidraw's normalizeSVG falls back to 50x50 when root width/height are missing or relative. */
function withSvgDimensions(svgText, size) {
	const doc = new DOMParser().parseFromString(svgText, 'image/svg+xml');
	const root = doc.documentElement;
	if (!root || root.nodeName.toLowerCase() !== 'svg') return svgText;
	const width = root.getAttribute('width') ?? '';
	const height = root.getAttribute('height') ?? '';
	if (EXPLICIT_LENGTH.test(width) && EXPLICIT_LENGTH.test(height)) return svgText;
	if (!EXPLICIT_LENGTH.test(width)) root.setAttribute('width', String(size.width));
	if (!EXPLICIT_LENGTH.test(height)) root.setAttribute('height', String(size.height));
	return new XMLSerializer().serializeToString(root);
}

async function imageSize(item, dataUrl) {
	if (item.width && item.height) return { width: item.width, height: item.height };
	const image = new Image();
	image.src = dataUrl;
	await image.decode();
	return { width: image.naturalWidth, height: image.naturalHeight };
}

/** A locked image, so drawing over it never moves it. */
async function imageFigure(item, mimeType, sourceUrl) {
	let dataURL = await base64DataUrl(sourceUrl, mimeType);
	const size = await imageSize(item, dataURL);
	if (mimeType === 'image/svg+xml' && size.width > 0 && size.height > 0) {
		const sized = withSvgDimensions(decodeSvgText(sourceUrl), size);
		dataURL = await blobToDataUrl(new Blob([sized], { type: mimeType }));
	}
	const scale = Math.min(1, MAX_IMAGE_SIDE / size.width, MAX_IMAGE_SIDE / size.height);
	const id = `desktop-${crypto.getRandomValues(new Uint32Array(4)).join('-')}`;
	const elements = convertToExcalidrawElements([
		{
			type: 'image',
			fileId: id,
			status: 'saved',
			x: 0,
			y: 0,
			width: size.width * scale,
			height: size.height * scale,
			locked: true
		}
	]);
	return { elements, files: [{ id, dataURL, mimeType, created: Date.now() }] };
}

const cleanBreaks = (text) => text.replace(/<br\s*\/?>/gi, '\n');

function normalizeDiagramLabels(elements) {
	return elements.map((element) => {
		let next = element;
		if (typeof next.text === 'string' && /<br\s*\/?>/i.test(next.text))
			next = { ...next, text: cleanBreaks(next.text) };
		if (next.label && typeof next.label.text === 'string' && /<br\s*\/?>/i.test(next.label.text))
			next = { ...next, label: { ...next.label, text: cleanBreaks(next.label.text) } };
		return next;
	});
}

/** Editable shapes, or null for math/unsupported diagrams that need the rendered SVG. */
async function editableDiagram(source) {
	if (source.includes('$$')) return null;
	try {
		const { parseMermaidToExcalidraw } = await import('@excalidraw/mermaid-to-excalidraw');
		const parsed = await parseMermaidToExcalidraw(source);
		const pictureOnly = parsed.elements.some((element) => element.type === 'image');
		if (!parsed.elements.length || pictureOnly) return null;
		return {
			elements: convertToExcalidrawElements(normalizeDiagramLabels(parsed.elements)),
			files: Object.values(parsed.files ?? {})
		};
	} catch {
		return null;
	}
}

/** Moves new elements right of what is on the canvas, or to its center when it is empty. */
function placed(elements, existing) {
	const [minX, minY, maxX, maxY] = getCommonBounds(elements);
	let dx = -(minX + maxX) / 2;
	let dy = -(minY + maxY) / 2;
	if (existing.length) {
		const [, top, right] = getCommonBounds(existing);
		dx = right + GAP - minX;
		dy = top - minY;
	}
	return elements.map((element) => ({ ...element, x: element.x + dx, y: element.y + dy }));
}

/** Adds a figure sent from the desktop beside the learner's strokes and scrolls to it. */
export async function addFigure(api, item) {
	const figure =
		item.kind === 'mermaid'
			? ((await editableDiagram(item.source)) ??
				(await imageFigure(item, 'image/svg+xml', item.svgDataUrl)))
			: await imageFigure(item, item.mimeType, item.dataUrl);
	const existing = api.getSceneElements();
	const added = placed(figure.elements, existing);
	if (figure.files.length) api.addFiles(figure.files);
	api.updateScene({
		elements: [...existing, ...added],
		captureUpdate: CaptureUpdateAction.IMMEDIATELY
	});
	api.scrollToContent(added, { fitToContent: true });
}
