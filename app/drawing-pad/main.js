import '@excalidraw/excalidraw/index.css';
import './styles.css';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Excalidraw, exportToBlob } from '@excalidraw/excalidraw';
import { DrawingsDrawer } from './drawings-drawer.js';
import { addFigure } from './figures.js';
import {
	activeFilesFor,
	buildInitialAppState,
	createDrawing,
	deleteDrawing,
	fetchState,
	loadDrawing,
	pickPrefs,
	pickSceneAppState,
	saveLibrary,
	savePrefs,
	updateDrawing
} from './storage.js';

const h = React.createElement;
const PREFS_DEBOUNCE_MS = 400;

const TARGETS = [
	{ value: 'lesson', label: 'Lesson' },
	{ value: 'side-chat', label: 'Side chat' },
	{ value: 'notes', label: 'Notes' }
];

function targetLabel(target) {
	if (target === 'question') return 'question answer';
	if (target === 'practice') return 'practice thinking';
	if (target === 'side-chat') return 'side chat';
	if (target === 'notes') return 'notes';
	return 'composer';
}

function upsertDrawing(list, summary) {
	return [summary, ...list.filter((item) => item.id !== summary.id)];
}

function DrawingPad() {
	const [api, setApi] = useState(null);
	const [hydrated, setHydrated] = useState(false);
	const [initialData, setInitialData] = useState(null);
	const [target, setTarget] = useState('lesson');
	const [sending, setSending] = useState(false);
	const [drawerOpen, setDrawerOpen] = useState(false);
	const [drawerBusy, setDrawerBusy] = useState(false);
	const [drawings, setDrawings] = useState([]);
	const [activeDrawing, setActiveDrawing] = useState(null);
	const [immersive, setImmersive] = useState(false);
	const [status, setStatus] = useState({ text: '', error: false });
	const token = new URLSearchParams(window.location.search).get('token') ?? '';

	const targetRef = useRef(target);
	targetRef.current = target;
	const latestPrefsRef = useRef({});
	const savedPrefsJsonRef = useRef('');
	const savedLibraryJsonRef = useRef('[]');
	const prefsTimerRef = useRef(null);
	const nativeFullscreenRef = useRef(false);

	useEffect(() => {
		let cancelled = false;
		(async () => {
			try {
				const state = await fetchState(token);
				if (cancelled) return;
				const savedTarget = state.prefs?.target || 'lesson';
				const savedAppState = buildInitialAppState(state.prefs?.appState);
				latestPrefsRef.current = pickPrefs(savedAppState);
				savedPrefsJsonRef.current = JSON.stringify({
					target: savedTarget,
					appState: latestPrefsRef.current
				});
				const libraryItems = Array.isArray(state.libraryItems) ? state.libraryItems : [];
				savedLibraryJsonRef.current = JSON.stringify(libraryItems);
				setTarget(savedTarget);
				setDrawings(Array.isArray(state.drawings) ? state.drawings : []);
				setInitialData({
					appState: savedAppState,
					libraryItems
				});
			} catch {
				if (cancelled) return;
				const fallbackAppState = buildInitialAppState(null);
				latestPrefsRef.current = pickPrefs(fallbackAppState);
				setInitialData({ appState: fallbackAppState, libraryItems: [] });
			} finally {
				if (!cancelled) setHydrated(true);
			}
		})();
		return () => {
			cancelled = true;
			if (prefsTimerRef.current) clearTimeout(prefsTimerRef.current);
		};
	}, [token]);

	const schedulePrefsSave = useCallback(
		(nextTarget, nextAppState) => {
			const payloadJson = JSON.stringify({ target: nextTarget, appState: nextAppState });
			if (payloadJson === savedPrefsJsonRef.current) return;
			if (prefsTimerRef.current) clearTimeout(prefsTimerRef.current);
			prefsTimerRef.current = setTimeout(() => {
				savedPrefsJsonRef.current = payloadJson;
				savePrefs(token, nextTarget, nextAppState).catch(() => {});
			}, PREFS_DEBOUNCE_MS);
		},
		[token]
	);

	const handleSceneChange = useCallback(
		(_elements, appState) => {
			const picked = pickPrefs(appState);
			latestPrefsRef.current = picked;
			schedulePrefsSave(targetRef.current, picked);
		},
		[schedulePrefsSave]
	);

	const handleTargetChange = useCallback(
		(event) => {
			const nextTarget = event.target.value;
			setTarget(nextTarget);
			schedulePrefsSave(nextTarget, latestPrefsRef.current);
		},
		[schedulePrefsSave]
	);

	const handleLibraryChange = useCallback(
		(libraryItems) => {
			const serialized = JSON.stringify(libraryItems);
			if (serialized === savedLibraryJsonRef.current) return;
			savedLibraryJsonRef.current = serialized;
			saveLibrary(token, libraryItems).catch(() => {
				savedLibraryJsonRef.current = '';
				setStatus({ text: 'Could not save library.', error: true });
			});
		},
		[token]
	);

	useEffect(() => {
		const onFullscreenChange = () => {
			if (!document.fullscreenElement && nativeFullscreenRef.current) {
				nativeFullscreenRef.current = false;
				setImmersive(false);
			}
		};
		document.addEventListener('fullscreenchange', onFullscreenChange);
		return () => document.removeEventListener('fullscreenchange', onFullscreenChange);
	}, []);

	const enterFullscreen = useCallback(async () => {
		setDrawerOpen(false);
		setImmersive(true);
		const root = document.documentElement;
		if (typeof root.requestFullscreen === 'function' && !document.fullscreenElement) {
			try {
				await root.requestFullscreen();
				nativeFullscreenRef.current = true;
			} catch {
				nativeFullscreenRef.current = false;
			}
		}
	}, []);

	const exitFullscreen = useCallback(async () => {
		nativeFullscreenRef.current = false;
		setImmersive(false);
		if (document.fullscreenElement && typeof document.exitFullscreen === 'function') {
			try {
				await document.exitFullscreen();
			} catch {
				// Ignore browsers that reject programmatic fullscreen exit.
			}
		}
	}, []);

	const handleClear = useCallback(() => {
		if (!api) return;
		api.updateScene({ elements: [] });
		api.setActiveTool({ type: 'freedraw', locked: true });
		setActiveDrawing(null);
		setStatus({ text: 'Canvas cleared.', error: false });
	}, [api]);

	useEffect(() => {
		if (!api) return;
		const events = new EventSource(`/api/events?token=${encodeURIComponent(token)}`);
		events.onmessage = async (event) => {
			const item = JSON.parse(event.data);
			const label = (item.label ?? 'figure').toLowerCase();
			try {
				await addFigure(api, item);
				setStatus({ text: `Added ${label} to canvas.`, error: false });
			} catch {
				setStatus({ text: `Could not add ${label}.`, error: true });
			}
		};
		events.onerror = () => {
			if (events.readyState === EventSource.CLOSED)
				setStatus({ text: 'Link expired. Scan the QR code in Verstehen again.', error: true });
		};
		return () => events.close();
	}, [api, token]);

	const snapshotScene = useCallback(() => {
		if (!api) return null;
		const elements = api.getSceneElements().filter((element) => !element.isDeleted);
		const appState = pickSceneAppState(api.getAppState());
		const files = activeFilesFor(elements, api.getFiles());
		return { elements, appState, files };
	}, [api]);

	const handleSaveAs = useCallback(
		async (name) => {
			const snapshot = snapshotScene();
			if (!snapshot) return false;
			if (!snapshot.elements.length) {
				setStatus({ text: 'Draw something before saving.', error: true });
				return false;
			}
			setDrawerBusy(true);
			try {
				const summary = await createDrawing(token, { name, ...snapshot });
				setDrawings((prev) => upsertDrawing(prev, summary));
				setActiveDrawing({ id: summary.id, name: summary.name });
				setStatus({ text: `Saved "${summary.name}".`, error: false });
				return true;
			} catch (error) {
				setStatus({
					text: error instanceof Error ? error.message : 'Could not save drawing.',
					error: true
				});
				return false;
			} finally {
				setDrawerBusy(false);
			}
		},
		[snapshotScene, token]
	);

	const handleSaveCurrent = useCallback(async () => {
		if (!activeDrawing) return;
		const snapshot = snapshotScene();
		if (!snapshot) return;
		setDrawerBusy(true);
		try {
			const summary = await updateDrawing(token, activeDrawing.id, snapshot);
			setDrawings((prev) => upsertDrawing(prev, summary));
			setActiveDrawing({ id: summary.id, name: summary.name });
			setStatus({ text: `Updated "${summary.name}".`, error: false });
		} catch (error) {
			setStatus({
				text: error instanceof Error ? error.message : 'Could not update drawing.',
				error: true
			});
		} finally {
			setDrawerBusy(false);
		}
	}, [activeDrawing, snapshotScene, token]);

	const applySavedDrawing = useCallback(
		async (id, asTemplate) => {
			if (!api) return;
			setDrawerBusy(true);
			try {
				const drawing = await loadDrawing(token, id);
				const files = Object.values(drawing.files || {});
				if (files.length) api.addFiles(files);
				api.updateScene({
					elements: drawing.elements || [],
					appState: drawing.appState || {}
				});
				if (drawing.elements?.length) {
					api.scrollToContent(drawing.elements, { fitToContent: true });
				}
				setActiveDrawing(asTemplate ? null : { id: drawing.id, name: drawing.name });
				setDrawerOpen(false);
				setStatus({
					text: asTemplate ? `Loaded "${drawing.name}" as template.` : `Opened "${drawing.name}".`,
					error: false
				});
			} catch (error) {
				setStatus({
					text: error instanceof Error ? error.message : 'Could not open drawing.',
					error: true
				});
			} finally {
				setDrawerBusy(false);
			}
		},
		[api, token]
	);

	const handleDeleteDrawing = useCallback(
		async (id, name) => {
			setDrawerBusy(true);
			try {
				await deleteDrawing(token, id);
				setDrawings((prev) => prev.filter((item) => item.id !== id));
				setActiveDrawing((prev) => (prev?.id === id ? null : prev));
				setStatus({ text: `Deleted "${name}".`, error: false });
			} catch (error) {
				setStatus({
					text: error instanceof Error ? error.message : 'Could not delete drawing.',
					error: true
				});
			} finally {
				setDrawerBusy(false);
			}
		},
		[token]
	);

	const handleSend = useCallback(async () => {
		if (!api || sending) return;
		const elements = api.getSceneElements().filter((element) => !element.isDeleted);
		if (!elements.length) {
			setStatus({ text: 'Draw something first.', error: true });
			return;
		}
		setSending(true);
		setStatus({ text: 'Sending…', error: false });
		try {
			const appState = api.getAppState();
			const blob = await exportToBlob({
				elements,
				appState: {
					...appState,
					exportBackground: true,
					exportWithDarkMode: appState.theme === 'dark'
				},
				files: api.getFiles(),
				mimeType: 'image/png',
				exportPadding: 24
			});
			const response = await fetch('/api/send', {
				method: 'POST',
				headers: {
					'Content-Type': 'image/png',
					'X-Drawing-Pad-Token': token,
					'X-Drawing-Pad-Target': target
				},
				body: blob
			});
			const payload = await response.json().catch(() => ({}));
			if (!response.ok || !payload.ok) {
				setStatus({
					text: payload.error || `Could not send (${response.status}).`,
					error: true
				});
				return;
			}
			setStatus({
				text: `Attached to ${targetLabel(payload.target)}!`,
				error: false
			});
		} catch (error) {
			setStatus({
				text: error instanceof Error ? error.message : 'Network error while sending.',
				error: true
			});
		} finally {
			setSending(false);
		}
	}, [api, sending, target, token]);

	return h(
		'div',
		{ className: immersive ? 'pad-shell pad-shell-immersive' : 'pad-shell' },
		immersive
			? null
			: h(
					'header',
					{ className: 'pad-bar' },
					h('span', { className: 'pad-brand' }, 'Verstehen Pad'),
					h(
						'span',
						{
							className: status.error ? 'pad-status pad-status-error' : 'pad-status',
							role: 'status'
						},
						status.text
					),
					h(
						'div',
						{ className: 'pad-actions' },
						h(
							'button',
							{
								type: 'button',
								className: 'pad-btn',
								onClick: () => setDrawerOpen(true),
								disabled: sending
							},
							drawings.length ? `Saved (${drawings.length})` : 'Saved'
						),
						h(
							'button',
							{
								type: 'button',
								className: 'pad-btn',
								onClick: handleClear,
								disabled: sending
							},
							'Clear'
						),
						h(
							'button',
							{
								type: 'button',
								className: 'pad-btn',
								onClick: enterFullscreen,
								disabled: sending
							},
							'Fullscreen'
						),
						h(
							'select',
							{
								className: 'pad-btn pad-target',
								'aria-label': 'Send to',
								value: target,
								onChange: handleTargetChange,
								disabled: sending
							},
							TARGETS.map(({ value, label }) => h('option', { key: value, value }, label))
						),
						h(
							'button',
							{
								type: 'button',
								className: 'pad-btn pad-btn-primary',
								onClick: handleSend,
								disabled: sending
							},
							sending ? 'Sending…' : 'Send'
						)
					)
				),
		h(
			'main',
			{ className: 'pad-canvas' },
			hydrated
				? h(Excalidraw, {
						excalidrawAPI: setApi,
						initialData,
						onChange: handleSceneChange,
						onLibraryChange: handleLibraryChange,
						UIOptions: {
							canvasActions: {
								saveToActiveFile: false,
								loadScene: false,
								export: false,
								saveAsImage: false
							}
						}
					})
				: null,
			immersive
				? h(
						'div',
						{ className: 'pad-floating', role: 'region', 'aria-label': 'Fullscreen controls' },
						status.text
							? h(
									'span',
									{
										className: status.error
											? 'pad-floating-status pad-status-error'
											: 'pad-floating-status',
										role: 'status'
									},
									status.text
								)
							: null,
						h(
							'div',
							{ className: 'pad-floating-pill' },
							h(
								'button',
								{
									type: 'button',
									className: 'pad-btn pad-btn-primary',
									onClick: handleSend,
									disabled: sending
								},
								sending ? 'Sending…' : 'Send'
							),
							h(
								'button',
								{
									type: 'button',
									className: 'pad-btn',
									onClick: exitFullscreen,
									disabled: sending
								},
								'Exit fullscreen'
							)
						)
					)
				: null
		),
		h(DrawingsDrawer, {
			open: drawerOpen,
			busy: drawerBusy,
			drawings,
			activeDrawing,
			onClose: () => setDrawerOpen(false),
			onSaveCurrent: handleSaveCurrent,
			onSaveAs: handleSaveAs,
			onOpen: (id) => applySavedDrawing(id, false),
			onUseTemplate: (id) => applySavedDrawing(id, true),
			onDelete: handleDeleteDrawing
		})
	);
}

createRoot(document.getElementById('root')).render(h(DrawingPad));
