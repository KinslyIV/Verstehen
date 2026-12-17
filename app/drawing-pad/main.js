import '@excalidraw/excalidraw/index.css';
import './styles.css';

import React, { useCallback, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Excalidraw, exportToBlob } from '@excalidraw/excalidraw';

const h = React.createElement;

function targetLabel(target) {
	if (target === 'question') return 'question answer';
	if (target === 'practice') return 'practice thinking';
	return 'composer';
}

function DrawingPad() {
	const apiRef = useRef(null);
	const [sending, setSending] = useState(false);
	const [status, setStatus] = useState({ text: '', error: false });
	const token = new URLSearchParams(window.location.search).get('token') ?? '';

	const handleClear = useCallback(() => {
		const api = apiRef.current;
		if (!api) return;
		api.updateScene({ elements: [] });
		api.setActiveTool({ type: 'freedraw', locked: true });
		setStatus({ text: 'Canvas cleared.', error: false });
	}, []);

	const handleSend = useCallback(async () => {
		const api = apiRef.current;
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
					'X-Drawing-Pad-Token': token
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
	}, [sending, token]);

	return h(
		'div',
		{ className: 'pad-shell' },
		h(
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
						onClick: handleClear,
						disabled: sending
					},
					'Clear'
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
			h(Excalidraw, {
				excalidrawAPI: (api) => {
					apiRef.current = api;
				},
				initialData: {
					appState: {
						activeTool: {
							type: 'freedraw',
							lastActiveTool: null,
							locked: true,
							customType: null
						}
					}
				},
				UIOptions: {
					canvasActions: {
						saveToActiveFile: false,
						loadScene: false,
						export: false,
						saveAsImage: false
					}
				}
			})
		)
	);
}

createRoot(document.getElementById('root')).render(h(DrawingPad));
