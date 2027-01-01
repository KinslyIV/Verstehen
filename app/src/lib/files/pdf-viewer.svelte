<script lang="ts">
	import { ABORTED } from '#lib/abort.js';
	import {
		ChevronDown,
		ArrowDown,
		ArrowUp,
		ListTree,
		MessageSquarePlus,
		Minus,
		Moon,
		Plus,
		Search,
		SquareDashedMousePointer,
		X
	} from '@lucide/svelte';
	import { Popover } from 'bits-ui';
	import type { PDFDocumentProxy, PDFPageProxy } from 'pdfjs-dist';
	import { flushSync, tick, untrack } from 'svelte';
	import { SvelteMap, SvelteSet } from 'svelte/reactivity';
	import { folderFileContentUrl, sessionFileContentUrl } from '#lib/api/client.js';
	import { scheduleCleanup } from '#lib/layout/idle-cleanup.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { drawingPad } from '#lib/plugins/drawing-pad-link.svelte.js';
	import type { AttachImagesResult, DrawingPadItem } from '#lib/plugins/types.js';
	import { readDataUrl } from '#lib/utils.js';
	import FileError from './file-error.svelte';
	import PdfAreaActions from './pdf-area-actions.svelte';
	import PdfAreaSurface from './pdf-area-surface.svelte';
	import PdfOutline from './pdf-outline.svelte';
	import { canCopyPicture, copyPicture, renderPageArea, type PageArea } from './pdf-area.js';
	import { fileName } from './preview.js';
	import { loadPdfJs, openPdfDocument, type OutlineItem } from './pdf-loader.js';
	import {
		highlightPageMatches,
		matchLocation,
		PdfTextIndex,
		stepMatch,
		type SearchResult
	} from './pdf-search.js';
	import {
		clampPage,
		clampZoom,
		fitWidthScale,
		loadInvert,
		saveInvert,
		zoomIn,
		zoomOut,
		type PdfPlace
	} from './pdf-state.js';

	let {
		sessionId,
		ownerKind = 'session',
		path,
		reloadToken = 0,
		page = null,
		zoom = null,
		jumpToken = 0,
		place = null,
		onplacechange,
		onstatechange,
		onclose,
		canAskPage = true,
		onaskpage,
		askAreaReason,
		sideChatAreaReason,
		onaskarea,
		onsidechatarea
	}: {
		sessionId: string;
		ownerKind?: 'session' | 'folder';
		path: string;
		reloadToken?: number;
		page?: number | null;
		zoom?: number | null;
		jumpToken?: number;
		/** The place within a page to reopen at, kept by the owner while the app runs. */
		place?: PdfPlace | null;
		onplacechange?: (place: PdfPlace) => void;
		onstatechange: (position: { page?: number; zoom?: number }) => void;
		onclose?: () => void;
		canAskPage?: boolean;
		onaskpage?: (page: number) => void;
		/** Why a drawn area cannot be asked about now; each action shows only with its callback. */
		askAreaReason?: string;
		sideChatAreaReason?: string;
		onaskarea?: (picture: File, page: number) => AttachImagesResult;
		onsidechatarea?: (picture: File, page: number) => AttachImagesResult;
	} = $props();

	const PAGE_MARGIN = 8;
	const RENDER_BUFFER = 2;
	const UNLOAD_DISTANCE = 3;
	const SEARCH_DELAY_MS = 250;
	const RESIZE_SETTLE_MS = 150;
	const SCROLL_SETTLE_MS = 150;
	const AREA_FAILED = 'That area could not be captured. Try again.';
	const COPY_FAILED = 'The picture could not be copied. Try again.';
	const COPY_DENIED = 'Your browser or system did not allow copying the picture.';

	type RenderedPage = {
		scale: number;
		pdfPage?: PDFPageProxy;
		cancelled: boolean;
		ready?: boolean;
		task?: { cancel: () => void };
		textLayer?: { cancel: () => void };
		canvas?: HTMLCanvasElement;
	};

	let attempt = $state(0);
	let status = $state<'loading' | 'ready' | 'error'>('loading');
	let errorMessage = $state('');
	let doc = $state.raw<PDFDocumentProxy | null>(null);
	let sizes = $state.raw<{ width: number; height: number }[]>([]);
	let outline = $state.raw<OutlineItem[]>([]);
	let scale = $state(1);
	let fitting = $state(true);
	let currentPage = $state(1);
	let invert = $state(loadInvert());
	let outlineOpen = $state(false);
	let searchOpen = $state(false);
	let query = $state('');
	let result = $state.raw<SearchResult | null>(null);
	let resultQuery = $state('');
	let matchNumber = $state(0);
	let selectMode = $state(false);
	let area = $state.raw<PageArea>();
	let root = $state<HTMLElement>();
	let scroller = $state<HTMLElement>();
	let searchInput = $state<HTMLInputElement>();
	let pageEls = $state.raw<HTMLElement[]>([]);
	const rendered = new SvelteMap<number, RenderedPage>();
	let textIndex: PdfTextIndex | undefined;
	const visible = new SvelteSet<number>();
	let observer: IntersectionObserver | undefined;
	let pendingRevealPage: number | null = null;
	let programmaticScrollTop: number | null = null;
	/** The reading place, as a page and a fraction so that it survives a change of scale. */
	let reading: PdfPlace = { page: 1, into: 0, shown: 1 };
	let handledJump = untrack(() => jumpToken);
	let redrawTimer: ReturnType<typeof setTimeout> | undefined;
	let scrolledAt = -Infinity;
	/** Wakes the text layers waiting for scrolling to pause. */
	let press = Promise.withResolvers<void>();
	/** Where the view stood when the place was last noted or restored. */
	let placedTop = 0;

	const numPages = $derived(doc?.numPages ?? 0);
	const activeMatch = $derived(
		searchOpen && result?.total && matchNumber ? matchLocation(result, matchNumber) : null
	);
	const copyable = canCopyPicture();
	const canSelectArea = $derived(
		!!onaskarea || !!onsidechatarea || drawingPad.available || copyable
	);
	const selecting = $derived(selectMode && canSelectArea);

	$effect(() => {
		void [sessionId, ownerKind, path, attempt];
		const controller = new AbortController();
		let opened: PDFDocumentProxy | undefined;
		status = 'loading';
		void (async () => {
			try {
				const url =
					ownerKind === 'folder'
						? folderFileContentUrl(sessionId, path, reloadToken)
						: sessionFileContentUrl(sessionId, path, reloadToken);
				try {
					opened = await openPdfDocument(url, controller.signal);
				} catch (cause) {
					if (controller.signal.aborted) return;
					const httpStatus = cause instanceof Error && 'status' in cause ? cause.status : null;
					const httpErrors: Record<number, string> = {
						403: 'That file cannot be read. It may no longer be attached to this session.',
						404: 'That file no longer exists.',
						413: 'That file is larger than 64 MiB.',
						415: 'Preview not supported for this file type.'
					};
					if (typeof httpStatus === 'number' && httpErrors[httpStatus]) {
						throw new Error(httpErrors[httpStatus], { cause });
					}
					const locked = cause instanceof Error && cause.name === 'PasswordException';
					throw new Error(
						locked
							? 'This PDF is password-protected and cannot be opened here.'
							: 'This PDF could not be read. It may be damaged.',
						{ cause }
					);
				}
				if (controller.signal.aborted) {
					void opened.loadingTask.destroy();
					return;
				}
				const firstPage = await opened.getPage(1);
				const { width, height } = firstPage.getViewport({ scale: 1 });
				const pageSizes = Array.from({ length: opened.numPages }, () => ({ width, height }));
				const bookmarks = (await opened.getOutline()) as OutlineItem[] | null;
				if (controller.signal.aborted) return;
				textIndex = new PdfTextIndex(opened);
				sizes = pageSizes;
				outline = bookmarks ?? [];
				doc = opened;
				const startPage = clampPage(untrack(() => page) ?? 1, opened.numPages);
				const startZoom = untrack(() => zoom);
				fitting = startZoom == null;
				scale = startZoom == null ? 1 : clampZoom(startZoom);
				currentPage = startPage;
				status = 'ready';
				await tick();
				if (fitting) scale = fitScale();
				await tick();
				const kept = untrack(() => place);
				if (kept?.shown === startPage) restorePlace(kept);
				else scrollToPage(startPage);
				observePages();
			} catch (cause) {
				if (controller.signal.aborted) return;
				errorMessage = cause instanceof Error ? cause.message : String(cause);
				status = 'error';
			}
		})();
		return () => {
			controller.abort(ABORTED);
			observer?.disconnect();
			observer = undefined;
			clearTimeout(redrawTimer);
			for (const number of [...rendered.keys()]) unloadPage(number);
			visible.clear();
			textIndex?.cancel();
			textIndex = undefined;
			void opened?.loadingTask.destroy();
			doc = null;
			sizes = [];
			outline = [];
			result = null;
			selectMode = false;
			area = undefined;
			programmaticScrollTop = null;
			scheduleCleanup();
		};
	});

	/** A hidden viewer has no width, so it keeps the scale it has. */
	const fitScale = () =>
		scroller?.clientWidth
			? fitWidthScale(scroller.clientWidth, sizes[0]?.width ?? 1)
			: untrack(() => scale);

	function keepPlace(next: PdfPlace) {
		reading = next;
		onplacechange?.(next);
	}

	/** Records the place at the top of the view; a hidden viewer has none to record. */
	function notePlace() {
		if (!scroller?.clientHeight) return;
		const top = scroller.scrollTop;
		let found = 0;
		while (found < pageEls.length - 1) {
			const element = pageEls[found];
			if (element.offsetTop + element.offsetHeight > top) break;
			found++;
		}
		const element = pageEls[found];
		if (!element) return;
		const into = (top - element.offsetTop) / Math.max(element.offsetHeight, 1);
		placedTop = top;
		keepPlace({ page: found + 1, into, shown: currentPage });
	}

	function restorePlace(target: PdfPlace) {
		const element = pageEls[target.page - 1];
		currentPage = target.shown;
		keepPlace(target);
		if (!scroller?.clientHeight || !element) return;
		scroller.scrollTop = element.offsetTop + target.into * element.offsetHeight;
		programmaticScrollTop = placedTop = scroller.scrollTop;
	}

	/** A page's real size moves what is below it, so the place is applied again unless scrolled away. */
	function resizePage(number: number, size: { width: number; height: number }) {
		const unmoved = !!scroller && Math.abs(scroller.scrollTop - placedTop) < 2;
		sizes = sizes.map((old, index) => (index === number - 1 ? size : old));
		flushSync();
		if (unmoved) restorePlace(reading);
	}

	function observePages() {
		observer?.disconnect();
		observer = new IntersectionObserver(
			(entries) => {
				for (const entry of entries) {
					const number = Number((entry.target as HTMLElement).dataset.pageNumber);
					if (entry.isIntersecting) visible.add(number);
					else visible.delete(number);
				}
				syncRendering();
			},
			{ root: scroller, rootMargin: '50% 0px' }
		);
		for (const element of pageEls) if (element) observer.observe(element);
	}

	function syncRendering() {
		if (!visible.size) return;
		const first = Math.min(...visible);
		const last = Math.max(...visible);
		for (const number of [...rendered.keys()])
			if (number < first - UNLOAD_DISTANCE || number > last + UNLOAD_DISTANCE) unloadPage(number);
		const from = Math.max(1, first - RENDER_BUFFER);
		const to = Math.min(numPages, last + RENDER_BUFFER);
		for (let number = from; number <= to; number++) void renderPage(number);
	}

	async function renderPage(number: number) {
		const element = pageEls[number - 1];
		if (!doc || !element || rendered.has(number)) return;
		const entry: RenderedPage = { scale, cancelled: false };
		rendered.set(number, entry);
		try {
			const [pdfjs, pdfPage] = await Promise.all([loadPdfJs(), doc.getPage(number)]);
			if (entry.cancelled) {
				if (!rendered.has(number)) pdfPage.cleanup();
				return;
			}
			entry.pdfPage = pdfPage;
			const { width, height } = pdfPage.getViewport({ scale: 1 });
			if (sizes[number - 1]?.width !== width || sizes[number - 1]?.height !== height) {
				resizePage(number, { width, height });
			}
			const viewport = pdfPage.getViewport({ scale: entry.scale });
			const ratio = Math.min(window.devicePixelRatio || 1, 2);
			const canvas = (entry.canvas = document.createElement('canvas'));
			canvas.width = Math.floor(viewport.width * ratio);
			canvas.height = Math.floor(viewport.height * ratio);
			canvas.style.width = `${Math.floor(viewport.width)}px`;
			canvas.style.height = `${Math.floor(viewport.height)}px`;
			const textContainer = document.createElement('div');
			textContainer.className = 'textLayer';
			textContainer.style.setProperty(
				'--total-scale-factor',
				String(entry.scale * pdfPage.userUnit)
			);
			// A page drawn at an earlier size keeps that picture, stretched, until the new one is ready.
			const redraw = element.childElementCount > 0;
			if (!redraw) element.append(canvas);
			const task = pdfPage.render({
				canvas,
				viewport,
				transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0]
			});
			entry.task = task;
			// Built detached: a measurement in the live page restyles it after every inserted span.
			const text = scrollSettled(entry).then(async () => {
				if (entry.cancelled) return;
				// Opened only now: cancelling a layer that never rendered leaves its stream open.
				const textLayer = new pdfjs.TextLayer({
					textContentSource: pdfPage.streamTextContent(),
					container: textContainer,
					viewport
				});
				entry.textLayer = textLayer;
				await textLayer.render();
				if (entry.cancelled || redraw) return;
				element.append(textContainer);
				stretch(element);
			});
			await Promise.all([task.promise, text]);
			if (entry.cancelled) return;
			if (redraw) {
				releaseCanvases(element);
				element.replaceChildren(canvas, textContainer);
			}
			stretch(element);
			entry.ready = true;
			const mark = highlightPage(number);
			if (pendingRevealPage === number) {
				pendingRevealPage = null;
				if (mark) scrollMarkIntoView(mark, number);
			}
		} catch {
			if (!entry.cancelled) unloadPage(number);
		}
	}

	/** Text layers wait for scrolling to pause, unless text is being selected or a page is pressed. */
	async function scrollSettled(entry: RenderedPage) {
		while (!entry.cancelled) {
			const wait = scrolledAt + SCROLL_SETTLE_MS - performance.now();
			const selection = window.getSelection();
			const selectingText = !selection?.isCollapsed && scroller?.contains(selection!.anchorNode);
			if (wait <= 0 || selectingText) return;
			await Promise.race([press.promise, new Promise((done) => setTimeout(done, wait))]);
		}
	}

	function onpointerdown() {
		scrolledAt = -Infinity;
		press.resolve();
		press = Promise.withResolvers();
	}

	function highlightPage(number: number): HTMLElement | null {
		const layer = pageEls[number - 1]?.querySelector<HTMLElement>('.textLayer');
		if (!layer) return null;
		const query = searchOpen && result?.total ? resultQuery : '';
		const occurrence = activeMatch?.page === number ? activeMatch.occurrence : null;
		return highlightPageMatches(layer, query, occurrence);
	}

	function scrollMarkIntoView(mark: HTMLElement, pageNumber?: number) {
		if (!scroller) return;
		const rect = mark.getBoundingClientRect();
		const box = scroller.getBoundingClientRect();
		const visibleTop = box.top + scroller.clientTop;
		const visibleLeft = box.left + scroller.clientLeft;
		const visibleRight = visibleLeft + scroller.clientWidth;
		scroller.scrollTop += rect.top - visibleTop - scroller.clientHeight / 3;
		programmaticScrollTop = scroller.scrollTop;
		if (pageNumber != null && pageNumber !== currentPage) {
			currentPage = pageNumber;
			onstatechange({ page: pageNumber });
		}
		notePlace();
		if (rect.left < visibleLeft || rect.right > visibleRight) {
			scroller.scrollLeft += rect.left - visibleLeft - (scroller.clientWidth - rect.width) / 2;
		}
	}

	$effect(() => {
		void [searchOpen, result, resultQuery, activeMatch];
		untrack(() => {
			// An attached layer is complete, also the old one a page shows while it is redrawn.
			for (const number of rendered.keys()) highlightPage(number);
		});
	});

	async function revealActiveMatch() {
		await tick();
		const match = activeMatch;
		if (!match) return;
		const mark = pageEls[match.page - 1]?.querySelector<HTMLElement>('mark.pdf-match-active');
		if (mark) return scrollMarkIntoView(mark, match.page);
		pendingRevealPage = rendered.get(match.page)?.ready ? null : match.page;
		jumpTo(match.page);
	}

	function stopRender(entry: RenderedPage) {
		entry.cancelled = true;
		entry.task?.cancel();
		entry.textLayer?.cancel();
		// A redraw's canvas that never reached its page would keep its pixels until collected.
		if (entry.canvas && !entry.canvas.isConnected) releaseCanvas(entry.canvas);
	}

	function releaseCanvas(canvas: HTMLCanvasElement) {
		canvas.width = 0;
		canvas.height = 0;
	}

	function releaseCanvases(element: HTMLElement) {
		element.querySelectorAll('canvas').forEach(releaseCanvas);
	}

	function unloadPage(number: number) {
		const entry = rendered.get(number);
		if (!entry) return;
		stopRender(entry);
		const element = pageEls[number - 1];
		if (element) releaseCanvases(element);
		element?.replaceChildren();
		entry.pdfPage?.cleanup();
		rendered.delete(number);
	}

	/** Fits what is drawn to the page's size now. `scale` adds to a rotated layer's `transform`. */
	function stretch(element: HTMLElement) {
		const canvas = element.querySelector('canvas');
		if (!canvas) return;
		const factor = parseFloat(element.style.width) / parseFloat(canvas.style.width);
		for (const child of element.children as HTMLCollectionOf<HTMLElement>) {
			child.style.transformOrigin = '0 0';
			child.style.scale = factor === 1 ? '' : String(factor);
		}
	}

	/** Draws the pages again at the current scale; pages out of view are only dropped. */
	function redrawPages() {
		for (const [number, entry] of [...rendered]) {
			if (entry.scale === scale) continue;
			if (!visible.has(number)) {
				unloadPage(number);
				continue;
			}
			stopRender(entry);
			rendered.delete(number);
			void renderPage(number);
		}
		syncRendering();
	}

	function scrollToPage(number: number) {
		const element = pageEls[number - 1];
		if (!scroller || !element) return;
		currentPage = number;
		if (!scroller.clientHeight) return keepPlace({ page: number, into: 0, shown: number });
		scroller.scrollTop = element.offsetTop - PAGE_MARGIN;
		programmaticScrollTop = scroller.scrollTop;
		notePlace();
	}

	function jumpTo(number: number) {
		const target = clampPage(number, numPages);
		scrollToPage(target);
		onstatechange({ page: target });
	}

	let scrollFrame = 0;
	function onscroll() {
		if (scrollFrame) return;
		scrollFrame = requestAnimationFrame(() => {
			scrollFrame = 0;
			if (!scroller?.clientHeight) return;
			if (programmaticScrollTop !== null) {
				if (Math.abs(scroller.scrollTop - programmaticScrollTop) < 2) return;
				programmaticScrollTop = null;
			}
			scrolledAt = performance.now();
			const probe = scroller.scrollTop + scroller.clientHeight / 3;
			let found = 1;
			for (let index = 0; index < pageEls.length; index++) {
				if ((pageEls[index]?.offsetTop ?? Infinity) > probe) break;
				found = index + 1;
			}
			if (found !== currentPage) {
				currentPage = found;
				onstatechange({ page: found });
			}
			notePlace();
		});
	}

	async function setScale(next: number, fit: boolean, settleMs = 0) {
		if (!scroller) return;
		const clamped = clampZoom(next);
		if (fitting === fit && Math.abs(scale - clamped) < 0.001) return;
		const kept = reading;
		fitting = fit;
		scale = clamped;
		onstatechange({ zoom: fit ? undefined : scale });
		clearTimeout(redrawTimer);
		await tick();
		for (const number of rendered.keys()) stretch(pageEls[number - 1]);
		restorePlace(kept);
		if (settleMs) redrawTimer = setTimeout(redrawPages, settleMs);
		else redrawPages();
	}

	$effect(() => {
		if (!scroller || status !== 'ready') return;
		const resize = new ResizeObserver(() => {
			// Hidden (another tab, or a closed panel): the layout and the place stay as they are.
			if (!scroller?.clientWidth) return;
			if (untrack(() => fitting)) void setScale(fitScale(), true, RESIZE_SETTLE_MS);
			restorePlace(reading);
		});
		resize.observe(scroller);
		return () => resize.disconnect();
	});

	$effect(() => {
		if (jumpToken === handledJump || status !== 'ready') return;
		handledJump = jumpToken;
		untrack(() => jumpTo(page ?? 1));
	});

	function toggleInvert() {
		invert = !invert;
		saveInvert(invert);
	}

	async function openSearch() {
		searchOpen = true;
		await tick();
		searchInput?.focus();
		searchInput?.select();
	}

	function closeSearch() {
		searchOpen = false;
		root?.focus();
	}

	$effect(() => {
		const needle = query;
		const index = textIndex;
		if (!index || status !== 'ready') return;
		let stale = false;
		const timer = setTimeout(async () => {
			const found = await index.search(needle);
			if (stale || !found) return;
			result = found;
			resultQuery = needle;
			matchNumber = found.total ? 1 : 0;
			if (found.total) void revealActiveMatch();
		}, SEARCH_DELAY_MS);
		return () => {
			stale = true;
			clearTimeout(timer);
		};
	});

	function stepSearch(step: 1 | -1) {
		if (!result?.total) return;
		matchNumber = stepMatch(result, matchNumber, step)[0];
		void revealActiveMatch();
	}

	function setSelecting(on: boolean) {
		selectMode = on;
		area = undefined;
		if (on) window.getSelection()?.removeAllRanges();
	}

	/** Renders the area from its own page proxy; a page not on screen is released again.
	 * The pressed button disables meanwhile, so focus moves to the viewer, where Esc cancels.
	 */
	async function cropArea(target: PageArea) {
		root?.focus({ preventScroll: true });
		const pdfPage = await doc!.getPage(target.page);
		try {
			return await renderPageArea(pdfPage, target);
		} finally {
			if (!rendered.has(target.page)) pdfPage.cleanup();
		}
	}

	/** Hands the picture over and ends the mode; a refusal is returned and keeps the rectangle. */
	async function useArea(act: (picture: File, page: number) => AttachImagesResult) {
		const target = area;
		if (!target) return;
		let blob: Blob;
		try {
			({ blob } = await cropArea(target));
		} catch {
			return AREA_FAILED;
		}
		// The learner redrew, cancelled, or closed the file while it rendered.
		if (area !== target) return;
		const name = `page-${target.page}-area.png`;
		const result = act(new File([blob], name, { type: blob.type }), target.page);
		if (!result.ok) return result.reason;
		setSelecting(false);
	}

	/** The clipboard write starts inside the click; it takes the picture when the crop is rendered. */
	async function copyArea() {
		const target = area;
		if (!target) return;
		let cropFailed = false;
		const picture = cropArea(target).then(
			({ blob }) => {
				if (area !== target) throw new Error('That area is no longer selected.');
				return blob;
			},
			(cause) => {
				cropFailed = true;
				throw cause;
			}
		);
		// A refused write may never read the picture, so its failure is handled here too.
		picture.catch(() => {});
		try {
			await copyPicture(picture);
		} catch (error) {
			if (area !== target) return;
			if (cropFailed) return AREA_FAILED;
			return error instanceof DOMException && error.name === 'NotAllowedError'
				? COPY_DENIED
				: COPY_FAILED;
		}
	}

	async function areaPadItem(): Promise<DrawingPadItem> {
		const target = area!;
		const crop = await cropArea(target).catch((cause) => {
			throw new Error(AREA_FAILED, { cause });
		});
		const dataUrl = await readDataUrl(crop.blob);
		if (area !== target) throw new Error('That area is no longer selected.');
		return {
			kind: 'image',
			mimeType: crop.blob.type,
			dataUrl,
			width: crop.width,
			height: crop.height,
			label: `${fileName(path)} · p. ${target.page}`
		};
	}

	function onkeydown(event: KeyboardEvent) {
		if ((event.ctrlKey || event.metaKey) && !event.shiftKey && event.key.toLowerCase() === 'f') {
			event.preventDefault();
			void openSearch();
		} else if (event.key === 'Escape' && selecting && event.target !== searchInput) {
			event.preventDefault();
			event.stopPropagation();
			if (area) area = undefined;
			else setSelecting(false);
			root?.focus({ preventScroll: true });
		} else if (event.key === 'Escape' && searchOpen) {
			event.stopPropagation();
			closeSearch();
		}
	}

	function onsearchkeydown(event: KeyboardEvent) {
		if (event.key !== 'Enter') return;
		event.preventDefault();
		stepSearch(event.shiftKey ? -1 : 1);
	}

	function commitPageInput(event: Event) {
		const input = event.currentTarget as HTMLInputElement;
		jumpTo(Number(input.value));
		input.value = String(currentPage);
	}
</script>

{#if status === 'error'}
	<FileError message={errorMessage} onretry={() => attempt++} onclose={() => onclose?.()} />
{:else if status === 'loading'}
	<p
		class="flex h-full items-center justify-center p-6 text-sm text-muted-foreground"
		data-testid="pdf-loading"
	>
		Opening PDF…
	</p>
{:else}
	<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
	<div
		bind:this={root}
		class="@container/pdf flex h-full min-h-0 flex-col outline-none"
		role="region"
		aria-label="PDF viewer"
		tabindex="-1"
		data-testid="pdf-viewer"
		data-page={currentPage}
		{onkeydown}
		{onpointerdown}
	>
		<div
			class="flex shrink-0 flex-wrap items-center gap-1 border-b px-1.5 py-0.5 text-xs text-muted-foreground coarse:py-1"
			data-testid="pdf-toolbar"
		>
			<div class="flex items-center gap-1">
				{#if outline.length}
					<Button
						variant={outlineOpen ? 'secondary' : 'ghost'}
						size="icon-sm"
						class="size-7"
						aria-label="Outline"
						title="Document outline"
						aria-pressed={outlineOpen}
						data-testid="pdf-outline-toggle"
						onclick={() => (outlineOpen = !outlineOpen)}
					>
						<ListTree aria-hidden="true" />
					</Button>
				{/if}
				<input
					class="h-7 w-10 rounded-md border border-input bg-background px-1 text-center text-foreground tabular-nums coarse:h-10"
					aria-label="Page number"
					title="Go to page"
					data-testid="pdf-page-input"
					inputmode="numeric"
					value={currentPage}
					onchange={commitPageInput}
				/>
				<span class="mr-1 whitespace-nowrap tabular-nums">/ {numPages}</span>
			</div>
			<Popover.Root>
				<Popover.Trigger>
					{#snippet child({ props })}
						<Button
							{...props}
							variant="ghost"
							size="xs"
							class="h-7 gap-1 px-2 text-xs tabular-nums coarse:h-10"
							title="Zoom and display"
							aria-label="Zoom and display"
							data-testid="pdf-zoom"
						>
							{Math.round(scale * 100)}%<ChevronDown class="size-3.5" />
						</Button>
					{/snippet}
				</Popover.Trigger>
				<Popover.Portal>
					<Popover.Content
						sideOffset={6}
						collisionPadding={8}
						aria-label="PDF display"
						class="z-50 w-48 rounded-xl border bg-popover p-1.5 text-popover-foreground shadow-lg outline-none"
					>
						<div class="mb-1 flex items-center justify-between border-b pb-1.5">
							<Button
								variant="ghost"
								size="icon-sm"
								aria-label="Zoom out"
								title="Zoom out"
								onclick={() => void setScale(zoomOut(scale), false)}
							>
								<Minus aria-hidden="true" />
							</Button>
							<Button
								variant="ghost"
								size="sm"
								title="Reset zoom to 100%"
								aria-label="Reset zoom"
								onclick={() => void setScale(1, false)}
							>
								{Math.round(scale * 100)}%
							</Button>
							<Button
								variant="ghost"
								size="icon-sm"
								aria-label="Zoom in"
								title="Zoom in"
								onclick={() => void setScale(zoomIn(scale), false)}
							>
								<Plus aria-hidden="true" />
							</Button>
						</div>
						<Button
							class="w-full justify-start"
							variant={fitting ? 'secondary' : 'ghost'}
							size="sm"
							aria-pressed={fitting}
							data-testid="pdf-fit-width"
							onclick={() => void setScale(fitScale(), true)}
						>
							Fit width
						</Button>
						<Button
							class="mt-1 w-full justify-start"
							variant={invert ? 'secondary' : 'ghost'}
							size="sm"
							aria-pressed={invert}
							data-testid="pdf-invert"
							onclick={toggleInvert}
						>
							<Moon aria-hidden="true" />Invert colors
						</Button>
					</Popover.Content>
				</Popover.Portal>
			</Popover.Root>
			<Button
				variant={searchOpen ? 'secondary' : 'ghost'}
				size="icon-sm"
				class="size-7"
				aria-label="Search"
				title="Find in PDF (Ctrl+F)"
				aria-pressed={searchOpen}
				data-testid="pdf-search-toggle"
				onclick={() => (searchOpen ? closeSearch() : void openSearch())}
			>
				<Search aria-hidden="true" />
			</Button>
			{#if canSelectArea}
				<Button
					variant={selecting ? 'secondary' : 'ghost'}
					size="icon-sm"
					class="size-7"
					aria-label="Select area"
					title="Select an area of the page"
					aria-pressed={selecting}
					data-testid="pdf-area-toggle"
					onclick={() => setSelecting(!selecting)}
				>
					<SquareDashedMousePointer aria-hidden="true" />
				</Button>
			{/if}
			{#if onaskpage}
				<Button
					class="ml-auto h-7 gap-1.5 px-2 text-xs coarse:h-10"
					variant="secondary"
					size="xs"
					title="Ask about page {currentPage}"
					data-testid="pdf-ask-page"
					disabled={!canAskPage}
					onclick={() => onaskpage(currentPage)}
				>
					<MessageSquarePlus aria-hidden="true" /><span class="@max-xs/pdf:sr-only">
						Ask p. {currentPage}
					</span>
				</Button>
			{/if}
		</div>
		{#if searchOpen}
			<div class="flex shrink-0 items-center gap-1 border-b px-2 py-0.5 text-xs coarse:py-1">
				<input
					bind:this={searchInput}
					bind:value={query}
					class="h-7 min-w-0 flex-1 rounded-md border border-input bg-background px-2 text-[13px] coarse:h-11"
					aria-label="Search in PDF"
					placeholder="Search in PDF"
					data-testid="pdf-search-input"
					onkeydown={onsearchkeydown}
				/>
				<span
					class="w-14 text-center text-muted-foreground tabular-nums"
					data-testid="pdf-search-count"
				>
					{#if result && query.trim()}{matchNumber} / {result.total}{/if}
				</span>
				<Button
					variant="ghost"
					size="icon-xs"
					title="Previous match"
					aria-label="Previous match"
					onclick={() => stepSearch(-1)}
				>
					<ArrowUp aria-hidden="true" />
				</Button>
				<Button
					variant="ghost"
					size="icon-xs"
					title="Next match"
					aria-label="Next match"
					onclick={() => stepSearch(1)}
				>
					<ArrowDown aria-hidden="true" />
				</Button>
				<Button
					variant="ghost"
					size="icon-xs"
					title="Close search"
					aria-label="Close search"
					onclick={closeSearch}
				>
					<X aria-hidden="true" />
				</Button>
			</div>
		{/if}
		<div class="relative flex min-h-0 flex-1 @max-[520px]/pdf:flex-col">
			{#if outlineOpen}
				<aside
					class="shrink-0 overflow-auto bg-sidebar/60 p-2 @max-[520px]/pdf:max-h-[35%] @max-[520px]/pdf:border-b @min-[520px]/pdf:w-48 @min-[520px]/pdf:border-r"
					aria-label="Outline"
					data-testid="pdf-outline"
				>
					{#if doc}<PdfOutline {doc} items={outline} onselectpage={jumpTo} />{/if}
				</aside>
			{/if}
			<div
				bind:this={scroller}
				class="relative min-w-0 flex-1 overflow-auto bg-muted/30 py-2"
				data-testid="pdf-scroller"
				{onscroll}
			>
				<div
					class="mx-auto flex w-max min-w-full flex-col items-center gap-2"
					class:pdf-inverted={invert}
					class:select-none={selecting}
					data-pdf-pages
				>
					{#each sizes as size, index (index)}
						<!-- Rendering replaces a page's children, so the drawing surface is its sibling. -->
						<div class="grid shrink-0">
							<div
								bind:this={pageEls[index]}
								class="pdf-page relative shrink-0 bg-white shadow-sm [grid-area:1/1]"
								data-testid="pdf-page"
								data-page-number={index + 1}
								style:width="{Math.floor(size.width * scale)}px"
								style:height="{Math.floor(size.height * scale)}px"
							></div>
							{#if selecting}
								<PdfAreaSurface
									class="[grid-area:1/1]"
									area={area?.page === index + 1 ? area : undefined}
									onstart={() => {
										area = undefined;
										root?.focus({ preventScroll: true });
									}}
									ondraw={(drawn) => (area = { ...drawn, page: index + 1 })}
								/>
							{/if}
						</div>
					{/each}
				</div>
			</div>
			{#if selecting && area && scroller}
				{#key area}
					<PdfAreaActions
						{area}
						page={pageEls[area.page - 1]}
						viewport={scroller}
						ask={onaskarea && { reason: askAreaReason, run: () => useArea(onaskarea) }}
						sideChat={onsidechatarea && {
							reason: sideChatAreaReason,
							run: () => useArea(onsidechatarea)
						}}
						copy={copyable ? { run: copyArea } : undefined}
						padItem={areaPadItem}
					/>
				{/key}
			{/if}
		</div>
	</div>
{/if}

<style>
	.pdf-inverted :global(canvas) {
		filter: invert(0.9) hue-rotate(180deg);
	}
	.pdf-page :global(.textLayer) {
		position: absolute;
		inset: 0;
		overflow: clip;
		line-height: 1;
		text-align: initial;
		text-size-adjust: none;
		forced-color-adjust: none;
		transform-origin: 0 0;
		--scale-round-x: 1px;
		--scale-round-y: 1px;
		--min-font-size: 1;
		--text-scale-factor: calc(var(--total-scale-factor) * var(--min-font-size));
		--min-font-size-inv: calc(1 / var(--min-font-size));
	}
	.pdf-page :global(.textLayer > :not(.markedContent)),
	.pdf-page :global(.textLayer .markedContent span:not(.markedContent)) {
		z-index: 1;
		--font-height: 0;
		font-size: calc(var(--text-scale-factor) * var(--font-height));
		--scale-x: 1;
		--rotate: 0deg;
		transform: rotate(var(--rotate)) scaleX(var(--scale-x)) scale(var(--min-font-size-inv));
	}
	.pdf-page :global(.textLayer .markedContent) {
		display: contents;
	}
	.pdf-page :global(.textLayer span[role='img']) {
		user-select: none;
		cursor: default;
	}
	.pdf-page :global(.textLayer :is(span, br)) {
		position: absolute;
		color: transparent;
		white-space: pre;
		cursor: text;
		transform-origin: 0% 0%;
	}
	.pdf-page :global(.textLayer ::selection) {
		background: color-mix(in srgb, Highlight 40%, transparent);
	}
	.pdf-page :global(.textLayer[data-main-rotation='90']) {
		transform: rotate(90deg) translateY(-100%);
	}
	.pdf-page :global(.textLayer[data-main-rotation='180']) {
		transform: rotate(180deg) translate(-100%, -100%);
	}
	.pdf-page :global(.textLayer[data-main-rotation='270']) {
		transform: rotate(270deg) translateX(-100%);
	}
	.pdf-page :global(.textLayer mark.pdf-match) {
		color: transparent;
		background: color-mix(in srgb, gold 45%, transparent);
	}
	.pdf-page :global(.textLayer mark.pdf-match-active) {
		background: color-mix(in srgb, orange 65%, transparent);
	}
	.pdf-page :global(.textLayer .endOfContent) {
		display: block;
		position: absolute;
		inset: 100% 0 0;
		user-select: none;
		cursor: default;
	}
	.pdf-page :global(.textLayer .endOfContent.active) {
		top: 0;
	}
</style>
