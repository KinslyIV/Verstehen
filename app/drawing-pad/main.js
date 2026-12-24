import '@excalidraw/excalidraw/index.css';
import './styles.css';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Excalidraw, exportToBlob } from '@excalidraw/excalidraw';
import { DrawingsDrawer } from './drawings-drawer.js';
import { addFigure } from './figures.js';
import {
	SEND_TIMEOUT_MS,
	activeFilesFor,
	buildInitialAppState,
	checkHealth,
	clearDraft,
	createDrawing,
	deleteDrawing,
	fetchJsonWithTimeout,
	fetchState,
	loadDrawing,
	parseReconnectTarget,
	pickPrefs,
	pickSceneAppState,
	readDraft,
	readStoredToken,
	saveLibrary,
	savePrefs,
	updateDrawing,
	writeDraft,
	writeStoredToken
} from './storage.js';

const h = React.createElement;
const PREFS_DEBOUNCE_MS = 400;
const DRAFT_DEBOUNCE_MS = 600;
const RECONNECT_BACKOFF_MS = [1000, 2000, 5000, 10_000];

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

function connectionLabel(connection) {
	if (connection === 'connected') return 'Connected';
	if (connection === 'expired') return 'Link expired';
	if (connection === 'offline') return 'Offline';
	if (connection === 'reconnecting') return 'Reconnecting…';
	return 'Connecting…';
}

function upsertDrawing(list, summary) {
	return [summary, ...list.filter((item) => item.id !== summary.id)];
}

function initialToken() {
	const urlToken = new URLSearchParams(window.location.search).get('token')?.trim() || '';
	if (urlToken) {
		writeStoredToken(urlToken);
		return urlToken;
	}
	return readStoredToken();
}

function DrawingPad() {
	const [api, setApi] = useState(null);
	const [hydrated, setHydrated] = useState(false);
	const [initialData, setInitialData] = useState(null);
	const [startupToken] = useState(initialToken);
	const [token, setToken] = useState(startupToken);
	const [connection, setConnection] = useState('connecting');
	const [reconnectOpen, setReconnectOpen] = useState(false);
	const [reconnectInput, setReconnectInput] = useState('');
	const [reconnectBusy, setReconnectBusy] = useState(false);
	const [reconnectError, setReconnectError] = useState('');
	const [reconnectNonce, setReconnectNonce] = useState(0);
	const [target, setTarget] = useState('lesson');
	const [sending, setSending] = useState(false);
	const [drawerOpen, setDrawerOpen] = useState(false);
	const [drawerBusy, setDrawerBusy] = useState(false);
	const [drawings, setDrawings] = useState([]);
	const [activeDrawing, setActiveDrawing] = useState(null);
	const [immersive, setImmersive] = useState(false);
	const [status, setStatus] = useState({ text: '', error: false });

	const targetRef = useRef(target);
	targetRef.current = target;
	const latestPrefsRef = useRef({});
	const savedPrefsJsonRef = useRef('');
	const savedLibraryJsonRef = useRef('[]');
	const prefsTimerRef = useRef(null);
	const draftTimerRef = useRef(null);
	const nativeFullscreenRef = useRef(false);

	useEffect(() => {
		let cancelled = false;
		(async () => {
			const draft = readDraft();
			try {
				const state = await fetchState(startupToken);
				if (cancelled) return;
				const savedTarget = state.prefs?.target || 'lesson';
				const savedAppState = buildInitialAppState({
					...state.prefs?.appState,
					...(draft?.appState || {})
				});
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
					elements: draft?.elements || [],
					appState: savedAppState,
					files: draft?.files || {},
					libraryItems
				});
			} catch (error) {
				if (cancelled) return;
				if (error && error.status === 403) {
					setConnection('expired');
					setStatus({
						text: 'Link expired. Tap Reconnect or scan the QR code in Verstehen again.',
						error: true
					});
				}
				const fallbackAppState = buildInitialAppState(draft?.appState || null);
				latestPrefsRef.current = pickPrefs(fallbackAppState);
				setInitialData({
					elements: draft?.elements || [],
					appState: fallbackAppState,
					files: draft?.files || {},
					libraryItems: []
				});
			} finally {
				if (!cancelled) setHydrated(true);
			}
		})();
		return () => {
			cancelled = true;
			if (prefsTimerRef.current) clearTimeout(prefsTimerRef.current);
			if (draftTimerRef.current) clearTimeout(draftTimerRef.current);
		};
	}, [startupToken]);

	const schedulePrefsSave = useCallback(
		(nextTarget, nextAppState) => {
			const payloadJson = JSON.stringify({ target: nextTarget, appState: nextAppState });
			if (prefsTimerRef.current) clearTimeout(prefsTimerRef.current);
			if (payloadJson === savedPrefsJsonRef.current) return;
			prefsTimerRef.current = setTimeout(() => {
				savedPrefsJsonRef.current = payloadJson;
				savePrefs(token, nextTarget, nextAppState).catch((error) => {
					if (error && error.status === 403) setConnection('expired');
				});
			}, PREFS_DEBOUNCE_MS);
		},
		[token]
	);

	useEffect(() => {
		if (!reconnectNonce) return;
		savedPrefsJsonRef.current = '';
		schedulePrefsSave(targetRef.current, latestPrefsRef.current);
	}, [reconnectNonce, schedulePrefsSave]);

	const handleSceneChange = useCallback(
		(elements, appState, files) => {
			const picked = pickPrefs(appState);
			latestPrefsRef.current = picked;
			schedulePrefsSave(targetRef.current, picked);
			if (draftTimerRef.current) clearTimeout(draftTimerRef.current);
			draftTimerRef.current = setTimeout(() => {
				writeDraft(elements, appState, files);
			}, DRAFT_DEBOUNCE_MS);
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
			saveLibrary(token, libraryItems).catch((error) => {
				savedLibraryJsonRef.current = '';
				if (error && error.status === 403) {
					setConnection('expired');
					setStatus({
						text: 'Link expired. Tap Reconnect or scan the QR code in Verstehen again.',
						error: true
					});
					return;
				}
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
		clearDraft();
		setActiveDrawing(null);
		setStatus({ text: 'Canvas cleared.', error: false });
	}, [api]);

	/** Keep SSE open only while the tab is visible so background tabs never exhaust HTTP/1.1 slots. */
	useEffect(() => {
		if (!api) return;
		let closed = false;
		let expired = false;
		let attempt = 0;
		let source = null;
		let retryTimer = null;

		const clearRetry = () => {
			if (retryTimer) {
				clearTimeout(retryTimer);
				retryTimer = null;
			}
		};

		const closeSource = () => {
			if (source) {
				source.close();
				source = null;
			}
		};

		const scheduleReconnect = () => {
			if (closed || expired || document.hidden) return;
			if (navigator.onLine === false) {
				setConnection('offline');
				return;
			}
			clearRetry();
			const delay = RECONNECT_BACKOFF_MS[Math.min(attempt, RECONNECT_BACKOFF_MS.length - 1)];
			attempt += 1;
			setConnection('reconnecting');
			retryTimer = setTimeout(() => {
				retryTimer = null;
				connect();
			}, delay);
		};

		const connect = () => {
			if (closed || expired || document.hidden) return;
			if (navigator.onLine === false) {
				setConnection('offline');
				return;
			}
			clearRetry();
			closeSource();
			setConnection((prev) => (prev === 'connected' ? 'connected' : 'connecting'));
			const query = token ? `?token=${encodeURIComponent(token)}` : '';
			const events = new EventSource(`/api/events${query}`);
			source = events;

			events.onopen = () => {
				if (closed || source !== events) return;
				attempt = 0;
				setConnection('connected');
			};

			events.addEventListener('expired', () => {
				if (closed || source !== events) return;
				expired = true;
				clearRetry();
				closeSource();
				setConnection('expired');
				setStatus({
					text: 'Link expired. Tap Reconnect or scan the QR code in Verstehen again.',
					error: true
				});
			});

			events.onmessage = async (event) => {
				if (closed || source !== events) return;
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
				if (closed || source !== events) return;
				closeSource();
				void (async () => {
					const health = await checkHealth(token);
					if (closed) return;
					if (health.expired) {
						expired = true;
						clearRetry();
						setConnection('expired');
						setStatus({
							text: 'Link expired. Tap Reconnect or scan the QR code in Verstehen again.',
							error: true
						});
						return;
					}
					if (health.ok) {
						attempt = 0;
						connect();
						return;
					}
					scheduleReconnect();
				})();
			};
		};

		const handleVisibility = () => {
			if (document.hidden) {
				clearRetry();
				closeSource();
			} else if (!expired) {
				attempt = 0;
				connect();
			}
		};

		const handlePageHide = () => {
			clearRetry();
			closeSource();
		};

		const handleOnline = () => {
			if (!expired && !document.hidden) {
				attempt = 0;
				connect();
			}
		};

		const handleOffline = () => {
			clearRetry();
			closeSource();
			setConnection('offline');
		};

		if (!document.hidden) connect();
		document.addEventListener('visibilitychange', handleVisibility);
		window.addEventListener('pagehide', handlePageHide);
		window.addEventListener('pageshow', handleOnline);
		window.addEventListener('online', handleOnline);
		window.addEventListener('offline', handleOffline);

		return () => {
			closed = true;
			clearRetry();
			closeSource();
			document.removeEventListener('visibilitychange', handleVisibility);
			window.removeEventListener('pagehide', handlePageHide);
			window.removeEventListener('pageshow', handleOnline);
			window.removeEventListener('online', handleOnline);
			window.removeEventListener('offline', handleOffline);
		};
	}, [api, token, reconnectNonce]);

	const handleReconnectSubmit = useCallback(
		async (event) => {
			event.preventDefault();
			const { token: parsedToken, navigateUrl } = parseReconnectTarget(reconnectInput);
			if (navigateUrl) {
				window.location.assign(navigateUrl);
				return;
			}
			const candidate = parsedToken || token;
			if (!candidate) {
				setReconnectError('Paste the link or token from Verstehen.');
				return;
			}
			setReconnectBusy(true);
			setReconnectError('');
			try {
				const health = await checkHealth(candidate);
				if (!health.ok) {
					setReconnectError(
						health.expired
							? 'That link or token is invalid or expired. Copy the current one from Verstehen.'
							: health.error || 'Could not reach Verstehen.'
					);
					return;
				}
				writeStoredToken(candidate);
				try {
					window.history.replaceState(null, '', `/?token=${encodeURIComponent(candidate)}`);
				} catch {
					// Ignore history restrictions.
				}
				setToken(candidate);
				setReconnectNonce((count) => count + 1);
				setConnection('connected');
				setReconnectOpen(false);
				setReconnectInput('');
				setStatus({ text: 'Reconnected to Verstehen.', error: false });
				try {
					const state = await fetchState(candidate);
					if (Array.isArray(state.drawings)) setDrawings(state.drawings);
				} catch {
					// Keep working with the current canvas if state refresh fails.
				}
			} finally {
				setReconnectBusy(false);
			}
		},
		[reconnectInput, token]
	);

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
				if (error && error.status === 403) setConnection('expired');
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
			if (error && error.status === 403) setConnection('expired');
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
				if (error && error.status === 403) setConnection('expired');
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
				if (error && error.status === 403) setConnection('expired');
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
			const headers = {
				'Content-Type': 'image/png',
				'X-Drawing-Pad-Target': target
			};
			if (token) headers['X-Drawing-Pad-Token'] = token;
			const { response, payload } = await fetchJsonWithTimeout(
				'/api/send',
				{
					method: 'POST',
					headers,
					body: blob
				},
				SEND_TIMEOUT_MS
			);
			if (response.status === 403) {
				setConnection('expired');
				setStatus({
					text: payload.error || 'Link expired. Tap Reconnect or scan the QR code again.',
					error: true
				});
				return;
			}
			if (!response.ok || !payload.ok) {
				setStatus({
					text: payload.error || `Could not send (${response.status}).`,
					error: true
				});
				return;
			}
			setConnection('connected');
			setStatus({
				text: `Attached to ${targetLabel(payload.target)}!`,
				error: false
			});
		} catch (error) {
			setConnection(navigator.onLine === false ? 'offline' : 'reconnecting');
			const message =
				error instanceof Error && error.name === 'TimeoutError'
					? 'Timed out reaching Verstehen. Check your connection and tap Send again.'
					: error instanceof Error
						? error.message
						: 'Network error while sending.';
			setStatus({ text: message, error: true });
		} finally {
			setSending(false);
		}
	}, [api, sending, target, token]);

	const openReconnect = useCallback(() => {
		setReconnectError('');
		setReconnectOpen(true);
	}, []);

	const savedLabel = drawings.length ? `Saved (${drawings.length})` : 'Saved';
	const connIndicator = h('span', {
		className: `pad-conn-dot pad-conn-${connection}`,
		title: connectionLabel(connection),
		'aria-label': connectionLabel(connection)
	});
	const reconnectBtn =
		connection === 'expired' || connection === 'offline' || connection === 'reconnecting'
			? h(
					'button',
					{
						type: 'button',
						className: 'pad-btn pad-btn-warn',
						onClick: openReconnect,
						disabled: sending
					},
					'Reconnect'
				)
			: null;

	return h(
		'div',
		{ className: immersive ? 'pad-shell pad-shell-immersive' : 'pad-shell' },
		immersive
			? null
			: h(
					'header',
					{ className: 'pad-bar' },
					h('span', { className: 'pad-brand' }, connIndicator, 'Verstehen Pad'),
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
						reconnectBtn,
						h(
							'button',
							{
								type: 'button',
								className: 'pad-btn',
								onClick: () => setDrawerOpen(true),
								disabled: sending
							},
							savedLabel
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
							connIndicator,
							reconnectBtn,
							h(
								'button',
								{
									type: 'button',
									className: 'pad-btn',
									onClick: () => setDrawerOpen(true),
									disabled: sending
								},
								savedLabel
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
		}),
		reconnectOpen
			? h(
					'div',
					{
						className: 'pad-modal-backdrop',
						onClick: (event) => {
							if (event.target === event.currentTarget && !reconnectBusy) setReconnectOpen(false);
						}
					},
					h(
						'div',
						{
							className: 'pad-modal',
							role: 'dialog',
							'aria-modal': 'true',
							'aria-label': 'Reconnect to Verstehen'
						},
						h(
							'div',
							{ className: 'pad-modal-header' },
							h('h2', { className: 'pad-drawer-title' }, 'Reconnect to Verstehen'),
							h(
								'button',
								{
									type: 'button',
									className: 'pad-btn pad-btn-sm',
									onClick: () => setReconnectOpen(false),
									disabled: reconnectBusy
								},
								'Close'
							)
						),
						h(
							'p',
							{ className: 'pad-modal-copy' },
							'Your current canvas stays intact. Paste a new link or token from Verstehen, or tap Connect to retry your saved link.'
						),
						h(
							'form',
							{ className: 'pad-modal-form', onSubmit: handleReconnectSubmit },
							h('input', {
								type: 'text',
								className: 'pad-input',
								placeholder: 'Paste new link or token (optional)',
								'aria-label': 'New link or token',
								value: reconnectInput,
								onChange: (event) => setReconnectInput(event.target.value),
								disabled: reconnectBusy,
								autoComplete: 'off',
								spellCheck: false
							}),
							h(
								'button',
								{
									type: 'submit',
									className: 'pad-btn pad-btn-primary',
									disabled: reconnectBusy
								},
								reconnectBusy ? 'Connecting…' : 'Connect'
							)
						),
						reconnectError
							? h('p', { className: 'pad-modal-error', role: 'alert' }, reconnectError)
							: null
					)
				)
			: null
	);
}

createRoot(document.getElementById('root')).render(h(DrawingPad));
