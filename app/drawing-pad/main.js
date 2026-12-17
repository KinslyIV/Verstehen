import '@excalidraw/excalidraw/index.css';
import './styles.css';

import React, { useCallback, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Excalidraw, exportToBlob } from '@excalidraw/excalidraw';
import { addFigure } from './figures.js';

const h = React.createElement;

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

function DrawingPad() {
	const [api, setApi] = useState(null);
	const [target, setTarget] = useState('lesson');
	const [sending, setSending] = useState(false);
	const [status, setStatus] = useState({ text: '', error: false });
	const token = new URLSearchParams(window.location.search).get('token') ?? '';

	const handleClear = useCallback(() => {
		if (!api) return;
		api.updateScene({ elements: [] });
		api.setActiveTool({ type: 'freedraw', locked: true });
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
					'select',
					{
						className: 'pad-btn pad-target',
						'aria-label': 'Send to',
						value: target,
						onChange: (event) => setTarget(event.target.value),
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
			h(Excalidraw, {
				excalidrawAPI: setApi,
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
