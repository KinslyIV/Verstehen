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

function authHeaders(token, json = false) {
	const headers = { 'X-Drawing-Pad-Token': token };
	if (json) headers['Content-Type'] = 'application/json';
	return headers;
}

async function requestJson(url, options) {
	const response = await fetch(url, options);
	const payload = await response.json().catch(() => ({}));
	if (!response.ok || !payload.ok) {
		throw new Error(payload.error || `Request failed (${response.status}).`);
	}
	return payload;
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
