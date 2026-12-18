const PAD_ICON = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M8 15l7-7 2 2-7 7-3 1 1-3z"/></svg>`;

function decodeBase64(value) {
	const binary = atob(value);
	const bytes = new Uint8Array(binary.length);
	for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
	return bytes;
}

function targetLabel(target) {
	if (target === 'question') return 'question answer';
	if (target === 'practice') return 'practice thinking';
	if (target === 'side-chat') return 'side chat';
	if (target === 'notes') return 'notes';
	return 'composer';
}

export function activate(ctx) {
	let activeDialog = null;
	let dialogRefresh = null;

	ctx.app.registerDrawingPadSender(async (item) => {
		const result = await ctx.backend.push_to_pad(item);
		if (result.error) throw new Error(result.error);
		return { clients: result.clients };
	});

	ctx.onNotification('drawing-received', async (payload) => {
		const id = payload && typeof payload.id === 'string' ? payload.id : '';
		if (!id) return;
		try {
			const drawing = await ctx.backend.get_drawing(id);
			if (!drawing || drawing.error || typeof drawing.base64 !== 'string') {
				await ctx.backend.ack_drawing({
					id,
					ok: false,
					reason: drawing?.error || 'Could not load drawing.'
				});
				return;
			}
			const file = new File([decodeBase64(drawing.base64)], drawing.filename || 'drawing.png', {
				type: 'image/png'
			});
			const result = await ctx.app.attachSessionImages([file], { target: drawing.target });
			await ctx.backend.ack_drawing({
				id,
				ok: result.ok,
				target: result.ok ? result.target : null,
				reason: result.ok ? null : result.reason
			});
			if (dialogRefresh) {
				dialogRefresh(
					result.ok
						? `Attached drawing to ${targetLabel(result.target)}.`
						: result.reason,
					!result.ok
				);
			}
		} catch (error) {
			const reason = error instanceof Error ? error.message : String(error);
			try {
				await ctx.backend.ack_drawing({ id, ok: false, reason });
			} catch {
				// Ignore ack failures when the plugin is shutting down.
			}
		}
	});

	function mountDialog(container, signal) {
		container.classList.add('dp-dialog');
		container.innerHTML = `
			<div class="dp-header">
				<h3>Drawing Pad</h3>
				<p class="dp-subtitle">Scan on your tablet or phone (same Wi-Fi or Tailscale). Send drawings to your lesson, side chat, or open note, and send figures back to the pad.</p>
			</div>
			<div class="dp-qr-wrap" data-qr></div>
			<div class="dp-controls">
				<label class="dp-field" data-host-wrap hidden>
					<span>Network address</span>
					<select data-host></select>
				</label>
				<div class="dp-url-row">
					<input type="text" readonly data-url aria-label="Drawing pad URL" spellcheck="false" />
					<button type="button" class="dp-btn" data-copy>Copy</button>
				</div>
				<div class="dp-actions">
					<button type="button" class="dp-btn" data-rotate>New link</button>
					<button type="button" class="dp-btn dp-btn-ghost" data-settings>Settings</button>
				</div>
			</div>
			<p class="dp-status" data-status role="status">Starting server…</p>
			<p class="dp-hint" data-hint hidden></p>
		`;

		const qrWrap = container.querySelector('[data-qr]');
		const hostWrap = container.querySelector('[data-host-wrap]');
		const hostSelect = container.querySelector('[data-host]');
		const urlInput = container.querySelector('[data-url]');
		const copyBtn = container.querySelector('[data-copy]');
		const rotateBtn = container.querySelector('[data-rotate]');
		const settingsBtn = container.querySelector('[data-settings]');
		const statusEl = container.querySelector('[data-status]');
		const hintEl = container.querySelector('[data-hint]');

		let currentHost = '';
		let currentUrl = '';

		function setStatus(text, isError = false) {
			statusEl.textContent = text;
			statusEl.classList.toggle('dp-error', isError);
		}

		function render(state, overrideMessage = null) {
			currentHost = state.host;
			currentUrl = state.url;
			qrWrap.innerHTML = state.qrSvg;
			urlInput.value = state.url;
			hostWrap.hidden = !state.hosts || state.hosts.length <= 1;
			hostSelect.replaceChildren();
			for (const host of state.hosts || []) {
				hostSelect.add(new Option(host, host, host === state.host, host === state.host));
			}
			if (overrideMessage) {
				setStatus(overrideMessage);
			} else if (!state.assetsBuilt) {
				setStatus('Drawing pad web assets are not built yet.', true);
			} else if (state.portWarning) {
				setStatus(state.portWarning, true);
			} else if (state.receivedCount > 0) {
				setStatus(
					`Listening on port ${state.port} · ${state.receivedCount} drawing${state.receivedCount === 1 ? '' : 's'} received.`
				);
			} else {
				setStatus(`Listening on port ${state.port} · Waiting for a drawing…`);
			}
			hintEl.hidden = !state.port;
			hintEl.textContent = state.port
				? `Unreachable from phone? Allow TCP port ${state.port} in your firewall.`
				: '';
		}

		async function load(host = undefined, overrideMessage = null) {
			try {
				const state = await ctx.backend.status(host ? { host } : undefined);
				if (signal.aborted) return;
				render(state, overrideMessage);
			} catch (error) {
				if (!signal.aborted) setStatus(error instanceof Error ? error.message : String(error), true);
			}
		}

		hostSelect.addEventListener('change', () => {
			void load(hostSelect.value);
		});

		copyBtn.addEventListener('click', async () => {
			if (!currentUrl) return;
			try {
				await navigator.clipboard.writeText(currentUrl);
				copyBtn.textContent = 'Copied';
				setTimeout(() => {
					if (!signal.aborted) copyBtn.textContent = 'Copy';
				}, 1500);
			} catch {
				urlInput.select();
				setStatus('Could not access clipboard; copy the selected URL.', true);
			}
		});

		rotateBtn.addEventListener('click', async () => {
			rotateBtn.disabled = true;
			try {
				const state = await ctx.backend.rotate_token(currentHost ? { host: currentHost } : undefined);
				if (!signal.aborted) render(state, 'Link rotated. Previous QR codes no longer work.');
			} catch (error) {
				if (!signal.aborted) setStatus(error instanceof Error ? error.message : String(error), true);
			} finally {
				if (!signal.aborted) rotateBtn.disabled = false;
			}
		});

		settingsBtn.addEventListener('click', () => {
			activeDialog?.dispose();
			ctx.app.openSettings();
		});

		dialogRefresh = (message, isError = false) => {
			if (signal.aborted) return;
			if (isError) setStatus(message, true);
			else void load(currentHost || undefined, message);
		};

		void load();
		return () => {
			dialogRefresh = null;
		};
	}

	function openPadDialog() {
		activeDialog?.dispose();
		activeDialog = ctx.ui.openDialog(
			{
				title: 'Drawing Pad',
				content: mountDialog,
				onClose: () => {
					activeDialog = null;
					dialogRefresh = null;
				}
			},
			{ signal: ctx.signal }
		);
	}

	ctx.registerAction({
		id: 'open',
		name: 'Drawing pad',
		icon: PAD_ICON,
		run: openPadDialog
	});
	ctx.placeAction({
		id: 'session-drawing-pad',
		actionId: 'open',
		location: 'top-bar',
		sessions: ['teaching', 'practice', 'chat']
	});

	ctx.registerSettings({
		mount(container, signal) {
			container.classList.add('dp-settings');
			container.innerHTML = `
				<form class="dp-settings-form">
					<label class="dp-field">
						<span>Port <em>(default 8766; 0 = automatic)</em></span>
						<input type="number" name="port" min="0" max="65535" step="1" value="8766" />
					</label>
					<label class="dp-field">
						<span>Advertised host or IP <em>(optional, e.g. Tailscale IP)</em></span>
						<input type="text" name="host" placeholder="Auto-detect LAN IP" spellcheck="false" />
					</label>
					<div class="dp-actions">
						<button type="submit" class="dp-btn dp-btn-primary">Save</button>
					</div>
					<p class="dp-status" data-status role="status"></p>
				</form>
			`;
			const form = container.querySelector('form');
			const portInput = form.elements.namedItem('port');
			const hostInput = form.elements.namedItem('host');
			const submitBtn = form.querySelector('[type=submit]');
			const statusEl = container.querySelector('[data-status]');

			function setStatus(text, isError = false) {
				statusEl.textContent = text;
				statusEl.classList.toggle('dp-error', isError);
			}

			void (async () => {
				try {
					const saved = await ctx.backend.get_settings();
					if (signal.aborted) return;
					portInput.value = String(saved.port ?? 0);
					hostInput.value = saved.host ?? '';
					if (saved.portWarning) setStatus(saved.portWarning, true);
				} catch (error) {
					if (!signal.aborted) setStatus(error instanceof Error ? error.message : String(error), true);
				}
			})();

			form.addEventListener('submit', async (event) => {
				event.preventDefault();
				submitBtn.disabled = true;
				setStatus('Saving…');
				try {
					const port = Number.parseInt(portInput.value || '0', 10);
					const result = await ctx.backend.save_settings({
						port: Number.isNaN(port) ? 0 : port,
						host: hostInput.value
					});
					if (signal.aborted) return;
					if (result.error) {
						setStatus(result.error, true);
					} else {
						setStatus(`Saved. Server listening on port ${result.status.port}.`);
					}
				} catch (error) {
					if (!signal.aborted) setStatus(error instanceof Error ? error.message : String(error), true);
				} finally {
					if (!signal.aborted) submitBtn.disabled = false;
				}
			});
		}
	});
}
