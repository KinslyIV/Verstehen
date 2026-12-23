const DEFAULT_ACTIVE_TOOL = {
	type: 'freedraw',
	lastActiveTool: null,
	locked: true,
	customType: null
};

const PREF_KEYS = [
	'theme',
	'viewBackgroundColor',
	'currentItemStrokeColor',
	'currentItemBackgroundColor',
	'currentItemFillStyle',
	'currentItemStrokeWidth',
	'currentItemStrokeStyle',
	'currentItemRoughness',
	'currentItemOpacity',
	'currentItemFontFamily',
	'currentItemFontSize',
	'currentItemTextAlign',
	'currentItemStartArrowhead',
	'currentItemEndArrowhead',
	'currentItemRoundness',
	'gridModeEnabled',
	'zenModeEnabled'
];

const SCENE_APP_STATE_KEYS = ['viewBackgroundColor', 'gridModeEnabled'];
const TOKEN_STORAGE_KEY = 'verstehen-pad-token';
const DRAFT_STORAGE_KEY = 'verstehen-pad-draft';
const MAX_DRAFT_CHARS = 1_500_000;

export const REQUEST_TIMEOUT_MS = 15_000;
export const HEALTH_TIMEOUT_MS = 5_000;
export const SEND_TIMEOUT_MS = 40_000;

export function parseReconnectTarget(raw) {
	if (typeof raw !== 'string') return { token: '', navigateUrl: '' };
	const trimmed = raw.trim();
	if (!trimmed) return { token: '', navigateUrl: '' };
	try {
		const parsed = new URL(trimmed);
		if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
			const queryToken = parsed.searchParams.get('token')?.trim() || '';
			if (parsed.origin !== window.location.origin) {
				return { token: queryToken, navigateUrl: parsed.toString() };
			}
			if (queryToken) return { token: queryToken, navigateUrl: '' };
		}
	} catch {
		// Not a full URL; treat as a raw token string.
	}
	return { token: trimmed, navigateUrl: '' };
}

export function readStoredToken() {
	try {
		return window.localStorage.getItem(TOKEN_STORAGE_KEY) || '';
	} catch {
		return '';
	}
}

export function writeStoredToken(token) {
	try {
		if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
	} catch {
		// Ignore storage errors in private or restricted browsing modes.
	}
}

export function readDraft() {
	try {
		const raw = window.localStorage.getItem(DRAFT_STORAGE_KEY);
		if (!raw) return null;
		const parsed = JSON.parse(raw);
		if (!parsed || !Array.isArray(parsed.elements)) return null;
		const elements = parsed.elements.filter((item) => item && !item.isDeleted);
		if (!elements.length) return null;
		return {
			elements,
			appState: parsed.appState && typeof parsed.appState === 'object' ? parsed.appState : {},
			files: parsed.files && typeof parsed.files === 'object' ? parsed.files : {}
		};
	} catch {
		return null;
	}
}

export function writeDraft(elements, appState, allFiles) {
	try {
		const active = Array.isArray(elements)
			? elements.filter((item) => item && !item.isDeleted)
			: [];
		if (!active.length) {
			window.localStorage.removeItem(DRAFT_STORAGE_KEY);
			return;
		}
		const base = {
			elements: active,
			appState: pickSceneAppState(appState)
		};
		const withFiles = JSON.stringify({
			...base,
			files: activeFilesFor(active, allFiles)
		});
		if (withFiles.length <= MAX_DRAFT_CHARS) {
			window.localStorage.setItem(DRAFT_STORAGE_KEY, withFiles);
			return;
		}
		const withoutFiles = JSON.stringify(base);
		if (withoutFiles.length <= MAX_DRAFT_CHARS) {
			window.localStorage.setItem(DRAFT_STORAGE_KEY, withoutFiles);
		}
	} catch {
		// Ignore quota or storage errors.
	}
}

export function clearDraft() {
	try {
		window.localStorage.removeItem(DRAFT_STORAGE_KEY);
	} catch {
		// Ignore storage errors.
	}
}

function authHeaders(token, json = false) {
	const headers = {};
	if (token) headers['X-Drawing-Pad-Token'] = token;
	if (json) headers['Content-Type'] = 'application/json';
	return headers;
}

export async function fetchJsonWithTimeout(url, options = {}, timeoutMs = REQUEST_TIMEOUT_MS) {
	const controller = new AbortController();
	let timedOut = false;
	const timer = setTimeout(() => {
		timedOut = true;
		controller.abort();
	}, timeoutMs);
	const external = options.signal;
	const onExternalAbort = () => controller.abort();
	if (external) {
		if (external.aborted) controller.abort();
		else external.addEventListener('abort', onExternalAbort, { once: true });
	}
	try {
		const response = await fetch(url, {
			...options,
			signal: controller.signal
		});
		const payload = await response.json().catch(() => ({}));
		return { response, payload };
	} catch (error) {
		if (timedOut) {
			const timeoutError = new Error('Timed out reaching Verstehen.');
			timeoutError.name = 'TimeoutError';
			throw timeoutError;
		}
		throw error;
	} finally {
		clearTimeout(timer);
		if (external) external.removeEventListener('abort', onExternalAbort);
	}
}

async function requestJson(url, options, timeoutMs = REQUEST_TIMEOUT_MS) {
	const { response, payload } = await fetchJsonWithTimeout(url, options, timeoutMs);
	if (!response.ok || !payload.ok) {
		const error = new Error(payload.error || `Request failed (${response.status}).`);
		error.status = response.status;
		throw error;
	}
	return payload;
}

export async function checkHealth(token) {
	try {
		const { response, payload } = await fetchJsonWithTimeout(
			'/api/health',
			{ method: 'GET', headers: authHeaders(token) },
			HEALTH_TIMEOUT_MS
		);
		if (response.status === 403) return { ok: false, expired: true };
		if (response.ok && payload.ok) return { ok: true, expired: false };
		return {
			ok: false,
			expired: false,
			error: payload.error || `Server error (${response.status}).`
		};
	} catch (error) {
		return {
			ok: false,
			expired: false,
			error: error instanceof Error ? error.message : 'Could not reach Verstehen.'
		};
	}
}

export function pickPrefs(appState) {
	if (!appState || typeof appState !== 'object') return {};
	const prefs = {};
	for (const key of PREF_KEYS) {
		if (appState[key] !== undefined) prefs[key] = appState[key];
	}
	const tool = appState.activeTool;
	if (tool && typeof tool.type === 'string' && tool.type !== 'custom') {
		prefs.activeTool = {
			type: tool.type,
			lastActiveTool: null,
			locked: Boolean(tool.locked),
			customType: null
		};
	}
	return prefs;
}

export function buildInitialAppState(savedAppState) {
	const merged = { activeTool: DEFAULT_ACTIVE_TOOL };
	if (!savedAppState || typeof savedAppState !== 'object') return merged;
	for (const key of PREF_KEYS) {
		if (savedAppState[key] !== undefined) merged[key] = savedAppState[key];
	}
	const tool = savedAppState.activeTool;
	if (tool && typeof tool.type === 'string' && tool.type !== 'custom') {
		merged.activeTool = {
			type: tool.type,
			lastActiveTool: null,
			locked: Boolean(tool.locked),
			customType: null
		};
	}
	return merged;
}

export function pickSceneAppState(appState) {
	if (!appState || typeof appState !== 'object') return {};
	const picked = {};
	for (const key of SCENE_APP_STATE_KEYS) {
		if (appState[key] !== undefined) picked[key] = appState[key];
	}
	return picked;
}

export function activeFilesFor(elements, allFiles) {
	if (!allFiles || typeof allFiles !== 'object') return {};
	const used = new Set();
	for (const element of elements) {
		if (!element?.isDeleted && typeof element.fileId === 'string') {
			used.add(element.fileId);
		}
	}
	const result = {};
	for (const id of used) {
		if (allFiles[id]) result[id] = allFiles[id];
	}
	return result;
}

export async function fetchState(token) {
	return requestJson('/api/state', {
		method: 'GET',
		headers: authHeaders(token)
	});
}

export async function savePrefs(token, target, appState) {
	return requestJson('/api/prefs', {
		method: 'PUT',
		headers: authHeaders(token, true),
		body: JSON.stringify({ target, appState })
	});
}

export async function saveLibrary(token, libraryItems) {
	return requestJson('/api/library', {
		method: 'PUT',
		headers: authHeaders(token, true),
		body: JSON.stringify({ libraryItems })
	});
}

export async function createDrawing(token, payload) {
	const data = await requestJson('/api/drawings', {
		method: 'POST',
		headers: authHeaders(token, true),
		body: JSON.stringify(payload)
	});
	return data.drawing;
}

export async function loadDrawing(token, id) {
	const data = await requestJson(`/api/drawings/${encodeURIComponent(id)}`, {
		method: 'GET',
		headers: authHeaders(token)
	});
	return data.drawing;
}

export async function updateDrawing(token, id, payload) {
	const data = await requestJson(`/api/drawings/${encodeURIComponent(id)}`, {
		method: 'PUT',
		headers: authHeaders(token, true),
		body: JSON.stringify(payload)
	});
	return data.drawing;
}

export async function deleteDrawing(token, id) {
	await requestJson(`/api/drawings/${encodeURIComponent(id)}`, {
		method: 'DELETE',
		headers: authHeaders(token)
	});
}
