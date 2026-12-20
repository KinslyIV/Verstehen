import { on } from 'svelte/events';

interface View {
	x: number;
	y: number;
	zoom: number;
}

interface Size {
	width: number;
	height: number;
}

interface Pan {
	pointerId: number;
	px: number;
	py: number;
	x: number;
	y: number;
	moved: boolean;
}

/** Pan and zoom of fixed-size content in a resizable viewport; at or below the fit zoom it stays fitted. */
export class PanZoom {
	viewportWidth = $state(0);
	viewportHeight = $state(0);
	adjusted = $state<View>();
	pan = $state<Pan>();
	readonly #content: () => Size;
	readonly floor = $derived.by(() => {
		const { width, height } = this.#content();
		const fit = Math.min((this.viewportWidth - 16) / width, (this.viewportHeight - 16) / height);
		return Math.max(0.02, Math.min(1.5, fit));
	});
	readonly view = $derived.by<View>(() => {
		if (this.adjusted && this.adjusted.zoom > this.floor) return this.adjusted;
		const { width, height } = this.#content();
		const zoom = this.floor;
		return {
			x: (this.viewportWidth - width * zoom) / 2,
			y: (this.viewportHeight - height * zoom) / 2,
			zoom
		};
	});
	readonly zoomed = $derived(this.view.zoom > this.floor);
	readonly transform = $derived(
		`translate(${this.view.x}px, ${this.view.y}px) scale(${this.view.zoom})`
	);

	constructor(content: () => Size) {
		this.#content = content;
	}

	/** Zooms around a viewport point, the centre by default. */
	zoomBy(factor: number, x = this.viewportWidth / 2, y = this.viewportHeight / 2) {
		const { view } = this;
		const zoom = Math.min(4, view.zoom * factor);
		if (zoom <= this.floor) return this.fit();
		const scale = zoom / view.zoom;
		this.adjusted = { zoom, x: x - (x - view.x) * scale, y: y - (y - view.y) * scale };
	}

	fit() {
		this.adjusted = undefined;
	}

	/** An attachment that zooms the viewport around the cursor on wheel. */
	wheel = (element: HTMLElement) =>
		on(
			element,
			'wheel',
			(event) => {
				event.preventDefault();
				const rect = element.getBoundingClientRect();
				const delta = event.deltaMode === 1 ? event.deltaY * 16 : event.deltaY;
				this.zoomBy(Math.exp(-delta * 0.0015), event.clientX - rect.left, event.clientY - rect.top);
			},
			{ passive: false }
		);

	startPan(event: PointerEvent, capture: Element) {
		capture.setPointerCapture(event.pointerId);
		const { x, y } = this.view;
		this.pan = {
			pointerId: event.pointerId,
			px: event.clientX,
			py: event.clientY,
			x,
			y,
			moved: false
		};
	}

	movePan(event: PointerEvent) {
		const { pan } = this;
		if (!pan || pan.pointerId !== event.pointerId) return;
		const dx = event.clientX - pan.px;
		const dy = event.clientY - pan.py;
		if (!pan.moved && dx === 0 && dy === 0) return;
		pan.moved = true;
		if (this.zoomed) this.adjusted = { zoom: this.view.zoom, x: pan.x + dx, y: pan.y + dy };
	}

	/** Whether the released pointer moved since it was pressed. */
	endPan(event: PointerEvent) {
		return this.pan?.pointerId === event.pointerId && this.pan.moved;
	}
}
