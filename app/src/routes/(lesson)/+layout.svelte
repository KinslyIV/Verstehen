<script lang="ts">
	import { scheduleCleanup } from '#lib/layout/idle-cleanup.js';
	import SessionList from '#lib/components/session-list.svelte';
	import SyncBadge from '#lib/components/sync-badge.svelte';
	import RenameSession from '#lib/components/rename-session.svelte';
	import SettingsDialog from '#lib/components/settings-dialog.svelte';
	import { onDestroy, onMount, tick, untrack, type Snippet } from 'svelte';
	import { afterNavigate, beforeNavigate, goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import {
		ArrowLeft,
		ArrowLeftToLine,
		AudioLines,
		ChevronDown,
		ClipboardCheck,
		Cpu,
		FlaskConical,
		FolderOpen,
		ListChecks,
		MessageCircleQuestion,
		NotebookPen,
		PanelRight,
		PhoneOff,
		Settings,
		SquarePen,
		Waypoints
	} from '@lucide/svelte';
	import { clientMode } from '#lib/api/connection.js';
	import { isTerminalFocused } from '#lib/code/focus.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Sidebar from '#lib/components/ui/sidebar/index.js';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';
	import {
		creatableKinds,
		newSessionQuery,
		type NewSessionMode
	} from '#lib/components/new-session-query.js';
	import * as Resizable from '#lib/components/ui/resizable/index.js';
	import { Tabs } from 'bits-ui';
	import type { SessionNotesController } from '#lib/files/notes.svelte.js';
	import type { SessionFilesController } from '#lib/files/store.svelte.js';
	import DemosPanel from '#lib/code/demos-panel.svelte';
	import LessonDemosPanel from '#lib/jobs/lesson-demos-panel.svelte';
	import { LESSON_DEMOS_TAB } from '#lib/jobs/lesson-demos.svelte.js';
	import { lessonDemoPlacement } from '#lib/layout/lesson-demo-placement.svelte.js';
	import JobsPanel from '#lib/jobs/jobs-panel.svelte';
	import SideChatPanel from '#lib/sidechat/side-chat-panel.svelte';
	import { hasOpenOverlay } from '#lib/questions/keyboard.js';
	import PlanDiagram from '#lib/teaching/plan-diagram.svelte';
	import { derivePlanStatuses } from '#lib/teaching/plan.js';
	import { setPlanPanel } from '#lib/teaching/plan-panel.js';
	import { firstTeachingStepByNode, type TeachingStep } from '#lib/teaching/plan-navigation.js';
	import type { SessionController } from '#lib/session/controller.svelte.js';
	import SessionPhaseMeta from '#lib/session/session-phase-meta.svelte';
	import { SIDEBAR_COOKIE_NAME } from '#lib/components/ui/sidebar/constants.js';
	import SidePanelNotices from '#lib/components/side-panel-notices.svelte';
	import SidebarBehavior from '#lib/components/sidebar-behavior.svelte';
	import ReconnectingLine from '#lib/components/reconnecting-line.svelte';
	import TopBar from '#lib/components/top-bar.svelte';
	import CompactSidebar from '#lib/components/compact-sidebar.svelte';
	import PluginActions, { type ActionSurface } from '#lib/plugins/plugin-actions.svelte';
	import { plugins } from '#lib/plugins/plugins.svelte.js';
	import PluginIcon from '#lib/plugins/plugin-icon.svelte';
	import PluginPanel from '#lib/plugins/plugin-panel.svelte';
	import { pluginPanelTabs, type PluginPanelTab } from '#lib/plugins/panel-tabs.svelte.js';
	import type { AttachDestination, AttachImagesResult } from '#lib/plugins/types.js';
	import { settingsOverlay } from '#lib/layout/settings-overlay.svelte.js';
	import { sidePanelNotices, type SidePanelNotice } from '#lib/layout/side-panel-notices.svelte.js';
	import { layout } from '#lib/layout/tiers.svelte.js';
	import { beforeRemoval } from '#lib/layout/before-removal.js';
	import { sidePanelHost } from '#lib/layout/side-panel-host.svelte.js';
	import LazyView from '#lib/layout/lazy-view.svelte';
	import { cn } from '#lib/utils.js';
	import { compactMode } from '#lib/layout/compact-mode.svelte.js';

	const loadFilesPanel = () => import('#lib/files/files-panel.svelte');
	const loadNotesPanel = () => import('#lib/files/notes-panel.svelte');

	let { children }: { children: Snippet } = $props();
	let sidebarOpen = $state(!document.cookie.split('; ').includes(`${SIDEBAR_COOKIE_NAME}=false`));
	let sidebarRoot = $state<HTMLElement | null>(null);
	const floatingSidebar = {
		active: () => compactMode.active,
		revealed: () => compactMode.left.revealed,
		setRevealed: (revealed: boolean) =>
			revealed ? compactMode.left.open() : compactMode.left.close()
	};
	/** Ctrl+B is bold in a rich-text editor and belongs to a terminal, so neither toggles the sidebar. */
	const keepsCtrlB = (event: KeyboardEvent) =>
		(event.target instanceof HTMLElement && event.target.isContentEditable) ||
		isTerminalFocused(event.target);
	let panelOpen = $state(localStorage.getItem('verstehen-right-panel-open') === 'true');

	/** A side-panel tab: a core tab has an `icon`, a plugin's tab has its `panel`. */
	interface PanelTab {
		value: string;
		label: string;
		icon?: typeof ListChecks;
		panel?: PluginPanelTab;
	}
	const baseTabs: PanelTab[] = [
		{ value: 'plan', label: 'Plan', icon: ListChecks },
		{ value: 'jobs', label: 'Jobs', icon: Cpu },
		{ value: 'side-chat', label: 'Side chat', icon: MessageCircleQuestion }
	];
	const filesTab: PanelTab = { value: 'files', label: 'Files', icon: FolderOpen };
	const notesTab: PanelTab = { value: 'notes', label: 'Notes', icon: NotebookPen };
	const demosTab: PanelTab = { value: 'demos', label: 'Demos', icon: FlaskConical };
	let activeTab = $state('plan');
	/** Tool currently shown in the main pane on desktop/tablet (`null` shows the page). */
	let mainTab = $state<string | null>(null);
	/** On the phone the right panel is a screen: `null` is the lesson, else the tab shown full screen. */
	let phoneTab = $state<string | null>(null);
	const phone = $derived(layout.tier === 'phone');
	const tablet = $derived(layout.tier === 'tablet');
	const drawer = $derived(phone || tablet);
	const desktopClient = clientMode() !== 'remote';
	let watched = $state.raw<SessionController>();
	let folderFiles = $state.raw<SessionFilesController>();
	let folderNotes = $state.raw<SessionNotesController>();
	let folderHeading = $state<string>();
	const renameHandler = (controller: SessionController) => (title: string) =>
		controller.patchRecord({ title });
	let codeControls = $state.raw<Snippet | null>(null);
	let codeFilesAvailable = $state(false);
	const onGraph = $derived(page.route.id === '/(lesson)/graph');
	const onStations = $derived(page.route.id === '/(lesson)/stations');
	const onSyllabus = $derived(page.route.id === '/(lesson)/folder/[id]/syllabus');
	const newSessionHref = (mode: NewSessionMode) =>
		`${resolve('/(lesson)/session/new')}${newSessionQuery(mode)}`;
	const libraryLinks = $derived([
		{
			href: resolve('/(lesson)/graph'),
			label: 'Knowledge graph',
			icon: Waypoints,
			active: onGraph,
			testid: 'sidebar-graph'
		},
		{
			href: resolve('/(lesson)/stations'),
			label: 'Station Practice',
			icon: ClipboardCheck,
			active: onStations,
			testid: 'sidebar-stations'
		}
	]);
	const onPluginView = $derived(page.route.id === '/(lesson)/plugin/[id]/[view]');
	const onSession = $derived(page.route.id === '/(lesson)/session/[id]');
	const inSession = $derived(
		onSession || (!onGraph && !onStations && !onSyllabus && !onPluginView && !!watched)
	);
	const isCodeSession = $derived(watched?.isCode ?? false);
	const sessionKind = $derived<'teaching' | 'practice' | 'chat'>(
		watched?.record?.kind === 'practice'
			? 'practice'
			: watched?.record?.kind === 'chat'
				? 'chat'
				: 'teaching'
	);
	const codePanelAllowed = $derived(desktopClient && codeFilesAvailable);
	const sessionFiles = $derived(
		isCodeSession
			? codePanelAllowed
				? watched?.files
				: null
			: desktopClient
				? watched?.files
				: null
	);
	const sessionNotes = $derived(sessionFiles ? watched?.notes : null);
	const activeFiles = $derived(
		onSyllabus ? (desktopClient ? (folderFiles ?? null) : null) : sessionFiles
	);
	const activeNotes = $derived(
		onSyllabus ? (desktopClient ? (folderNotes ?? null) : null) : sessionNotes
	);
	const demosAvailable = $derived(isCodeSession && Boolean(sessionFiles));
	/** A teaching session lists its demos in the Demos tab once it has one. */
	const lessonDemosTab = $derived<PanelTab[]>(watched?.lessonDemos?.list.length ? [demosTab] : []);
	/** Plugin tabs follow the core ones; a Code session shows them only where it shows its core tabs. */
	const pluginTabs = $derived<PanelTab[]>(
		onSyllabus || !watched?.record || (isCodeSession && !sessionFiles)
			? []
			: pluginPanelTabs(isCodeSession ? 'code' : sessionKind, watched.id).map((panel) => ({
					value: panel.value,
					label: panel.label,
					panel
				}))
	);
	const tabs = $derived<PanelTab[]>(
		onSyllabus
			? activeFiles
				? [filesTab, notesTab]
				: []
			: isCodeSession
				? sessionFiles
					? [filesTab, notesTab, ...(demosAvailable ? [demosTab] : []), ...pluginTabs]
					: []
				: sessionFiles
					? [...baseTabs, filesTab, notesTab, ...lessonDemosTab, ...pluginTabs]
					: [...baseTabs, ...lessonDemosTab, ...pluginTabs]
	);
	const noPanel = $derived(
		onSyllabus ? !activeFiles : !inSession || (isCodeSession && !codePanelAllowed)
	);
	const shownMainTab = $derived(
		!phone && !noPanel && mainTab && tabs.some((tab) => tab.value === mainTab) ? mainTab : null
	);
	const shownMainMeta = $derived(tabs.find((tab) => tab.value === shownMainTab));
	const mainReturnLabel = $derived(onSyllabus ? 'Syllabus' : isCodeSession ? 'Code' : 'Lesson');
	const panelTabs = $derived(
		shownMainTab ? tabs.filter((tab) => tab.value !== shownMainTab) : tabs
	);
	const shownTab = $derived(
		panelTabs.some((tab) => tab.value === activeTab) ? activeTab : (panelTabs[0]?.value ?? 'plan')
	);
	const shownPanelMeta = $derived(panelTabs.find((tab) => tab.value === shownTab));
	const shownPhoneTab = $derived(
		phone && !noPanel && phoneTab && tabs.some((tab) => tab.value === phoneTab) ? phoneTab : null
	);

	/** A closed or replaced panel leaves garbage that only a turn's end or a navigation would collect. */
	$effect(() => {
		void [panelOpen, shownTab, shownMainTab, shownPhoneTab];
		scheduleCleanup();
	});
	const tabVisible = (tab: string) =>
		shownMainTab === tab || shownPhoneTab === tab || (panelOpen && !phone && shownTab === tab);
	const demosVisible = $derived(tabVisible('demos'));
	/** An item a plugin tab should show once it is open; the tab takes it. */
	let panelItem = $state.raw<{ tab: string; itemId: string } | null>(null);
	/** Tells plugins whether their tab can be on screen: the panel is open or the tab is in the main pane. */
	$effect(() => {
		sidePanelHost.open = !phone && !noPanel && panelOpen;
		sidePanelHost.mainTab = shownMainTab;
		sidePanelHost.sessionId = watched?.id ?? null;
		sidePanelHost.sessionKind = isCodeSession ? 'code' : sessionKind;
		sidePanelHost.entries = watched?.entries ?? [];
	});
	/** A tab in front, in any of its places, is seen. */
	$effect(() => {
		const id = watched?.id;
		if (!id) return;
		for (const tab of tabs) {
			if (tabVisible(tab.value)) untrack(() => sidePanelNotices.markSeen(id, tab.value));
		}
	});
	/** The tabs are final once the session's record and, for Code, its details are here. */
	const tabsKnown = $derived(Boolean(watched?.record) && (!isCodeSession || Boolean(sessionFiles)));
	/** A tab that vanished takes the item waiting for it. */
	$effect(() => {
		const item = panelItem;
		if (item && !tabs.some((tab) => tab.value === item.tab)) panelItem = null;
	});
	/** An item arriving in a tab of this session: a closed panel opens on it, else its tab gets a dot.
	 * It waits while the tab may still appear.
	 */
	$effect(() => {
		const id = watched?.id;
		if (!id) return;
		for (const arrival of sidePanelNotices.arrivals) {
			if (arrival.sessionId !== id) continue;
			const exists = tabs.some((tab) => tab.value === arrival.tab);
			if (!exists && !tabsKnown) continue;
			untrack(() => {
				sidePanelNotices.takeArrival(arrival);
				if (exists) settleArrival(id, arrival);
			});
		}
	});
	function settleArrival(sessionId: string, arrival: SidePanelNotice) {
		if (tabVisible(arrival.tab)) return;
		if (!phone && !panelOpen && arrival.opens !== false) {
			panelItem = { tab: arrival.tab, itemId: arrival.itemId };
			openTab(arrival.tab);
		} else sidePanelNotices.markUnseen(sessionId, arrival.tab, arrival.dot ?? arrival.label);
	}
	/** A new demo opens a closed panel on its tab; otherwise, and for a failed demo, the tab gets a dot. Focus never moves. */
	$effect(() => {
		const demos = watched?.demos;
		if (!demos) return;
		if (demosVisible) demos.noticed();
		if (!demos.arrived && !demos.failed) return;
		untrack(() => {
			const opensPanel = demos.arrived;
			demos.arrived = false;
			demos.failed = false;
			if (demosVisible) return;
			if (opensPanel && !phone && !panelOpen) openTab('demos');
			else demos.unseen = true;
		});
	});
	/** A lesson's new demo dots its tab; with the Side panel setting it also opens a closed panel on the tab
	 * (desktop and tablet). A stale Demos choice does not jump to it, and focus never moves.
	 */
	$effect(() => {
		const arrival = watched?.lessonDemos?.takeArrival(untrack(() => tabVisible(LESSON_DEMOS_TAB)));
		if (!arrival) return;
		untrack(() => {
			if (arrival.tabAppeared && activeTab === LESSON_DEMOS_TAB)
				activeTab =
					tabs.find((tab) => tab.value !== LESSON_DEMOS_TAB && tab.value !== shownMainTab)?.value ??
					'plan';
			if (
				lessonDemoPlacement.effective === 'panel' &&
				!phone &&
				!panelOpen &&
				!tabVisible(LESSON_DEMOS_TAB)
			)
				openTab(LESSON_DEMOS_TAB);
		});
	});
	/** Where the Demos tab's host stands: closing the panel returns the docked demo to its card. */
	$effect(() => {
		const lesson = watched?.lessonDemos;
		if (!lesson) return;
		const visible = tabVisible(LESSON_DEMOS_TAB);
		const hostOpen = phone
			? shownPhoneTab === LESSON_DEMOS_TAB
			: (panelOpen && !noPanel) || shownMainTab === LESSON_DEMOS_TAB;
		untrack(() => lesson.setView(hostOpen, visible));
	});
	/** The dot follows the unseen demos, so it goes when they are seen or a rewind removes them. */
	$effect(() => {
		const demos = watched?.lessonDemos;
		if (!demos) return;
		const visible = tabVisible(LESSON_DEMOS_TAB);
		const unseen = demos.hasUnseen;
		untrack(() => {
			if (visible) demos.markSeen();
			else if (unseen)
				sidePanelNotices.markUnseen(demos.sessionId, LESSON_DEMOS_TAB, 'New demo', false);
			else sidePanelNotices.markSeen(demos.sessionId, LESSON_DEMOS_TAB);
		});
	});
	/** Opens the tab a message pointed at, selecting its item, once that session's tab exists. */
	$effect(() => {
		const request = sidePanelNotices.request;
		if (!request || watched?.id !== request.sessionId) return;
		if (!tabs.some((tab) => tab.value === request.tab)) return;
		if (request.tab === 'demos' && !watched?.demos && !watched?.lessonDemos) return;
		untrack(() => {
			sidePanelNotices.request = null;
			openRequestedTab(request);
		});
	});
	function openRequestedTab(request: SidePanelNotice) {
		if (request.tab === LESSON_DEMOS_TAB && watched?.lessonDemos)
			watched.lessonDemos.choose(request.itemId);
		else if (request.tab === 'demos') watched?.demos?.select(request.itemId);
		else panelItem = { tab: request.tab, itemId: request.itemId };
		openTab(request.tab);
	}
	const shownPhoneLabel = $derived(tabs.find((tab) => tab.value === shownPhoneTab)?.label);
	const pluginViewName = $derived(
		plugins.runtimes.get(page.params.id ?? '')?.views.find((view) => view.id === page.params.view)
			?.name
	);
	const heading = $derived(
		onGraph
			? 'Knowledge graph'
			: onStations
				? 'Station Practice'
				: onSyllabus
					? folderHeading || 'Syllabus'
					: onPluginView
						? (pluginViewName ?? '')
						: page.params.id
							? (watched?.record?.title ?? '')
							: 'New session'
	);
	const topBarSurface = $derived<ActionSurface | undefined>(
		onPluginView
			? { kind: 'plugin-view', pluginId: page.params.id!, viewId: page.params.view! }
			: onSession && watched?.record && watched.record.kind !== 'code'
				? {
						kind: 'session',
						sessionId: page.params.id!,
						sessionKind:
							watched.record.kind === 'practice'
								? 'practice'
								: watched.record.kind === 'chat'
									? 'chat'
									: 'teaching'
					}
				: undefined
	);
	const plan = $derived(watched?.plan);
	const statuses = $derived(
		plan && watched ? derivePlanStatuses(plan, watched.entries) : undefined
	);
	let jumpToStep = $state.raw<(step: TeachingStep) => void>();
	const teachingSteps = $derived(
		plan && watched ? firstTeachingStepByNode(watched.entries) : new Map<string, TeachingStep>()
	);
	const linkedNodes = $derived(new Set(teachingSteps.keys()));

	const companionOrder: Record<string, string[]> = {
		files: ['notes', 'side-chat'],
		notes: ['files', 'side-chat'],
		demos: ['files', 'notes'],
		'side-chat': ['files', 'notes'],
		plan: ['files', 'notes', 'side-chat'],
		jobs: ['files', 'notes', 'side-chat']
	};

	function companionTab(moved: string, previousMain: string | null) {
		if (previousMain && previousMain !== moved && tabs.some((tab) => tab.value === previousMain))
			return previousMain;
		const remaining = tabs.filter((tab) => tab.value !== moved);
		for (const candidate of companionOrder[moved] ?? []) {
			if (remaining.some((tab) => tab.value === candidate)) return candidate;
		}
		return remaining[0]?.value ?? activeTab;
	}

	function moveToMain(tab: string) {
		if (phone || noPanel || !tabs.some((item) => item.value === tab)) return;
		const previousMain = shownMainTab;
		mainTab = tab;
		activeTab = companionTab(tab, previousMain);
	}

	function returnToLesson() {
		if (!shownMainTab) return;
		mainTab = null;
	}

	/** A tab shown in the main pane asked to bring the conversation back (a demo moved to its card). */
	let handledLessonRequests = 0;
	$effect(() => {
		const requests = sidePanelHost.lessonRequests;
		untrack(() => {
			if (requests !== handledLessonRequests) returnToLesson();
			handledLessonRequests = requests;
		});
	});
	function followPlanNode(nodeId: string) {
		const step = teachingSteps.get(nodeId);
		if (!step || !jumpToStep) return;
		if (phone) showPhoneTab(null);
		else if (shownMainTab) mainTab = null;
		jumpToStep(step);
	}

	function openTab(tab = 'plan') {
		if (!phone && shownMainTab === tab) return;
		activeTab = tab;
		if (phone) phoneTab = tab;
		else panelOpen = true;
	}

	function editInNotes(path: string, owner = activeNotes) {
		if (!owner || owner !== activeNotes) return;
		openTab('notes');
		void owner.open(path);
	}

	function openSideChatWithQuote(quote: string) {
		const segment = watched?.record?.side_segments.current;
		if (!watched || !segment) return;
		watched.side.open(segment, quote);
		openTab('side-chat');
	}

	const noSession: AttachImagesResult = { ok: false, reason: 'Open a session first.' };

	function sideChatWithArea(quote: string, picture: File): AttachImagesResult {
		const result = watched?.sideChatWithImage(picture, quote) ?? noSession;
		if (result.ok) openTab('side-chat');
		return result;
	}

	/** Puts a plugin's images where it asked, and shows the panel they went to. */
	async function attachImages(
		files: File[],
		target: AttachDestination
	): Promise<AttachImagesResult> {
		if (target === 'notes') {
			if (!activeNotes)
				return { ok: false, reason: 'Open a session or folder in Verstehen to attach a drawing.' };
			if (!(await activeNotes.insertImages(files)))
				return { ok: false, reason: 'Open a note in Verstehen first.' };
			openTab('notes');
			return { ok: true, target: 'notes' };
		}
		if (!watched) return { ok: false, reason: 'Open a session in Verstehen to attach a drawing.' };
		if (target === 'lesson') return watched.attachToActiveInput(files);
		if (!isCodeSession) openTab('side-chat');
		return watched.attachToSideChat(files);
	}

	onMount(() => plugins.registerSessionImageAttacher(attachImages));

	setPlanPanel({
		watch(controller, jump) {
			watched = controller;
			jumpToStep = jump;
			codeFilesAvailable = false;
			const leaveScreen = sidePanelNotices.watch(controller.id);
			return () => {
				leaveScreen();
				if (watched === controller) {
					watched = undefined;
					jumpToStep = undefined;
					codeFilesAvailable = false;
				}
			};
		},
		watchFolder(files, notes) {
			folderFiles = files;
			folderNotes = notes;
			return () => {
				if (folderFiles === files) {
					folderFiles = undefined;
					folderNotes = undefined;
				}
			};
		},
		setFolderName(name) {
			folderHeading = name;
		},
		open: openTab,
		openFile(path, page) {
			if (!activeFiles) return;
			openTab('files');
			void activeFiles.openCitation(path, page);
		},
		attachFiles() {
			if (!activeFiles) return;
			openTab('files');
			void activeFiles.attachFiles();
		},
		attachFolder() {
			if (!activeFiles) return;
			openTab('files');
			void activeFiles.attachFolder();
		},
		setCodeControls(controls) {
			codeControls = controls;
		},
		setCodeFilesAvailable(available) {
			codeFilesAvailable = available;
		}
	});

	let workspace: HTMLElement;
	let opener: string | undefined;
	function restoreSidebarTriggerFocus(event: MouseEvent) {
		if (drawer || compactMode.active || event.detail !== 0) return;
		void tick().then(() => {
			document.querySelector<HTMLElement>('[data-slot="sidebar-trigger"]')?.focus();
		});
	}
	async function toggleFromHeader(tab?: string) {
		if (!panelOpen) opener = tab;
		if (tab) activeTab = tab;
		togglePanel();
		await tick();
		if (panelOpen) {
			workspace.querySelector<HTMLElement>('[data-panel-tab][aria-selected="true"]')?.focus();
		} else {
			const shortcut = workspace.querySelector<HTMLElement>(`[data-open-tab="${opener}"]`);
			const toggle = workspace.querySelector<HTMLElement>('[data-panel-toggle]');
			(shortcut?.offsetWidth ? shortcut : toggle)?.focus();
		}
	}

	function togglePanel() {
		panelOpen = !panelOpen;
		localStorage.setItem('verstehen-right-panel-open', String(panelOpen));
	}

	async function saveBeforeLeaving() {
		const notes = activeNotes;
		if (!notes || (await notes.prepareToLeave())) return true;
		sidePanelNotices.request = null;
		openTab('notes');
		return false;
	}

	beforeNavigate(({ cancel, to, willUnload }) => {
		if (!activeNotes?.pendingDraft) return;
		cancel();
		if (!willUnload && to) {
			void saveBeforeLeaving().then((saved) => {
				if (saved)
					// eslint-disable-next-line svelte/no-navigation-without-resolve
					void goto(to.url.pathname + to.url.search + to.url.hash);
			});
		}
	});

	onMount(() => {
		if (!desktopClient) return;
		const desktop = window as Window & { saveNotesForClose?: () => string };
		let closing = false;
		let blocked = false;
		desktop.saveNotesForClose = () => {
			if (closing) return 'saving';
			if (blocked) {
				blocked = false;
				return 'blocked';
			}
			if (!activeNotes?.pendingDraft) return 'ready';
			closing = true;
			void saveBeforeLeaving().then((saved) => {
				blocked = !saved;
				closing = false;
			});
			return 'saving';
		};
		return () => {
			delete desktop.saveNotesForClose;
		};
	});

	/** Lets a tab's live content step aside before the tab leaves the page. */
	function announceRemoval(node: HTMLElement) {
		beforeRemoval.announce(node);
		return { duration: 0 };
	}

	const place = (url?: URL) => (url ? url.pathname + url.search : '');
	afterNavigate(({ from, to }) => {
		const request = sidePanelNotices.request;
		if (request && to?.params?.id !== request.sessionId) sidePanelNotices.request = null;
		if (place(from?.url) !== place(to?.url)) {
			phoneTab = null;
			mainTab = null;
			settingsOverlay.close();
		}
	});
	onDestroy(() => {
		settingsOverlay.close();
		sidePanelHost.clear();
	});

	function showPhoneTab(value: string | null) {
		phoneTab = value;
		if (value) activeTab = value;
	}

	function sideChatShortcut(event: KeyboardEvent) {
		if (
			!(event.ctrlKey || event.metaKey) ||
			event.altKey ||
			event.defaultPrevented ||
			event.isComposing ||
			!watched ||
			isCodeSession ||
			isTerminalFocused(event.target) ||
			hasOpenOverlay()
		)
			return;
		const key = event.key.toLowerCase();
		if (event.shiftKey && key === 'l' && desktopClient && inSession) {
			event.preventDefault();
			if (event.repeat) return;
			const side = watched.side;
			if (side.voice.status === 'idle') void side.startLive();
			else void side.voice.hangUp();
			return;
		}
		if (event.shiftKey || key !== 'j') return;
		event.preventDefault();
		if (phone) {
			showPhoneTab(shownPhoneTab === 'side-chat' ? null : 'side-chat');
			if (phoneTab) watched.side.openCurrent();
			return;
		}
		if (shownMainTab === 'side-chat') {
			mainTab = null;
			return;
		}
		if (panelOpen && shownTab === 'side-chat') {
			togglePanel();
			return;
		}
		activeTab = 'side-chat';
		if (!panelOpen) togglePanel();
		watched.side.openCurrent();
	}
</script>

<svelte:window onkeydown={sideChatShortcut} />

{#snippet tabBody(value: string)}
	{@const panel = tabs.find((tab) => tab.value === value)?.panel}
	<div
		class={value === 'plan' ? 'flex min-h-0 flex-1 flex-col' : 'min-h-0 flex-1'}
		out:announceRemoval|global
	>
		{#if value === 'plan'}
			{#if plan}
				{#key plan}<PlanDiagram
						{plan}
						{statuses}
						linked={linkedNodes}
						onfollow={followPlanNode}
					/>{/key}
			{:else}
				<p class="p-5 text-xs text-muted-foreground">
					{watched?.isChat || watched?.isPractice
						? 'Lesson plans are available in teaching sessions.'
						: 'Your lesson plan will appear here after the opening questions.'}
				</p>
			{/if}
		{:else if value === 'jobs'}
			{#if watched}
				<JobsPanel feed={watched.jobs} title={watched.record?.title ?? ''} />
			{/if}
		{:else if value === 'files'}
			{#if activeFiles}
				{@const notesOwner = activeNotes}
				{@const files = activeFiles}
				<LazyView load={loadFilesPanel}>
					{#snippet children(FilesPanel)}
						{#key files.key}<FilesPanel
								{files}
								emptyMessage={onSyllabus
									? 'Attach a folder or file to read it here beside your syllabus.'
									: isCodeSession
										? 'Attach a folder or file to read it here beside your terminals.'
										: undefined}
								canAsk={!onSyllabus && !isCodeSession && (watched?.canAddReference ?? false)}
								askDisabledReason="Max 5 quotes"
								canSideChat={!onSyllabus &&
									!isCodeSession &&
									Boolean(watched?.record?.side_segments.current)}
								askAcceptsImages={watched?.composerAcceptsImages ?? true}
								sideChatAcceptsImages={watched?.acceptsImages ?? true}
								onask={onSyllabus || isCodeSession
									? undefined
									: (reference) => watched?.addReference(reference)}
								onsidechat={onSyllabus || isCodeSession ? undefined : openSideChatWithQuote}
								onaskarea={onSyllabus || isCodeSession
									? undefined
									: (reference, picture) => watched?.askWithImage(picture, reference) ?? noSession}
								onsidechatarea={onSyllabus || isCodeSession ? undefined : sideChatWithArea}
								oneditnote={(path) => editInNotes(path, notesOwner)}
							/>{/key}
					{/snippet}
				</LazyView>
			{/if}
		{:else if value === 'notes'}
			{#if activeNotes}
				{@const notes = activeNotes}
				<LazyView load={loadNotesPanel}>
					{#snippet children(NotesPanel)}
						{#key notes.key}<NotesPanel
								{notes}
								files={activeFiles ?? undefined}
								canIncludeLesson={!onSyllabus && !isCodeSession}
							/>{/key}
					{/snippet}
				</LazyView>
			{/if}
		{:else if value === 'demos'}
			{#if watched?.demos}<DemosPanel demos={watched.demos} />
			{:else if watched?.lessonDemos?.selected}
				{@const lesson = watched}
				{@const demo = lesson.lessonDemos!.tabItem}
				<LessonDemosPanel
					demos={lesson.lessonDemos!}
					active={tabVisible(LESSON_DEMOS_TAB)}
					inverted={(demo && lesson.record?.artifact_views?.[demo.id]) ?? false}
					oninvert={(value) => demo && lesson.setInverted(demo.id, value)}
					onsenderror={(text) => lesson.sendDemoError(text)}
				/>
			{/if}
		{:else if value === 'side-chat' && watched}
			<SideChatPanel
				feed={watched.side}
				acceptsImages={watched.acceptsImages}
				jobs={watched.jobs.jobs}
				demos={watched.lessonDemos}
			/>
		{:else if panel && watched}
			<PluginPanel
				pluginId={panel.pluginId}
				panelId={panel.panelId}
				sessionId={watched.id}
				itemId={panelItem?.tab === value ? panelItem.itemId : undefined}
				ontaken={() => (panelItem = null)}
			/>
		{/if}
	</div>
{/snippet}
{#snippet unseenDot(tab: string | undefined, testid: string)}
	<span
		class="absolute top-1 right-1 size-1.5 rounded-full bg-primary"
		role="status"
		aria-label={watched ? sidePanelNotices.unseenLabel(watched.id, tab) : ''}
		data-testid={testid}
	></span>
{/snippet}
{#snippet tabIcon(tab: PanelTab, className: string)}
	{#if tab.panel}
		<PluginIcon svg={tab.panel.svg} class={className} />
	{:else if tab.icon}
		<tab.icon class={className} aria-hidden="true" />
	{/if}
{/snippet}
{#snippet panelToggle()}
	<Button
		variant="ghost"
		size="icon-sm"
		aria-label="Toggle right panel"
		title={panelOpen
			? 'Close right panel'
			: `Open right panel · ${panelTabs.find((tab) => tab.value === shownTab)?.label}`}
		aria-expanded={panelOpen}
		data-panel-toggle
		class={cn(
			'relative text-muted-foreground hover:text-foreground aria-expanded:bg-transparent',
			compactMode.slim && 'size-7'
		)}
		onclick={() => void toggleFromHeader()}
	>
		<PanelRight class="size-4" />
		{#if !panelOpen && watched && sidePanelNotices.hasUnseen(watched.id)}{@render unseenDot(
				undefined,
				'panel-toggle-dot'
			)}{/if}
	</Button>
{/snippet}
{#snippet topNotices()}
	<ReconnectingLine />
	{#if plugins.actionFailure}
		<div
			role="alert"
			class="flex shrink-0 items-center gap-3 border-b bg-destructive/10 px-4 py-2 text-xs text-destructive"
			data-testid="plugin-action-failure"
		>
			<span class="min-w-0 flex-1 break-words">
				{plugins.actionFailure.plugin}: {plugins.actionFailure.action} failed — {plugins
					.actionFailure.message}
			</span>
			<Button variant="ghost" size="xs" onclick={() => (plugins.actionFailure = null)}>
				Dismiss
			</Button>
		</div>
	{/if}
{/snippet}
{#snippet sessionTitle(controller: SessionController)}
	{#key controller.id}
		<RenameSession
			id={controller.id}
			title={controller.record?.title ?? ''}
			onrenamed={renameHandler(controller)}
			floatError
		/>
	{/key}
{/snippet}

<Sidebar.Provider
	bind:open={sidebarOpen}
	floating={floatingSidebar}
	ignoresShortcut={keepsCtrlB}
	class="h-svh overflow-hidden"
>
	<SidebarBehavior />
	<CompactSidebar region={sidebarRoot} />
	<Sidebar.Root bind:ref={sidebarRoot} collapsible="offcanvas">
		<Sidebar.Header class="gap-0.5 px-2.5 pt-[calc(var(--safe-top)+0.5rem)] pb-0.5">
			<div class="mb-1 flex h-8 items-center justify-between gap-2 pr-0.5 pl-2">
				<span class="truncate text-sm font-semibold tracking-tight text-foreground">Verstehen</span>
				{#if drawer || sidebarOpen || compactMode.active}
					<Sidebar.Trigger
						title="Toggle sidebar (Ctrl+B)"
						aria-expanded={drawer ? undefined : !compactMode.active || compactMode.left.revealed}
						class="text-muted-foreground hover:bg-sidebar-accent hover:text-foreground aria-expanded:bg-transparent"
						onclick={restoreSidebarTriggerFocus}
					/>
				{/if}
			</div>
			<div
				class="group/new flex h-8 items-center rounded-md transition-colors hover:bg-sidebar-accent coarse:min-h-11"
				data-testid="sidebar-new-session"
			>
				<!-- eslint-disable svelte/no-navigation-without-resolve -->
				<a
					href={newSessionHref('chat')}
					class="flex h-full min-w-0 flex-1 items-center gap-2 rounded-l-md pr-1 pl-2 text-[13px] font-medium text-foreground focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:outline-none"
				>
					<!-- eslint-enable svelte/no-navigation-without-resolve -->
					<SquarePen
						class="size-4 shrink-0 text-muted-foreground transition-colors group-hover/new:text-foreground"
					/>
					<span class="truncate">New session</span>
				</a>
				<DropdownMenu.Root>
					<DropdownMenu.Trigger>
						{#snippet child({ props })}<button
								{...props}
								type="button"
								aria-label="Choose session type"
								title="Choose session type"
								class="flex size-8 shrink-0 items-center justify-center rounded-r-md text-muted-foreground transition-colors hover:bg-foreground/5 hover:text-foreground focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:outline-none aria-expanded:bg-foreground/5 aria-expanded:text-foreground coarse:size-11"
							>
								<ChevronDown class="size-3.5" />
							</button>{/snippet}
					</DropdownMenu.Trigger>
					<DropdownMenu.Content align="end" class="min-w-44">
						{#each creatableKinds(!desktopClient) as choice (choice.mode)}
							<DropdownMenu.Item data-testid={`sidebar-new-${choice.mode}`}>
								{#snippet child({ props })}
									<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
									<a {...props} href={newSessionHref(choice.mode)}>
										<choice.icon aria-hidden="true" class="size-4 text-muted-foreground" />
										{choice.label}
									</a>
								{/snippet}
							</DropdownMenu.Item>
						{/each}
					</DropdownMenu.Content>
				</DropdownMenu.Root>
			</div>
		</Sidebar.Header>
		<Sidebar.Content class="gap-1 px-2.5 pb-3">
			<SessionList />
		</Sidebar.Content>
		<Sidebar.Footer
			class="gap-0.5 border-t border-sidebar-border/80 px-2.5 pt-2 pb-[calc(var(--safe-bottom)+0.5rem)]"
		>
			<SyncBadge />
			<PluginActions surface={{ kind: 'sidebar' }} />
			<nav aria-label="Library" class="flex flex-col gap-0.5">
				{#each libraryLinks as item (item.testid)}
					<a
						href={item.href}
						aria-current={item.active ? 'page' : undefined}
						data-testid={item.testid}
						class={cn(
							'flex h-8 items-center gap-2 rounded-md px-2 text-[13px] text-muted-foreground transition-colors hover:bg-sidebar-accent hover:text-foreground coarse:min-h-11',
							item.active && 'bg-sidebar-accent font-medium text-foreground'
						)}
					>
						<item.icon class="size-4 shrink-0" />
						<span class="truncate">{item.label}</span>
					</a>
				{/each}
				<a
					href={resolve('/settings')}
					class={cn(
						'flex h-8 items-center gap-2 rounded-md px-2 text-[13px] text-muted-foreground transition-colors hover:bg-sidebar-accent hover:text-foreground coarse:min-h-11',
						settingsOverlay.open && 'bg-sidebar-accent font-medium text-foreground'
					)}
					onclick={(event: MouseEvent) => {
						if (
							phone ||
							event.metaKey ||
							event.ctrlKey ||
							event.shiftKey ||
							event.altKey ||
							event.button !== 0
						)
							return;
						event.preventDefault();
						settingsOverlay.show();
					}}
				>
					<Settings class="size-4 shrink-0" />
					<span class="truncate">Settings</span>
				</a>
			</nav>
		</Sidebar.Footer>
	</Sidebar.Root>
	<main
		bind:this={workspace}
		data-app-frame
		class="flex min-w-0 flex-1 flex-col"
		data-inspect-lesson={watched && inSession && !isCodeSession && !settingsOverlay.open
			? (shownMainTab ?? shownPhoneTab ?? (panelOpen ? `lesson with ${shownTab}` : 'lesson'))
			: undefined}
	>
		<Resizable.PaneGroup
			direction="horizontal"
			autoSaveId={tablet ? 'verstehen-lesson-tablet' : 'verstehen-lesson'}
			class="min-h-0 flex-1"
		>
			<Resizable.Pane
				id="lesson"
				order={1}
				defaultSize={tablet ? 55 : 66}
				minSize={tablet ? 35 : 20}
			>
				<div class="flex h-full min-w-0 flex-col">
					<TopBar class={phone ? 'px-2' : 'px-3'} pin notices={topNotices}>
						{#if drawer || !sidebarOpen || compactMode.active}
							<Sidebar.Trigger
								title="Toggle sidebar (Ctrl+B)"
								aria-expanded={drawer ? undefined : compactMode.active && compactMode.left.revealed}
								class={compactMode.slim ? 'size-7' : undefined}
								onclick={restoreSidebarTriggerFocus}
							/>
						{/if}
						{#if phone}
							{#if shownPhoneTab}
								<Button
									variant="ghost"
									size="sm"
									class="gap-1.5"
									data-testid="phone-lesson"
									onclick={() => showPhoneTab(null)}
								>
									<ArrowLeft class="size-4" />
									{isCodeSession ? 'Code' : 'Lesson'}
								</Button>
							{/if}
							{#if !shownPhoneTab && inSession && watched?.record}
								<div class="min-w-0 flex-1 px-2" data-testid="phone-heading">
									{@render sessionTitle(watched)}
								</div>
							{:else}
								<span
									class={shownPhoneTab
										? 'sr-only'
										: 'min-w-0 flex-1 truncate px-2 text-sm font-medium'}
									data-testid="phone-heading"
								>
									{shownPhoneTab ? shownPhoneLabel : heading}
								</span>
							{/if}
							{#if shownPhoneTab}<span class="flex-1"></span>{/if}
							{#if isCodeSession && codeControls}{@render codeControls()}{/if}
							{#if !noPanel}
								<div role="group" aria-label="Right panel" class="flex shrink-0 gap-0.5">
									{#each tabs as tab (tab.value)}
										{@const { value, label } = tab}
										<Button
											variant={shownPhoneTab === value ? 'secondary' : 'ghost'}
											size="icon"
											class="relative"
											aria-label={label}
											aria-pressed={shownPhoneTab === value}
											onclick={() => showPhoneTab(shownPhoneTab === value ? null : value)}
										>
											{@render tabIcon(tab, 'size-4')}
											{#if watched && sidePanelNotices.hasUnseen(watched.id, value)}
												{@render unseenDot(value, value === 'demos' ? 'demos-dot' : 'tab-dot')}
											{/if}
										</Button>
									{/each}
								</div>
							{/if}
						{:else}
							{#if shownMainTab && shownMainMeta}
								<Button
									variant="ghost"
									size="sm"
									class="shrink-0 gap-1.5 px-2"
									data-testid="main-return-lesson"
									onclick={returnToLesson}
								>
									<ArrowLeft class="size-4" />
									{mainReturnLabel}
								</Button>
								<span
									class="flex shrink-0 items-center gap-1.5 rounded-md bg-accent px-2 py-1 text-[13px] font-medium text-foreground"
									data-testid="main-tab-badge"
								>
									{@render tabIcon(shownMainMeta, 'size-3.5')}
									{shownMainMeta.label}
								</span>
							{/if}
							{#if onPluginView || onStations || onSyllabus}<span
									class="min-w-0 truncate px-2 text-sm font-medium"
									data-testid={onStations
										? 'stations-title'
										: onSyllabus
											? 'syllabus-route-title'
											: 'plugin-view-title'}
								>
									{heading}
								</span>{/if}
							{#if inSession && watched?.record}
								<div
									class="flex min-w-0 flex-1 items-center gap-1.5 px-1"
									data-testid="session-header"
								>
									<div class={cn('min-w-0', isCodeSession ? 'max-w-48 shrink-0' : 'max-w-md')}>
										{@render sessionTitle(watched)}
									</div>
									{#if watched.isCode}
										{#if codeControls}{@render codeControls()}{/if}
									{:else}
										<SessionPhaseMeta controller={watched} />
									{/if}
								</div>
							{:else}
								<span class="flex-1"></span>
							{/if}
							{#if topBarSurface}<PluginActions surface={topBarSurface} />{/if}
							{#if !noPanel && !panelOpen}
								<div
									role="group"
									aria-label="Session tools"
									class="hidden items-center gap-0.5 @xl:flex"
								>
									{#each panelTabs as tab (tab.value)}
										{@const { value, label } = tab}
										<Button
											variant="ghost"
											size="sm"
											aria-label={`Open ${label}`}
											title={value === 'side-chat' ? 'Side chat (Ctrl+J)' : label}
											class={cn(
												'relative gap-1.5 px-2 text-[13px] text-muted-foreground',
												compactMode.slim && 'h-7'
											)}
											data-open-tab={value}
											onclick={() => void toggleFromHeader(value)}
										>
											{@render tabIcon(tab, 'size-4')}<span class="@max-3xl:sr-only">
												{label}
											</span>
											{#if watched && sidePanelNotices.hasUnseen(watched.id, value)}
												{@render unseenDot(
													value,
													value === 'demos' ? 'header-demos-dot' : 'header-tab-dot'
												)}
											{/if}
										</Button>
									{/each}
								</div>
								{@render panelToggle()}
							{/if}
						{/if}
						{#if desktopClient && inSession && watched && !isCodeSession}
							{@const voice = watched.side.voice}
							{#if voice.status !== 'idle'}
								<span
									class="flex shrink-0 items-center gap-1 text-xs text-primary"
									data-testid="lesson-live-status"
									role="status"
								>
									<AudioLines class="size-4" aria-hidden="true" />
									{voice.status === 'connecting'
										? 'Connecting…'
										: voice.status === 'ending'
											? 'Saving…'
											: voice.muted
												? 'Live muted'
												: 'Live'}
								</span>
								<Button
									variant="ghost"
									size="icon-xs"
									aria-label="Hang up Live"
									title="Hang up Live (Ctrl+Shift+L)"
									disabled={voice.status === 'ending'}
									onclick={() => void voice.hangUp()}
								>
									<PhoneOff aria-hidden="true" />
								</Button>
							{:else if voice.error}
								<span
									role="status"
									class="max-w-48 min-w-0 truncate text-xs text-destructive"
									title={voice.error}
								>
									{voice.error}
								</span>
							{/if}
						{/if}
					</TopBar>
					<div class="relative isolate min-h-0 flex-1">
						<div
							class={cn('h-full', shownPhoneTab && 'invisible isolate', shownMainTab && 'hidden')}
							inert={shownPhoneTab || shownMainTab ? true : undefined}
						>
							{@render children()}
						</div>
						{#if shownPhoneTab}
							<section
								class="absolute inset-0 z-30 flex flex-col bg-background pb-(--safe-bottom)"
								aria-label={shownPhoneLabel}
								data-testid="phone-tab-screen"
							>
								{@render tabBody(shownPhoneTab)}
							</section>
						{:else if shownMainTab}
							<section
								class="flex h-full flex-col bg-background"
								aria-label={shownMainMeta?.label}
								data-testid="main-tab-screen"
							>
								{@render tabBody(shownMainTab)}
							</section>
						{/if}
					</div>
				</div>
			</Resizable.Pane>
			{#if panelOpen && !noPanel && !phone && panelTabs.length > 0}
				<Resizable.Handle
					aria-label="Resize right panel"
					class="z-10 after:w-2 hover:bg-ring focus-visible:bg-ring"
					withHandle
				/>
				<Resizable.Pane
					id="right-panel"
					order={2}
					defaultSize={tablet ? 45 : 34}
					minSize={tablet ? 35 : 20}
					maxSize={tablet ? 65 : 80}
				>
					<aside
						class="@container/panel h-full bg-background"
						aria-label={onSyllabus || isCodeSession ? 'Files' : 'Session tools'}
					>
						<Tabs.Root
							value={shownTab}
							onValueChange={(value) => (activeTab = value)}
							class="flex h-full flex-col"
						>
							<TopBar class="px-1.5">
								<Tabs.List
									aria-label="Right panel"
									class="flex min-w-0 flex-1 items-center gap-0.5 overflow-x-auto"
								>
									{#each panelTabs as tab (tab.value)}
										{@const { value, label } = tab}
										<Tabs.Trigger
											data-panel-tab
											{value}
											title={label}
											aria-label={label}
											class="relative flex h-8 min-w-7 flex-auto items-center justify-center gap-1.5 rounded-md px-1 text-[13px] font-medium whitespace-nowrap text-muted-foreground hover:bg-muted hover:text-foreground data-[state=active]:bg-accent data-[state=active]:text-foreground @lg/panel:flex-none @lg/panel:px-2.5 coarse:h-11 coarse:min-w-10"
										>
											{@render tabIcon(
												tab,
												cn(
													'size-4 shrink-0',
													panelTabs.length > 3 && '@[350px]/panel:hidden @lg/panel:block'
												)
											)}
											<span
												class={cn(
													'sr-only',
													panelTabs.length > 3
														? '@[350px]/panel:not-sr-only'
														: '@[235px]/panel:not-sr-only'
												)}
											>
												{label}
											</span>
											{#if watched && sidePanelNotices.hasUnseen(watched.id, value)}
												{@render unseenDot(value, value === 'demos' ? 'demos-dot' : 'tab-dot')}
											{/if}
										</Tabs.Trigger>
									{/each}
								</Tabs.List>
								{#if shownPanelMeta}
									<Button
										variant="ghost"
										size="icon-sm"
										aria-label={`Move ${shownPanelMeta.label} to main pane`}
										title={`Move ${shownPanelMeta.label} to main pane`}
										data-testid="move-to-main"
										class={compactMode.slim ? 'size-7' : undefined}
										onclick={() => moveToMain(shownPanelMeta.value)}
									>
										<ArrowLeftToLine class="size-4" />
									</Button>
								{/if}
								{@render panelToggle()}
							</TopBar>
							{#each panelTabs as { value } (value)}
								<Tabs.Content {value} class="isolate flex min-h-0 flex-1 flex-col">
									{@render tabBody(value)}
								</Tabs.Content>
							{/each}
						</Tabs.Root>
					</aside>
				</Resizable.Pane>
			{/if}
		</Resizable.PaneGroup>
	</main>
	{#if desktopClient}<SidePanelNotices />{/if}
	{#if settingsOverlay.open}
		<SettingsDialog />
	{/if}
</Sidebar.Provider>
