import { goto } from '$app/navigation';
import { resolve } from '$app/paths';
import {
	clientMode,
	dropToken,
	isPaired,
	loadConnection,
	parseServerAddress,
	saveConnection,
	type ServerConnection
} from './connection';
import type { components, operations, paths } from './schema';

export type SessionDetail = components['schemas']['SessionDetail'];
export type SessionItem = components['schemas']['SessionItem'];
export type SessionStats = components['schemas']['SessionStats'];
export type SessionKind = SessionItem['kind'];
export type Entry = SessionDetail['entries'][number];
export type ToolResult = components['schemas']['ToolResultEntry'];
export type FileAccess = components['schemas']['FileAccessSettings'];
export type ToolCallPart = components['schemas']['ToolCallPart'];
export type QuestionAnswer = components['schemas']['QuestionAnswer'];
export type ReconcileLayoutBody =
	operations['reconcile_code_session_api_code_sessions__session_id__layout_put']['requestBody']['content']['application/json'];
export type DismissInput = components['schemas']['DismissInput'];
export type TurnInput = components['schemas']['TurnInput'];
export type TurnEvent = components['schemas']['TurnEvent'];
export type Notification = components['schemas']['Notification'];
export type ModelPick = components['schemas']['ModelPick'];
export type ModelCatalog = components['schemas']['ModelCatalog'];
export type CatalogModel = components['schemas']['CatalogModel'];
export type Settings = components['schemas']['Settings'];
export type SettingsStatus = components['schemas']['SettingsStatus'];
export type ModelSlots = components['schemas']['ModelSlots'];
export type Account = components['schemas']['Account'];
export type BinaryStatus = components['schemas']['BinaryStatus'];
export type CodexStatus = components['schemas']['CodexStatus'];
export type CodexSignIn = components['schemas']['CodexSignIn'];
export type SignInStatus = components['schemas']['SignInStatus'];
export type GraphSnapshot = components['schemas']['GraphSnapshot'];
export type GraphTitles = components['schemas']['GraphTitles'];
export type ConversationSource = components['schemas']['ConversationSource'];
export type GraphNode = components['schemas']['GraphNode'];
export type GraphChain = components['schemas']['GraphChain'];
export type GraphRenderSettings = components['schemas']['GraphRenderSettings'];
export type RegionTuning = components['schemas']['RegionTuning'];
export type PhysicsTuning = components['schemas']['PhysicsTuning'];
export type GraphCostSummary = components['schemas']['GraphCostSummary'];
export type CostTotals = components['schemas']['CostTotals'];
export type RunningExtraction = components['schemas']['RunningExtraction'];
export type ImportResult = components['schemas']['ImportResult'];
export type SourceDirectory = components['schemas']['SourceDirectory'];
export type SourceEntry = components['schemas']['SourceEntry'];
export type SourceFolder = components['schemas']['SourceFolder'];
export type SourceOrganization = components['schemas']['SourceOrganization'];
export type SourcePlacement = components['schemas']['SourcePlacement'];
export type SessionCoverage = components['schemas']['SessionCoverage'];
export type GraphContext = components['schemas']['GraphContext'];
export type PlannedLesson = components['schemas']['PlannedLesson'];
export type StationPlan = components['schemas']['StationPlan'];
export type Station = components['schemas']['Station'];
export type StationIdea = components['schemas']['StationIdea'];
export type PracticeAttempt = components['schemas']['PracticeAttempt'];
export type SyncStatusResponse = components['schemas']['SyncStatusResponse'];
export type ServerInstallStatus = components['schemas']['ServerInstallStatus'];
export type InstallStep = components['schemas']['InstallStep'];
export type HostKeyChallenge = components['schemas']['HostKeyChallenge'];
export type ServerSignInStarted = components['schemas']['ServerSignInStarted'];
export type ServerSignInHostKeyRequired = components['schemas']['ServerSignInHostKeyRequired'];
export type ServerSignInPasswordRequired = components['schemas']['ServerSignInPasswordRequired'];
export type ServerSignInResponse =
	ServerSignInStarted | ServerSignInHostKeyRequired | ServerSignInPasswordRequired;
export type ServerInstallInput = components['schemas']['ServerInstallInput'];
export type TrustHostInput = components['schemas']['TrustHostInput'];
export type ServerConnectInput = components['schemas']['ServerConnectInput'];
export type ServerChatGPTSignInInput = components['schemas']['ServerChatGPTSignInInput'];
export type Device = components['schemas']['Device'];
export type PairingCodeResponse = components['schemas']['PairingCodeResponse'];
export type PromptSegment = components['schemas']['PromptSegment'];
export type PromptSegments = components['schemas']['PromptSegments'];
export type PluginInfo = components['schemas']['PluginInfo'];
export type PluginList = components['schemas']['PluginList'];
export type CodeSessionDetail = components['schemas']['CodeSessionDetail'];
export type CodeDemoItem = components['schemas']['DemoItem'];
export type CodeDemoDetail = components['schemas']['DemoDetail'];
export type TerminalAgent = components['schemas']['TerminalAgent'];
export type PaneKind = TerminalAgent['kind'];
export type ReconciledLayout = components['schemas']['ReconciledLayout'];
export type ProposalOutcome = components['schemas']['ProposalOutcome'];
export type SyllabusList = components['schemas']['SyllabusList'];
export type FolderSyllabusView = components['schemas']['FolderSyllabusView'];
export type SyllabusBlockView = components['schemas']['SyllabusBlockView'];
export type SyllabusBlock = components['schemas']['SyllabusBlock'];
export type SyllabusBlockPatch = components['schemas']['SyllabusBlockPatch'];
export type SyllabusSaveInput = components['schemas']['SyllabusSaveInput'];
export type SyllabusLaunchInput = components['schemas']['SyllabusLaunchInput'];
export type SyllabusLaunchResult = components['schemas']['SyllabusLaunchResult'];
export type CoverageReport = components['schemas']['CoverageReport'];
export type BlockCoverage = components['schemas']['BlockCoverage'];
export type ObjectiveCoverage = components['schemas']['ObjectiveCoverage'];
export type ResolvedConcept = components['schemas']['ResolvedConcept'];
export type ResolvedSession = components['schemas']['ResolvedSession'];
export type SyllabusBlockLink = components['schemas']['SyllabusBlockLink'];
export type SessionFilesState = components['schemas']['SessionFilesState'];
export type AttachedItem = components['schemas']['AttachedItem'];
export type InheritedItem = components['schemas']['InheritedItem'];
export type FolderFilesState = components['schemas']['FolderFilesState'];
export type TreeEntry = components['schemas']['TreeEntry'];
export type OpenFileTab = components['schemas']['OpenFileTab'];
export type SessionViewerState = components['schemas']['SessionViewerState'];
export type SessionNotes = components['schemas']['SessionNotes'];
export type NoteItem = components['schemas']['NoteItem'];
export type NotesCollectionInfo = components['schemas']['NotesCollectionInfo'];
export type NoteContent = components['schemas']['NoteContent'];
export type FileReference = components['schemas']['FileReference'];
export type LessonReference = components['schemas']['LessonReference'];
export type Reference = FileReference | LessonReference;
export type UserImage = components['schemas']['UserImage'];
export type RewindTarget = components['schemas']['RewindTarget'];
export type RewindPreview = components['schemas']['RewindPreview'];
export type PreviewKind = NonNullable<TreeEntry['preview']>;
export type DeleteMode = 'preserve-graph' | 'delete-nodes';
export class ApiError extends Error {
	constructor(
		public status: number,
		public code: string | undefined,
		message: string,
		public reason?: string,
		public missing?: string[],
		public preview?: RewindPreview
	) {
		super(message);
	}
}

/** Forgets the token the server rejected and goes to /pair, unless a newer pairing replaced it. */
async function returnToPairing(rejectedToken: string | undefined): Promise<void> {
	if (await dropToken(rejectedToken)) await goto(resolve('/pair'));
}

interface Endpoint {
	base: string;
	auth: Record<string, string>;
	rejectedToken?: string;
}

/** Where requests go and how they authenticate: the app's own server, or the paired server. */
async function endpoint(): Promise<Endpoint> {
	if (clientMode() === 'sidecar') return { base: '', auth: {} };
	const connection = await loadConnection();
	if (!isPaired(connection)) {
		await returnToPairing(connection.token);
		throw new ApiError(401, undefined, 'This device is not paired with a server.');
	}
	return {
		base: connection.server_url,
		auth: { authorization: `Bearer ${connection.token}` },
		rejectedToken: connection.token
	};
}

/** `json`, when given, is sent as the JSON request body. */
interface RequestOptions extends RequestInit {
	json?: unknown;
}

async function request(path: string, { json, ...init }: RequestOptions = {}): Promise<Response> {
	if (json !== undefined) init.body = JSON.stringify(json);
	const { base, auth, rejectedToken } = await endpoint();
	const response = await fetch(`${base}${path}`, {
		...init,
		...(clientMode() === 'remote' ? { redirect: 'error' } : {}),
		headers: {
			...(json !== undefined ? { 'content-type': 'application/json' } : {}),
			...init.headers,
			...auth
		}
	});
	if (response.status === 401 && clientMode() === 'remote') await returnToPairing(rejectedToken);
	if (!response.ok) {
		const body = await response.json().catch(() => ({}));
		throw new ApiError(
			response.status,
			body.code,
			body.error ?? `HTTP ${response.status}: ${response.statusText}`,
			body.reason,
			body.missing,
			body.preview
		);
	}
	return response;
}

async function requestJson<T>(path: string, options?: RequestOptions): Promise<T> {
	return (await request(path, options)).json();
}

/** Sends a non-streaming request and drains its body so navigation cannot abort an unread response. */
async function requestSettled(path: string, options?: RequestOptions): Promise<Response> {
	const response = await request(path, options);
	await response.text();
	return response;
}

/** Redeems a pairing code with the server at `address` and returns the new connection. */
export async function pairDevice(
	address: string,
	code: string,
	deviceName: string
): Promise<ServerConnection> {
	const server_url = parseServerAddress(address);
	let response: Response;
	try {
		response = await fetch(`${server_url}/api/auth/pair`, {
			method: 'POST',
			redirect: 'error',
			headers: { 'content-type': 'application/json' },
			body: JSON.stringify({ code: code.trim().toUpperCase(), device_name: deviceName.trim() })
		});
	} catch {
		throw new Error(
			`Can't reach ${server_url}. Check the address and that Tailscale is connected.`
		);
	}
	if (response.status === 429)
		throw new Error('Too many wrong codes. Wait a few minutes, then try again.');
	if (response.status === 400)
		throw new Error('That code is invalid or has expired. Create a new one on the laptop.');
	if (!response.ok) throw new Error(`The server refused pairing (HTTP ${response.status}).`);
	const paired: { device_id: string; token: string } = await response.json();
	const connection = { server_url, device_id: paired.device_id, token: paired.token };
	await saveConnection(connection);
	return connection;
}

export async function health(): Promise<{ status: string; desktop?: boolean }> {
	return requestJson('/api/health');
}

export type BackgroundStatus = components['schemas']['BackgroundStatus'];
export type QuitMode = components['schemas']['QuitRequest']['mode'];

export async function getBackground(): Promise<BackgroundStatus> {
	return requestJson('/api/background');
}
export async function setKeepRunning(keep_running: boolean): Promise<BackgroundStatus> {
	return requestJson('/api/background', { method: 'PUT', json: { keep_running } });
}
/** Quits the background backend, closing its windows; `if-finished` only when nothing is unfinished. */
export async function quitBackground(mode: QuitMode): Promise<BackgroundStatus> {
	return requestJson('/api/background/quit', { method: 'POST', json: { mode } });
}
export async function cancelQuit(): Promise<BackgroundStatus> {
	return requestJson('/api/background/quit', { method: 'DELETE' });
}
export async function listSessions(signal?: AbortSignal): Promise<SessionItem[]> {
	return (await requestJson<{ sessions: SessionItem[] }>('/api/sessions', { signal })).sessions;
}
export async function createSession(
	title: string,
	model?: ModelPick | null,
	graph_context?: GraphContext,
	kind: SessionKind = 'teach',
	folder_id?: string,
	client_request_id?: string,
	attachedPaths: string[] = []
): Promise<components['schemas']['Created']> {
	return requestJson('/api/sessions', {
		method: 'POST',
		json: {
			title,
			model,
			graph_context,
			kind,
			folder_id,
			...(client_request_id ? { client_request_id } : {}),
			...(attachedPaths.length ? { attached_paths: attachedPaths } : {})
		}
	});
}
const sessionPath = (id: string) => `/api/sessions/${encodeURIComponent(id)}`;

const filesPath = (id: string) => `/api/files/sessions/${encodeURIComponent(id)}`;
export async function pickSessionFolder(): Promise<string | null> {
	return (await requestJson<{ path: string | null }>('/api/files/pick-folder', { method: 'POST' }))
		.path;
}
export async function pickSessionFiles(): Promise<string[]> {
	return (await requestJson<{ paths: string[] }>('/api/files/pick-files', { method: 'POST' }))
		.paths;
}
export async function getSessionFiles(
	id: string,
	signal?: AbortSignal
): Promise<SessionFilesState> {
	return requestJson(filesPath(id), { signal });
}
export async function attachSessionFiles(id: string, paths: string[]): Promise<SessionFilesState> {
	return requestJson(`${filesPath(id)}/attachments`, { method: 'POST', json: { paths } });
}
export async function detachSessionFile(id: string, path: string): Promise<SessionFilesState> {
	return requestJson(`${filesPath(id)}/attachments?path=${encodeURIComponent(path)}`, {
		method: 'DELETE'
	});
}
const folderFilesPath = (id: string) => `/api/files/folders/${encodeURIComponent(id)}`;
export async function getFolderFiles(id: string, signal?: AbortSignal): Promise<FolderFilesState> {
	return requestJson(folderFilesPath(id), { signal });
}
export async function attachFolderFiles(id: string, paths: string[]): Promise<FolderFilesState> {
	return requestJson(`${folderFilesPath(id)}/attachments`, { method: 'POST', json: { paths } });
}
export async function detachFolderFile(id: string, path: string): Promise<FolderFilesState> {
	return requestJson(`${folderFilesPath(id)}/attachments?path=${encodeURIComponent(path)}`, {
		method: 'DELETE'
	});
}
export async function listFolderTree(
	folderId: string,
	root: string,
	rel = '',
	signal?: AbortSignal
): Promise<TreeEntry[]> {
	const query = `root=${encodeURIComponent(root)}&rel=${encodeURIComponent(rel)}`;
	return requestJson(`${folderFilesPath(folderId)}/tree?${query}`, { signal });
}
export const folderFileContentPrefix = (folderId: string) =>
	`${folderFilesPath(folderId)}/content?path=`;
/** The same-origin URL the viewer's `<img>` loads a folder file from. */
export const folderFileContentUrl = (folderId: string, path: string, reloadToken = 0) =>
	`${folderFileContentPrefix(folderId)}${encodeURIComponent(path)}${reloadToken > 0 ? `&v=${reloadToken}` : ''}`;
export async function readFolderFileText(
	folderId: string,
	path: string,
	signal?: AbortSignal
): Promise<string> {
	return (await request(folderFileContentUrl(folderId, path), { signal })).text();
}
export async function revealFolderFile(folderId: string, path: string): Promise<void> {
	await requestSettled(`${folderFilesPath(folderId)}/reveal`, { method: 'POST', json: { path } });
}
export async function listSessionFileTree(
	id: string,
	root: string,
	rel = '',
	signal?: AbortSignal
): Promise<TreeEntry[]> {
	const query = `root=${encodeURIComponent(root)}&rel=${encodeURIComponent(rel)}`;
	return requestJson(`${filesPath(id)}/tree?${query}`, { signal });
}
export async function saveSessionViewerState(
	id: string,
	state: SessionViewerState
): Promise<SessionFilesState> {
	return requestJson(`${filesPath(id)}/state`, { method: 'PUT', json: state });
}
export const sessionFileContentPrefix = (id: string) => `${filesPath(id)}/content?path=`;
/** The same-origin URL the viewer's `<img>` loads an attached file from. */
export const sessionFileContentUrl = (id: string, path: string, reloadToken = 0) =>
	`${sessionFileContentPrefix(id)}${encodeURIComponent(path)}${reloadToken > 0 ? `&v=${reloadToken}` : ''}`;
export async function readSessionFileText(
	id: string,
	path: string,
	signal?: AbortSignal
): Promise<string> {
	return (await request(sessionFileContentUrl(id, path), { signal })).text();
}
const notesPath = '/api/files/notes';
const sessionNotesPath = (id: string) => `${notesPath}/sessions/${encodeURIComponent(id)}`;
/** Chooses an existing Markdown note in the native dialog; null when cancelled. */
export async function pickNote(): Promise<string | null> {
	return (await requestJson<{ path: string | null }>(`${notesPath}/pick-open`, { method: 'POST' }))
		.path;
}
/** Names a new note in the native dialog; the server creates it empty unless it exists. */
export async function pickNewNote(): Promise<string | null> {
	return (await requestJson<{ path: string | null }>(`${notesPath}/pick-new`, { method: 'POST' }))
		.path;
}
export type NoteOwner = string | { sessionId?: string; folderId?: string };
function ownerBody(owner: NoteOwner): { session_id?: string; folder_id?: string } {
	if (typeof owner === 'string') return { session_id: owner };
	return {
		...(owner.sessionId ? { session_id: owner.sessionId } : {}),
		...(owner.folderId ? { folder_id: owner.folderId } : {})
	};
}
/** Creates an empty Markdown note in one of the owner's folders or My notes unless it exists. */
export async function createNoteInFolder(
	owner: NoteOwner,
	directory: string,
	name: string
): Promise<string> {
	return (
		await requestJson<{ path: string }>(`${notesPath}/create`, {
			method: 'POST',
			json: { ...ownerBody(owner), directory, name }
		})
	).path;
}
/** Creates an empty folder in one of the owner's folders or My notes; an existing one is refused. */
export async function createNotesFolder(
	owner: NoteOwner,
	directory: string,
	name: string
): Promise<string> {
	return (
		await requestJson<{ path: string }>(`${notesPath}/folders`, {
			method: 'POST',
			json: { ...ownerBody(owner), directory, name }
		})
	).path;
}
export async function getNotesCollection(): Promise<NotesCollectionInfo> {
	return requestJson(`${notesPath}/collection`);
}
/** Keeps notes in an existing folder; the previous collection stays where it is. */
export async function useNotesFolder(path: string): Promise<NotesCollectionInfo> {
	return requestJson(`${notesPath}/collection/use`, { method: 'POST', json: { path } });
}
/** Moves the collection into a new or empty folder and re-points open notes. */
export async function moveNotesFolder(path: string): Promise<NotesCollectionInfo> {
	return requestJson(`${notesPath}/collection/move`, { method: 'POST', json: { path } });
}
export async function showNotesFolder(): Promise<void> {
	await requestSettled(`${notesPath}/collection/show`, { method: 'POST' });
}
export async function getSessionNotes(id: string, signal?: AbortSignal): Promise<SessionNotes> {
	return requestJson(sessionNotesPath(id), { signal });
}
export async function saveSessionNotes(
	id: string,
	state: { paths: string[]; active_path: string | null }
): Promise<SessionNotes> {
	return requestJson(sessionNotesPath(id), { method: 'PUT', json: state });
}
export async function readNote(path: string, signal?: AbortSignal): Promise<NoteContent> {
	return requestJson(`${notesPath}/content?path=${encodeURIComponent(path)}`, { signal });
}
/** Saves over `baseVersion` only; a 409 `note_changed` carries the version now on disk. */
export async function writeNote(
	path: string,
	text: string,
	baseVersion: string | null
): Promise<string> {
	const saved = await requestJson<{ version: string }>(`${notesPath}/content`, {
		method: 'PUT',
		json: { path, text, base_version: baseVersion }
	});
	return saved.version;
}
/** Stores a pasted or dropped image beside the note and returns its portable relative link. */
export async function saveNoteImage(note: string, file: File): Promise<string> {
	const query = `note=${encodeURIComponent(note)}&name=${encodeURIComponent(file.name || 'image')}`;
	const saved = await requestJson<{ src: string }>(`${notesPath}/images?${query}`, {
		method: 'POST',
		headers: { 'content-type': 'application/octet-stream' },
		body: file
	});
	return saved.src;
}
export const NOTE_IMAGE_PREFIX = `${notesPath}/image?note=`;
/** The same-origin URL the editor's `<img>` loads a note's relative image link from. */
export const noteImageUrl = (note: string, src: string) =>
	`${NOTE_IMAGE_PREFIX}${encodeURIComponent(note)}&src=${encodeURIComponent(src)}`;
/** Extracts the note as saved on disk into the knowledge graph. */
export async function extractNote(
	path: string,
	owner?: { sessionId?: string; folderId?: string }
): Promise<ImportResult> {
	return requestJson(`${notesPath}/extract`, {
		method: 'POST',
		json: {
			path,
			...(owner?.folderId ? { folder_id: owner.folderId } : {}),
			...(owner?.sessionId ? { session_id: owner.sessionId } : {})
		}
	});
}
export type NoteEditInput = components['schemas']['NoteEditInput'];
export type NoteEditEvent = components['schemas']['NoteEditEvent'];
/** Streams an AI edit of unsaved note text; aborting `signal` stops the model. */
export async function streamNoteEdit(
	input: NoteEditInput,
	receive: (event: NoteEditEvent) => void,
	signal: AbortSignal
): Promise<boolean> {
	const response = await request(`${notesPath}/edit`, { method: 'POST', json: input, signal });
	return readEvents(response, (_, data) => receive(JSON.parse(data)));
}
export async function getSession(id: string, signal?: AbortSignal): Promise<SessionDetail> {
	return requestJson(sessionPath(id), { signal });
}
export async function getSessionStats(id: string, signal?: AbortSignal): Promise<SessionStats> {
	return requestJson(`${sessionPath(id)}/stats`, { signal });
}
export async function getSessionItem(
	id: string,
	signal?: AbortSignal
): Promise<SessionItem | null> {
	return requestJson(`${sessionPath(id)}/item`, { signal });
}
export async function getSessionCoverage(
	id: string,
	signal?: AbortSignal
): Promise<SessionCoverage | null> {
	return requestJson(`${sessionPath(id)}/coverage`, { signal });
}
export async function renameSession(
	id: string,
	title: string
): Promise<components['schemas']['Renamed']> {
	return requestJson(sessionPath(id), { method: 'PATCH', json: { title } });
}
export async function setSessionArchived(
	id: string,
	archived: boolean
): Promise<components['schemas']['Renamed']> {
	return requestJson(sessionPath(id), { method: 'PATCH', json: { archived } });
}
export async function deleteSession(id: string, mode: DeleteMode): Promise<void> {
	await requestSettled(`${sessionPath(id)}?mode=${mode}`, { method: 'DELETE' });
}
export async function postInput(id: string, input: TurnInput, signal?: AbortSignal): Promise<void> {
	await requestSettled(`${sessionPath(id)}/input`, { method: 'POST', json: input, signal });
}
export async function dismissQuestion(
	id: string,
	input: DismissInput,
	signal: AbortSignal
): Promise<boolean> {
	const response = await requestSettled(`${sessionPath(id)}/dismiss`, {
		method: 'POST',
		json: input,
		signal
	});
	return response.status === 202;
}
/** What reverting this learner action would delete now; nothing changes. */
export async function previewRewind(id: string, target: RewindTarget): Promise<RewindPreview> {
	return requestJson(`${sessionPath(id)}/rewind/preview`, { method: 'POST', json: target });
}
/** Deletes what `version` named, first extracting its teaching into the graph if `extract` is set.
 * Returns a new preview, deleting nothing, if the history changed since. */
export async function rewindSession(
	id: string,
	requestId: string,
	target: RewindTarget,
	version: string,
	extract = false
): Promise<RewindPreview | null> {
	try {
		await requestSettled(`${sessionPath(id)}/rewind`, {
			method: 'POST',
			json: { request_id: requestId, target, version, extract_before_revert: extract }
		});
		return null;
	} catch (error) {
		if (error instanceof ApiError && error.code === 'rewind_stale' && error.preview)
			return error.preview;
		throw error;
	}
}
export async function abortSession(id: string): Promise<void> {
	await requestSettled(`${sessionPath(id)}/abort`, { method: 'POST' });
}

const proposalPath = (id: string, kind: 'settings' | 'graph' | 'syllabus', toolCallId: string) =>
	`${sessionPath(id)}/${kind}-proposals/${encodeURIComponent(toolCallId)}`;
export async function applySettingsProposal(
	id: string,
	toolCallId: string,
	itemIds: string[]
): Promise<ProposalOutcome> {
	return requestJson(`${proposalPath(id, 'settings', toolCallId)}/apply`, {
		method: 'POST',
		json: { item_ids: itemIds }
	});
}
export async function dismissSettingsProposal(
	id: string,
	toolCallId: string
): Promise<ProposalOutcome> {
	return requestJson(`${proposalPath(id, 'settings', toolCallId)}/dismiss`, { method: 'POST' });
}

export async function applyGraphProposal(
	id: string,
	toolCallId: string,
	itemIds: string[]
): Promise<ProposalOutcome> {
	return requestJson(`${proposalPath(id, 'graph', toolCallId)}/apply`, {
		method: 'POST',
		json: { item_ids: itemIds }
	});
}
export async function dismissGraphProposal(
	id: string,
	toolCallId: string
): Promise<ProposalOutcome> {
	return requestJson(`${proposalPath(id, 'graph', toolCallId)}/dismiss`, { method: 'POST' });
}

export async function applySyllabusProposal(
	id: string,
	toolCallId: string
): Promise<ProposalOutcome> {
	return requestJson(`${proposalPath(id, 'syllabus', toolCallId)}/apply`, { method: 'POST' });
}
export async function dismissSyllabusProposal(
	id: string,
	toolCallId: string
): Promise<ProposalOutcome> {
	return requestJson(`${proposalPath(id, 'syllabus', toolCallId)}/dismiss`, { method: 'POST' });
}

const syllabusPath = (folderId: string) => `/api/folders/${encodeURIComponent(folderId)}/syllabus`;
export async function listSyllabi(signal?: AbortSignal): Promise<string[]> {
	return (await requestJson<SyllabusList>('/api/syllabi', { signal })).folder_ids;
}
export async function getFolderSyllabus(
	folderId: string,
	signal?: AbortSignal
): Promise<FolderSyllabusView | null> {
	return requestJson(syllabusPath(folderId), { signal });
}
export async function saveFolderSyllabus(
	folderId: string,
	input: SyllabusSaveInput
): Promise<FolderSyllabusView> {
	return requestJson(syllabusPath(folderId), { method: 'PUT', json: input });
}
export async function deleteFolderSyllabus(folderId: string): Promise<void> {
	await requestSettled(syllabusPath(folderId), { method: 'DELETE' });
}
export async function patchSyllabusBlock(
	folderId: string,
	blockId: string,
	patch: SyllabusBlockPatch
): Promise<FolderSyllabusView> {
	return requestJson(`${syllabusPath(folderId)}/blocks/${encodeURIComponent(blockId)}`, {
		method: 'PATCH',
		json: patch
	});
}
export async function launchSyllabusBlock(
	folderId: string,
	blockId: string,
	input: SyllabusLaunchInput
): Promise<SyllabusLaunchResult> {
	return requestJson(`${syllabusPath(folderId)}/blocks/${encodeURIComponent(blockId)}/launch`, {
		method: 'POST',
		json: input
	});
}
export async function checkSyllabusCoverage(folderId: string): Promise<FolderSyllabusView> {
	return requestJson(`${syllabusPath(folderId)}/coverage`, { method: 'POST' });
}

/** Decode complete SSE frames across arbitrary UTF-8 and network boundaries. */
export async function readEvents(
	response: Response,
	receive: (event: string, data: string) => void
): Promise<boolean> {
	if (!response.body) throw new Error('The turn stream body is empty.');
	const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
	let pending = '';
	try {
		for (;;) {
			const { value, done } = await reader.read();
			if (done) return false;
			pending += value;
			let end: number;
			while ((end = pending.search(/\r?\n\r?\n/)) !== -1) {
				const frame = pending.slice(0, end);
				pending = pending.slice(end + (pending.slice(end).startsWith('\r\n') ? 4 : 2));
				let event = 'message';
				const data: string[] = [];
				for (const line of frame.split(/\r?\n/)) {
					if (line.startsWith('event:')) event = line.slice(6).trimStart();
					if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''));
				}
				if (!data.length) continue;
				if (data.join('\n') === '[DONE]') return true;
				receive(event, data.join('\n'));
			}
		}
	} finally {
		await reader.cancel().catch(() => {});
		reader.releaseLock();
	}
}

/** `opened` runs once the server has accepted the stream, before its first event. */
export async function streamTurn(
	id: string,
	receive: (event: TurnEvent) => void,
	signal: AbortSignal,
	opened?: () => void
): Promise<boolean> {
	const response = await request(`${sessionPath(id)}/stream`, { signal });
	opened?.();
	return readEvents(response, (_, data) => receive(JSON.parse(data)));
}
export async function streamNotifications(
	receive: (event: Notification) => void,
	signal: AbortSignal,
	opened?: (focusClient?: string) => void
): Promise<void> {
	const response = await request('/api/events', { signal });
	opened?.(response.headers.get('X-Verstehen-Focus-Client') ?? undefined);
	await readEvents(response, (type, data) => receive({ ...JSON.parse(data), type }));
}

export async function getModels(): Promise<ModelCatalog> {
	return requestJson('/api/models');
}
export async function refreshModels(force = false): Promise<void> {
	await requestSettled(force ? '/api/models/refresh?force=true' : '/api/models/refresh', {
		method: 'POST'
	});
}
export async function getSettings(): Promise<SettingsStatus> {
	return requestJson('/api/settings');
}
export async function saveSettings(
	settings: SettingsStatus,
	includeModels = false
): Promise<Settings> {
	const body = { ...settings };
	delete body.file_access_error;
	if (!includeModels) delete body.models;
	const saved = await requestJson<Settings>('/api/settings', { method: 'PATCH', json: body });
	announceSettings(saved);
	return saved;
}
/** Saves `update` applied to the latest stored settings; an update that returns them unchanged saves nothing. */
export async function updateSettings(
	update: (settings: SettingsStatus) => SettingsStatus
): Promise<SettingsStatus> {
	const settings = await getSettings();
	const next = update(settings);
	return next === settings ? settings : saveSettings(next);
}
function announceSettings(settings: Settings) {
	if (typeof window !== 'undefined') {
		window.dispatchEvent(new CustomEvent('verstehen:settings-changed', { detail: settings }));
	}
}
/** Tell open pages the settings changed outside a settings save, such as an applied proposal. */
export async function announceSavedSettings(): Promise<void> {
	announceSettings(await getSettings());
}
const promptPath = (path: string) =>
	`/api/prompts/${path.split('/').map(encodeURIComponent).join('/')}`;
export async function getPrompts(signal?: AbortSignal): Promise<PromptSegments> {
	return requestJson('/api/prompts', { signal });
}
export async function savePromptOverride(path: string, text: string): Promise<void> {
	await requestSettled(`${promptPath(path)}/override`, { method: 'PUT', json: { text } });
}
export async function deletePromptOverride(path: string): Promise<void> {
	await requestSettled(`${promptPath(path)}/override`, { method: 'DELETE' });
}
/** Resolves with the switch as the server stored it. */
export async function setPromptEnabled(path: string, enabled: boolean): Promise<boolean> {
	const reply = await requestJson<{ enabled: boolean }>(`${promptPath(path)}/enabled`, {
		method: 'PUT',
		json: { enabled }
	});
	return reply.enabled;
}
export async function setDefaultModel(pick: ModelPick): Promise<ModelPick> {
	return requestJson('/api/settings/default-model', { method: 'POST', json: pick });
}
export async function setModelSlot(
	slot: keyof ModelCatalog['slots'],
	pick: ModelPick
): Promise<ModelPick> {
	return requestJson(`/api/settings/models/${slot}`, { method: 'PUT', json: pick });
}
export async function setSessionModel(id: string, model: ModelPick): Promise<void> {
	await requestSettled(sessionPath(id), { method: 'PATCH', json: { model } });
}
export type CustomEndpoint = components['schemas']['CustomEndpoint'];
export type EndpointInput = components['schemas']['EndpointInput'];
export type OverrideInput = components['schemas']['OverrideInput'];

export function listCustomEndpoints(): Promise<CustomEndpoint[]> {
	return requestJson('/api/accounts/custom');
}

export function saveCustomEndpoint(body: EndpointInput, id?: string): Promise<CustomEndpoint> {
	return requestJson(
		id ? `/api/accounts/custom/${encodeURIComponent(id)}` : '/api/accounts/custom',
		{
			method: id ? 'PUT' : 'POST',
			json: body
		}
	);
}

export function updateCustomModel(id: string, body: OverrideInput): Promise<CustomEndpoint> {
	return requestJson(`/api/accounts/custom/${encodeURIComponent(id)}/model`, {
		method: 'PUT',
		json: body
	});
}

export function setCustomEndpointEnabledModels(
	id: string,
	models: string[]
): Promise<CustomEndpoint> {
	return requestJson(`/api/accounts/custom/${encodeURIComponent(id)}/enabled-models`, {
		method: 'PUT',
		json: { models }
	});
}

export async function removeCustomEndpoint(id: string): Promise<void> {
	await requestSettled(`/api/accounts/custom/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export async function listChatGPTAccounts(): Promise<Account[]> {
	return requestJson('/api/accounts/chatgpt');
}
export async function startChatGPTSignIn(
	account?: string
): Promise<components['schemas']['SignInStarted']> {
	return requestJson(
		account
			? `/api/accounts/chatgpt/${encodeURIComponent(account)}/sign-in`
			: '/api/accounts/chatgpt',
		{ method: 'POST' }
	);
}
export async function getSignIn(id: string): Promise<SignInStatus> {
	return requestJson(`/api/accounts/chatgpt/sign-in/${encodeURIComponent(id)}`);
}
export async function removeChatGPTAccount(id: string): Promise<void> {
	await requestSettled(`/api/accounts/chatgpt/${encodeURIComponent(id)}`, { method: 'DELETE' });
}
export async function getClaudeCode(): Promise<BinaryStatus> {
	return requestJson('/api/accounts/claude-code');
}
export const CLAUDE_CODE_INSTALL_URL = 'https://code.claude.com/docs/en/setup';
export async function getCodexStatus(): Promise<CodexStatus> {
	return requestJson('/api/accounts/codex');
}
export async function startCodexSignIn(): Promise<CodexSignIn> {
	return requestJson('/api/accounts/codex/sign-in', { method: 'POST' });
}
export async function getCodexSignInStatus(id: string): Promise<CodexSignIn> {
	return requestJson(`/api/accounts/codex/sign-in/${encodeURIComponent(id)}`);
}
export async function cancelCodexSignIn(id: string): Promise<CodexSignIn> {
	return requestJson(`/api/accounts/codex/sign-in/${encodeURIComponent(id)}`, {
		method: 'DELETE'
	});
}
export async function signOutCodex(): Promise<void> {
	await requestSettled('/api/accounts/codex', { method: 'DELETE' });
}
export const CODEX_INSTALL_URL = 'https://developers.openai.com/codex/cli';
export function openExternal(url: string): void {
	window.open(url, '_blank', 'noopener,noreferrer');
}
export const LINK_REFUSED_EVENT = 'verstehen:link-refused';
/** Calls `refused` with the URL when the desktop shell declines to open a link; returns the unsubscribe. */
export function onLinkRefused(refused: (url: string) => void): () => void {
	const listen = (event: Event) => refused((event as CustomEvent<string>).detail);
	window.addEventListener(LINK_REFUSED_EVENT, listen);
	return () => window.removeEventListener(LINK_REFUSED_EVENT, listen);
}

export type DemoBrowser = components['schemas']['DemoBrowser'];
export type BrowserDownloadProgress = components['schemas']['BrowserDownloadProgress'];
export type SearchKeysStatus = components['schemas']['SearchKeysStatus'];
export type SearchEngine = 'tavily' | 'brave';
export async function getDemoBrowser(): Promise<DemoBrowser> {
	return requestJson('/api/demo-browser');
}
export async function browserDownload(start = false): Promise<BrowserDownloadProgress> {
	return requestJson('/api/demo-browser/download', { method: start ? 'POST' : 'GET' });
}
export async function getSearchKeys(): Promise<SearchKeysStatus> {
	return requestJson('/api/search-keys');
}
export async function setSearchKey(
	engine: SearchEngine,
	value: string | null
): Promise<SearchKeysStatus> {
	return requestJson(`/api/search-keys/${engine}`, {
		method: value === null ? 'DELETE' : 'PUT',
		json: value === null ? undefined : { value }
	});
}

export async function getImage(
	sha256: string,
	extension: 'png' | 'jpeg',
	signal?: AbortSignal
): Promise<Blob> {
	return (
		await request(`/api/images/${encodeURIComponent(sha256)}.${extension}`, { signal })
	).blob();
}

/** Uploads one image's raw bytes; the server normalizes it and returns the stored image. */
export async function uploadImage(blob: Blob, signal?: AbortSignal): Promise<UserImage> {
	return requestJson('/api/images', { method: 'POST', body: blob, signal });
}

/** Reads the image at a laptop path the learner pasted (desktop only). */
export async function readPastedImage(path: string): Promise<Blob> {
	return (await request('/api/files/pasted-image', { method: 'POST', json: { path } })).blob();
}

type JobView = components['schemas']['JobView'];
export type JobRecord = Omit<JobView, 'owner' | 'here' | 'owner_connected'> &
	Partial<Pick<JobView, 'owner' | 'here' | 'owner_connected'>>;
export type JobList = Omit<components['schemas']['JobList'], 'jobs'> & { jobs: JobRecord[] };
export async function getJobs(session: string, signal?: AbortSignal): Promise<JobList> {
	return requestJson(`/api/jobs?session=${encodeURIComponent(session)}`, { signal });
}
export async function abortJob(id: string, session?: string): Promise<void> {
	const query = session ? `?session=${encodeURIComponent(session)}` : '';
	await requestSettled(`/api/jobs/${encodeURIComponent(id)}/abort${query}`, { method: 'POST' });
}
const recoveryPath = (id: string, session: string, action: string) =>
	`/api/jobs/${encodeURIComponent(id)}/${action}?session=${encodeURIComponent(session)}`;

export async function restartJob(
	id: string,
	session: string,
	source?: string | File
): Promise<void> {
	const body = new FormData();
	if (typeof source === 'string') body.set('path', source);
	else if (source) body.set('upload', source);
	await requestSettled(recoveryPath(id, session, 'restart'), { method: 'POST', body });
}

export async function searchJobSources(
	id: string,
	session: string,
	guidance: string
): Promise<string[]> {
	return requestJson(recoveryPath(id, session, 'source-search'), {
		method: 'POST',
		json: { confirmed: true, guidance }
	});
}

export type FileMapping = components['schemas']['FileMapping'];
export type MappingInput = components['schemas']['MappingInput'];
export type FolderListing = components['schemas']['FolderListing'];

export function listFileMappings(signal?: AbortSignal): Promise<FileMapping[]> {
	return requestJson('/api/file-mappings', { signal });
}
export function browseServerFolders(path: string): Promise<FolderListing> {
	return requestJson(`/api/file-mappings/browse?path=${encodeURIComponent(path)}`);
}
export function addFileMapping(input: MappingInput): Promise<FileMapping> {
	return requestJson('/api/file-mappings', { method: 'POST', json: input });
}
export async function removeFileMapping(id: string): Promise<void> {
	await requestSettled(`/api/file-mappings/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export async function setLessonFocus(
	client: string,
	sequence: number,
	session: string | null
): Promise<void> {
	await requestSettled('/api/sessions/focus', {
		method: 'POST',
		keepalive: true,
		json: { client, sequence, session_id: session }
	});
}
export async function steerSession(
	id: string,
	steerId: string,
	text: string,
	references: Reference[] = [],
	images: UserImage[] = []
): Promise<void> {
	await requestSettled(`${sessionPath(id)}/steer`, {
		method: 'POST',
		json: {
			id: steerId,
			text,
			...(references.length > 0 && { references }),
			...(images.length > 0 && { images })
		}
	});
}
export async function setArtifactView(
	id: string,
	entryId: string,
	inverted: boolean
): Promise<void> {
	await requestSettled(`${sessionPath(id)}/artifact-views/${encodeURIComponent(entryId)}`, {
		method: 'PUT',
		json: { inverted }
	});
}

export type SideThread = components['schemas']['SideThread'];
export type SideExchange = components['schemas']['SideExchange'];
export type SideChatList = components['schemas']['SideChatList'];
export type SideStreamEvent = components['schemas']['SideStreamEvent'];
export type SideSegments = components['schemas']['SideSegments'];
export type SideAskBody = NonNullable<
	operations['ask_side_chat_api_sessions__session_id__side_chats_post']['requestBody']
>['content']['application/json'];
const sidePath = (id: string) => `${sessionPath(id)}/side-chats`;
export async function getSideChats(id: string, signal?: AbortSignal): Promise<SideChatList> {
	return requestJson(sidePath(id), { signal });
}
export async function askSideChat(
	id: string,
	body: SideAskBody,
	signal?: AbortSignal
): Promise<SideThread> {
	return requestJson(sidePath(id), { method: 'POST', json: body, signal });
}
export async function streamSideChat(
	id: string,
	threadId: string,
	receive: (event: SideStreamEvent) => void,
	signal: AbortSignal
): Promise<boolean> {
	const response = await request(`${sidePath(id)}/${encodeURIComponent(threadId)}/stream`, {
		signal
	});
	return readEvents(response, (_, data) => receive(JSON.parse(data)));
}
export async function setSideChatShare(
	id: string,
	threadId: string,
	shareWithTutor: boolean
): Promise<SideThread> {
	return requestJson(`${sidePath(id)}/${encodeURIComponent(threadId)}`, {
		method: 'PATCH',
		json: { share_with_tutor: shareWithTutor }
	});
}
export async function stopSideChat(id: string, threadId: string): Promise<void> {
	await requestSettled(`${sidePath(id)}/${encodeURIComponent(threadId)}/stop`, { method: 'POST' });
}

export async function getGraph(signal?: AbortSignal): Promise<GraphSnapshot> {
	return requestJson('/api/graph', { signal });
}
export async function getGraphTitles(signal?: AbortSignal): Promise<GraphTitles> {
	return requestJson('/api/graph/titles', { signal });
}
export async function getGraphCodeSource(
	nodeId: string,
	sessionId: string
): Promise<ConversationSource> {
	const query = new URLSearchParams({ session_id: sessionId });
	return requestJson(`/api/graph/nodes/${encodeURIComponent(nodeId)}/code-source?${query}`);
}
/** Saves the layout; resolves with the graph revision the save produced. */
export async function putGraphPositions(
	positions: Record<string, { x: number; y: number }>
): Promise<number | null> {
	const saved = await requestJson<{ revision: number | null }>('/api/graph/positions', {
		method: 'PUT',
		json: positions
	});
	return saved.revision;
}
export async function getGraphRenderSettings(
	signal?: AbortSignal
): Promise<GraphRenderSettings | null> {
	return requestJson('/api/graph/render-settings', { signal });
}
export async function putGraphRenderSettings(settings: GraphRenderSettings): Promise<void> {
	await requestSettled('/api/graph/render-settings', { method: 'PUT', json: settings });
}
export async function listStationLessons(signal?: AbortSignal): Promise<PlannedLesson[]> {
	return (await requestJson<{ lessons: PlannedLesson[] }>('/api/stations', { signal })).lessons;
}
export async function getStationPlan(id: string, signal?: AbortSignal): Promise<StationPlan> {
	return requestJson(`/api/stations/${encodeURIComponent(id)}`, { signal });
}
export async function getGraphCosts(signal?: AbortSignal): Promise<GraphCostSummary> {
	return requestJson('/api/graph/costs', { signal });
}
export async function getExtractionStatus(signal?: AbortSignal): Promise<RunningExtraction[]> {
	return (await requestJson<{ runs: RunningExtraction[] }>('/api/graph/status', { signal })).runs;
}
/** Imports one notes file; `path` is its folder-relative name, the identity of its source. */
export async function importNotes(file: File, path: string): Promise<ImportResult> {
	const form = new FormData();
	form.append('files', file);
	form.append('paths', path);
	const imported = await requestJson<{ results: ImportResult[] }>('/api/graph/import', {
		method: 'POST',
		body: form
	});
	return imported.results[0];
}
export type OrganizationAction =
	| { action: 'create-folder'; name: string; parent_id: string | null }
	| { action: 'rename-folder'; id: string; name: string }
	| { action: 'rename-source'; id: string; name: string }
	| { action: 'move'; kind: 'source' | 'folder'; id: string; parent_id: string | null }
	| { action: 'delete-folder'; id: string }
	| { action: 'delete-folder-tree'; id: string }
	| { action: 'set-folder-instructions'; id: string; instructions: string };
export async function getSourceDirectory(signal?: AbortSignal): Promise<SourceDirectory> {
	return requestJson('/api/graph/sources', { signal });
}
export async function organizeSources(action: OrganizationAction): Promise<SourceDirectory> {
	return requestJson('/api/graph/sources', { method: 'POST', json: action });
}
export type FolderDeletionScope = {
	parent_id: string | null;
	folder_ids: string[];
	chat_ids: string[];
	note_ids: string[];
};
export type FolderDeleted = components['schemas']['FolderDeleted'];
export async function deleteFolder(
	folderId: string,
	mode: DeleteMode,
	scope: FolderDeletionScope
): Promise<FolderDeleted> {
	return requestJson(
		`/api/graph/sources/folders/${encodeURIComponent(folderId)}?mode=${encodeURIComponent(mode)}`,
		{ method: 'DELETE', json: scope }
	);
}
export async function deleteSources(body: {
	source_ids: string[];
	folder_ids: string[];
	delete_sessions: boolean;
}): Promise<SourceDirectory> {
	return requestJson('/api/graph/sources', { method: 'DELETE', json: body });
}
export async function deleteGraphNode(id: string): Promise<void> {
	await requestSettled(`/api/graph/nodes/${encodeURIComponent(id)}`, { method: 'DELETE' });
}
/** Starts a manual extraction; distinguishes 202 started, 200 nothing uncovered, and 409 already running. */
export async function extractCoverage(
	sessionId: string
): Promise<{ started: boolean; running: boolean }> {
	try {
		const response = await request('/api/graph/coverage/extract', {
			method: 'POST',
			json: { session_id: sessionId }
		});
		const body = (await response.json().catch(() => null)) as { started?: unknown } | null;
		const started = body?.started === true || response.status === 202;
		return { started, running: started };
	} catch (cause) {
		if (cause instanceof ApiError && cause.status === 409) {
			return { started: false, running: true };
		}
		throw cause;
	}
}
export async function abortExtraction(source: string): Promise<void> {
	await requestSettled(`/api/graph/extractions/${encodeURIComponent(source)}/abort`, {
		method: 'POST'
	});
}

export async function getSyncStatus(signal?: AbortSignal): Promise<SyncStatusResponse> {
	return requestJson('/api/sync/status', { signal });
}
export async function syncNow(): Promise<SyncStatusResponse> {
	return requestJson('/api/sync/now', { method: 'POST' });
}
export async function startServerInstall(body: ServerInstallInput): Promise<ServerInstallStatus> {
	return requestJson('/api/server/install', { method: 'POST', json: body });
}
export async function getServerInstallStatus(signal?: AbortSignal): Promise<ServerInstallStatus> {
	return requestJson('/api/server/install', { signal });
}
export async function trustServerHost(body: TrustHostInput): Promise<void> {
	await requestSettled('/api/server/trust-host', { method: 'POST', json: body });
}
export async function connectServer(body: ServerConnectInput): Promise<SyncStatusResponse> {
	return requestJson('/api/server/connect', { method: 'POST', json: body });
}
export async function disconnectServer(): Promise<SyncStatusResponse> {
	return requestJson('/api/server/disconnect', { method: 'POST' });
}
export async function getServerClaudeCode(): Promise<BinaryStatus> {
	return requestJson('/api/server/accounts/claude-code');
}
export async function getServerCodexStatus(): Promise<CodexStatus> {
	return requestJson('/api/server/accounts/codex');
}
export async function startServerCodexSignIn(): Promise<CodexSignIn> {
	return requestJson('/api/server/accounts/codex/sign-in', { method: 'POST' });
}
export async function getServerCodexSignInStatus(id: string): Promise<CodexSignIn> {
	return requestJson(`/api/server/accounts/codex/sign-in/${encodeURIComponent(id)}`);
}
export async function cancelServerCodexSignIn(id: string): Promise<CodexSignIn> {
	return requestJson(`/api/server/accounts/codex/sign-in/${encodeURIComponent(id)}`, {
		method: 'DELETE'
	});
}
export async function signOutServerCodex(): Promise<void> {
	await requestSettled('/api/server/accounts/codex', { method: 'DELETE' });
}
export async function listServerChatGPTAccounts(): Promise<Account[]> {
	return requestJson('/api/server/accounts/chatgpt');
}
export async function startServerChatGPTSignIn(
	body?: ServerChatGPTSignInInput
): Promise<ServerSignInResponse> {
	return requestJson('/api/server/accounts/chatgpt', { method: 'POST', json: body });
}
export async function getServerChatGPTSignIn(id: string): Promise<SignInStatus> {
	return requestJson(`/api/server/accounts/chatgpt/sign-in/${encodeURIComponent(id)}`);
}
export async function removeServerChatGPTAccount(id: string): Promise<void> {
	await requestSettled(`/api/server/accounts/chatgpt/${encodeURIComponent(id)}`, {
		method: 'DELETE'
	});
}
export async function getOwnDeviceName(id: string): Promise<string | undefined> {
	const { devices } = await requestJson<{ devices: Device[] }>('/api/auth/devices');
	return devices.find((device) => device.id === id)?.name;
}
/** Ends this device's pairing on the server it is paired with. */
export async function revokeOwnDevice(id: string): Promise<void> {
	await requestSettled(`/api/auth/devices/${encodeURIComponent(id)}`, { method: 'DELETE' });
}
export async function listServerDevices(): Promise<Device[]> {
	return (await requestJson<{ devices: Device[] }>('/api/server/devices')).devices;
}
export async function createServerPairingCode(): Promise<PairingCodeResponse> {
	return requestJson('/api/server/pairing-code', { method: 'POST' });
}
export async function revokeServerDevice(id: string): Promise<void> {
	await requestSettled(`/api/server/devices/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

const pluginPath = (id: string) => `/api/plugins/${encodeURIComponent(id)}`;
export async function listPlugins(signal?: AbortSignal): Promise<PluginList> {
	return requestJson('/api/plugins', { signal });
}
export async function refreshPlugins(): Promise<PluginList> {
	return requestJson('/api/plugins/refresh', { method: 'POST' });
}
export async function setPluginEnabled(id: string, enabled: boolean): Promise<PluginInfo> {
	return requestJson(`${pluginPath(id)}/enabled`, { method: 'PUT', json: { enabled } });
}
/** Calls a function the plugin's backend exposed; JSON in, JSON out, and a failure rejects with its message. */
export async function callPlugin(
	id: string,
	name: string,
	input?: unknown,
	signal?: AbortSignal
): Promise<unknown> {
	return requestJson(`${pluginPath(id)}/call/${encodeURIComponent(name)}`, {
		method: 'POST',
		json: input ?? null,
		signal
	});
}
/** The same-origin URL of a plugin's own file (`main`, `styles`, or something under `assets/`). */
export const pluginFileUrl = (id: string, path: string) => `${pluginPath(id)}/files/${path}`;

const codeSessionPath = (id: string) => `/api/code/sessions/${encodeURIComponent(id)}`;
export async function pickCodeFolder(): Promise<string | null> {
	return (await requestJson<{ folder: string | null }>('/api/code/pick-folder', { method: 'POST' }))
		.folder;
}
export async function listRecentCodeFolders(signal?: AbortSignal): Promise<string[]> {
	return (await requestJson<{ folders: string[] }>('/api/code/recent-folders', { signal })).folders;
}
export async function createCodeSession(
	folder: string,
	folder_id?: string
): Promise<CodeSessionDetail> {
	return requestJson('/api/code/sessions', {
		method: 'POST',
		json: folder_id ? { folder, folder_id } : { folder }
	});
}
export async function getCodeSession(id: string, signal?: AbortSignal): Promise<CodeSessionDetail> {
	return requestJson(codeSessionPath(id), { signal });
}
/** Saves the layout, then the backend closes terminals of removed panes and opens missing ones. */
export async function reconcileCodeSession(
	id: string,
	layout: ReconcileLayoutBody['layout']
): Promise<ReconciledLayout> {
	return requestJson(`${codeSessionPath(id)}/layout`, { method: 'PUT', json: { layout } });
}
/** Reconciles the saved layout on the server, restarting exited terminals; `layout` is null if never saved. */
export async function restoreCodeSession(
	id: string,
	signal?: AbortSignal
): Promise<ReconciledLayout> {
	return requestJson(`${codeSessionPath(id)}/restore`, { method: 'POST', json: {}, signal });
}
export async function listCodeDemos(id: string, signal?: AbortSignal): Promise<CodeDemoItem[]> {
	return (await requestJson<{ demos: CodeDemoItem[] }>(`${codeSessionPath(id)}/demos`, { signal }))
		.demos;
}
export async function getCodeDemo(
	id: string,
	demoId: string,
	signal?: AbortSignal
): Promise<CodeDemoDetail> {
	return requestJson(`${codeSessionPath(id)}/demos/${encodeURIComponent(demoId)}`, { signal });
}
export async function listTerminalAgents(signal?: AbortSignal): Promise<TerminalAgent[]> {
	return (await requestJson<{ agents: TerminalAgent[] }>('/api/terminal/agents', { signal }))
		.agents;
}
export async function listTerminalFonts(signal?: AbortSignal): Promise<string[]> {
	return (await requestJson<{ families: string[] }>('/api/terminal/fonts', { signal })).families;
}
export function terminalWebSocketUrl(
	terminalId: string,
	size?: { cols: number; rows: number }
): string {
	const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
	const path = `${protocol}//${window.location.host}/api/terminals/${encodeURIComponent(terminalId)}/ws`;
	return size ? `${path}?cols=${size.cols}&rows=${size.rows}` : path;
}

export function liveWebSocketUrl(sessionId: string): string {
	const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
	return `${protocol}//${window.location.host}/api/sessions/${encodeURIComponent(sessionId)}/live`;
}

export type TerminalFontStyle =
	'regular' | 'italic' | `${'medium' | 'semibold' | 'bold'}${'' | '-italic'}`;

export async function getTerminalFontFile(
	family: string,
	style: TerminalFontStyle = 'regular'
): Promise<ArrayBuffer> {
	const query = `family=${encodeURIComponent(family)}&style=${style}`;
	const response = await request(`/api/terminal/font-file?${query}`);
	return response.arrayBuffer();
}

export type ExternalIntegration = components['schemas']['IntegrationStatus'];
export type ExternalIntegrationAction =
	paths['/api/code/integrations/{agent}/{action}']['post']['parameters']['path']['action'];

export function listExternalIntegrations(): Promise<components['schemas']['IntegrationSettings']> {
	return requestJson('/api/code/integrations');
}

export function manageExternalIntegration(
	agent: ExternalIntegration['agent'],
	action: ExternalIntegrationAction
): Promise<ExternalIntegration> {
	return requestJson(`/api/code/integrations/${agent}/${action}`, { method: 'POST' });
}

export type TransferPreview = components['schemas']['TransferPreview'];
export type TransferInput = components['schemas']['PreviewInput'];
export type TransferApply = components['schemas']['ApplyInput'];
export type TransferResult = components['schemas']['TransferResult'];

export function getLearnHarnessDefaults(): Promise<components['schemas']['TransferDefaults']> {
	return requestJson('/api/files/learnharness/defaults');
}
export function previewLearnHarness(body: TransferInput): Promise<TransferPreview> {
	return requestJson('/api/files/learnharness/preview', { method: 'POST', json: body });
}
export function applyLearnHarness(body: TransferApply): Promise<TransferResult> {
	return requestJson('/api/files/learnharness/apply', { method: 'POST', json: body });
}
