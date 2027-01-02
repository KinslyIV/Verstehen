import type { SelectOption } from '#lib/components/ui/select/index.js';

export type Cleanup = () => void | Promise<void>;
export type PluginSession = 'teaching' | 'practice' | 'chat';
/** The session kinds a side-panel tab can belong to; `code` only on a local desktop Code session. */
export type PanelSession = PluginSession | 'code';

export interface ToolRenderer {
	toolName: string;
	mount(
		container: HTMLElement,
		tool: {
			input: unknown;
			result?: { text: string; details: unknown; isError: boolean };
			stopped: boolean;
			signal: AbortSignal;
			/** The session the call belongs to; empty when the card is shown outside a session. */
			sessionId: string;
			/** The call's id: one card per call, the same across remounts. */
			toolCallId: string;
			/** The result came in while this session was on screen, not from the saved lesson. */
			arrived: boolean;
		}
	): void | Cleanup | Promise<void | Cleanup>;
}

/** A call to a plugin's tool that has a result, as the lesson saved it. */
export interface SavedToolCall {
	toolCallId: string;
	toolName: string;
	input: unknown;
	result: { text: string; details: unknown; isError: boolean };
}

export interface ViewRegistration {
	id: string;
	name: string;
	mount(container: HTMLElement, signal: AbortSignal): void | Cleanup | Promise<void | Cleanup>;
}

export interface PanelMountContext {
	readonly sessionId: string;
	/** The item the learner opened the tab for, when they did. */
	readonly itemId?: string;
	/** Aborts when the tab is closed, moved, or its session or plugin goes away. */
	readonly signal: AbortSignal;
	/** Calls `listener` when the learner asks for another item while the tab stays open. */
	onSelectItem(listener: (itemId: string) => void): () => void;
}

export interface PanelRegistration {
	id: string;
	name: string;
	/** Trusted SVG markup. */
	icon: string;
	sessions: PanelSession[];
	/** The tab is absent from a session until the plugin calls `setPanelAvailable` for it. */
	onDemand?: boolean;
	mount(
		container: HTMLElement,
		context: PanelMountContext
	): void | Cleanup | Promise<void | Cleanup>;
}

/** Item `itemId` arrived in the panel's tab of session `sessionId`; `label` is the message that says so. */
export interface PanelItem {
	panelId: string;
	sessionId: string;
	itemId: string;
	label: string;
	/** `false` only dots the tab; a closed panel does not open. Default `true`. */
	opens?: boolean;
}

/** Where this device shows a lesson's interactive items: beside the lesson text or in the side panel. */
export type LessonItemPlacement = 'conversation' | 'panel';

export type ActionContext =
	| { placement: 'sidebar'; surface: 'sidebar' }
	| { placement: 'graph'; surface: 'graph' }
	| {
			placement: 'top-bar';
			surface: 'session';
			sessionId: string;
			kind: PluginSession;
	  }
	| { placement: 'top-bar'; surface: 'plugin-view'; pluginId: string; viewId: string };

export interface ActionRegistration {
	id: string;
	name: string;
	/** Trusted SVG markup. */
	icon?: string;
	disabled?: boolean | ((context: ActionContext) => boolean);
	run(context: ActionContext): void | Promise<void>;
}

export type PlacementLocation = 'sidebar' | 'graph' | 'top-bar';

export interface PlacementRegistration {
	id: string;
	actionId: string;
	location: PlacementLocation;
	sessions?: PluginSession[];
	views?: string[];
}

export interface SettingsRowBase {
	key: string;
	label: string;
	description?: string;
	disabled?: boolean;
}

export type SettingsRow =
	| (SettingsRowBase & {
			type: 'toggle';
			value: boolean;
			onChange(value: boolean): void | Promise<void>;
			validate?(value: boolean): string | undefined;
	  })
	| (SettingsRowBase & {
			type: 'text';
			value: string;
			onChange(value: string): void | Promise<void>;
			validate?(value: string): string | undefined;
	  })
	| (SettingsRowBase & {
			type: 'dropdown';
			value: string;
			options: SelectOption[];
			onChange(value: string): void | Promise<void>;
			validate?(value: string): string | undefined;
	  })
	| (SettingsRowBase & {
			type: 'number' | 'slider';
			value: number;
			min?: number;
			max?: number;
			step?: number;
			onChange(value: number): void | Promise<void>;
			validate?(value: number): string | undefined;
	  });

export interface SettingsMountRegistration {
	mount(container: HTMLElement, signal: AbortSignal): void | Cleanup | Promise<void | Cleanup>;
}

export type SettingsRegistration = SettingsRowsProps | SettingsMountRegistration;

export interface WidgetHandle<Props> {
	update(next: Partial<Props>): void;
	dispose(): void;
}

export interface WidgetOptions {
	signal: AbortSignal;
}

export interface ButtonColorState {
	background?: string;
	text?: string;
	border?: string;
}

export interface ButtonColors extends ButtonColorState {
	hover?: ButtonColorState;
	active?: ButtonColorState;
	focusVisible?: ButtonColorState & { ring?: string };
	disabled?: ButtonColorState;
}

export interface ButtonProps {
	label: string;
	/** Trusted SVG markup. */
	icon?: string;
	iconOnly?: boolean;
	onClick(): void | Promise<void>;
	disabled?: boolean;
	variant?: 'default' | 'destructive' | 'outline' | 'secondary' | 'ghost' | 'link' | 'custom';
	/** CSS colors; applied only when `variant` is `custom`. */
	colors?: ButtonColors;
	size?: 'default' | 'xs' | 'sm' | 'lg' | 'icon' | 'icon-xs' | 'icon-sm' | 'icon-lg';
	title?: string;
}

export interface BadgeProps {
	text: string;
	/** A CSS color for the text and a tint behind it. */
	color?: string;
}

export interface MarkdownProps {
	text: string;
}

export interface SettingsRowsProps {
	rows: SettingsRow[];
}

export type UiContent =
	| HTMLElement
	| ((container: HTMLElement, signal: AbortSignal) => void | Cleanup | Promise<void | Cleanup>);

export interface DialogProps {
	/** The accessible name; headings belong to the content. */
	title: string;
	content: UiContent;
	onClose?(): void | Promise<void>;
}

export interface MenuItem {
	key: string;
	label: string;
	onSelect(): void | Promise<void>;
	disabled?: boolean;
}

export interface MenuProps {
	items: MenuItem[];
	label?: string;
	preferredSide?: 'up' | 'down';
	onClose?(): void | Promise<void>;
}

/** One run of highlighted code; the runs' text joins to the code, with `\n` line ends. */
export interface CodeRun {
	text: string;
	light?: string;
	dark?: string;
}

export interface SelectProps {
	value: string;
	options: SelectOption[];
	onValueChange(value: string): void;
	variant?: 'field' | 'ghost';
	disabled?: boolean;
	placeholder?: string;
	id?: string;
	'aria-label'?: string;
	'aria-labelledby'?: string;
	'aria-describedby'?: string;
	'data-testid'?: string;
}

export interface PluginUi {
	highlightCode(text: string, language: string): Promise<CodeRun[]>;
	mountButton(
		container: HTMLElement,
		props: ButtonProps,
		options: WidgetOptions
	): WidgetHandle<ButtonProps>;
	mountBadge(
		container: HTMLElement,
		props: BadgeProps,
		options: WidgetOptions
	): WidgetHandle<BadgeProps>;
	mountSelect(
		container: HTMLElement,
		props: SelectProps,
		options: WidgetOptions
	): WidgetHandle<SelectProps>;
	mountMarkdown(
		container: HTMLElement,
		props: MarkdownProps,
		options: WidgetOptions
	): WidgetHandle<MarkdownProps>;
	mountSettingsRows(
		container: HTMLElement,
		props: SettingsRowsProps,
		options: WidgetOptions
	): WidgetHandle<SettingsRowsProps>;
	openDialog(props: DialogProps, options: WidgetOptions): WidgetHandle<DialogProps>;
	openMenu(anchor: HTMLElement, props: MenuProps, options: WidgetOptions): WidgetHandle<MenuProps>;
}

/** Where a plugin asks for images to go; `lesson` picks the open dock or the composer. */
export type AttachDestination = 'lesson' | 'side-chat' | 'notes';

/** Where the images went. */
export type AttachImagesTarget = 'composer' | 'question' | 'practice' | 'side-chat' | 'notes';

export type AttachImagesResult =
	{ ok: true; target: AttachImagesTarget } | { ok: false; reason: string };

interface DrawingPadFigure {
	width?: number;
	height?: number;
	label?: string;
}

/** A figure for the tablet's canvas; a Mermaid diagram becomes editable shapes when it can. */
export type DrawingPadItem =
	| (DrawingPadFigure & { kind: 'image'; mimeType: string; dataUrl: string })
	| (DrawingPadFigure & { kind: 'mermaid'; source: string; svgDataUrl: string });

/** Sends a figure to every open pad and reports how many there are. */
export type DrawingPadSender = (item: DrawingPadItem) => Promise<{ clients: number }>;

export interface PluginAppControls {
	pathname(): string;
	openSession(id: string): void;
	openHome(): void;
	openView(id: string): void;
	openSettings(): void;
	attachSessionImages(
		files: File[],
		options?: { target?: AttachDestination }
	): Promise<AttachImagesResult>;
	/** Shows **Send to Drawing Pad** on figures until the plugin stops or the callback is called. */
	registerDrawingPadSender(sender: DrawingPadSender): () => void;
	/** Where the learner shows a lesson's demos and notebooks, and whether they can go to the side panel. */
	readonly lessonItems: {
		/** `conversation` or `panel`; `conversation` wherever the item cannot move (see `canMove`). */
		placement(panelId: string, sessionId: string): LessonItemPlacement;
		/** False on the phone and in a session of a kind the panel is not registered for: nowhere to move to. */
		canMove(panelId: string, sessionId: string): boolean;
		/** Calls `listener` when either changes. */
		onChange(listener: () => void): () => void;
		/** Calls `listener` now, and whenever the lesson on screen (or its saved calls to these tools, oldest first,
		 * old messages the thread has not shown yet included) changes; `sessionId` is null with no session open.
		 */
		watchSaved(
			toolNames: string[],
			listener: (sessionId: string | null, calls: SavedToolCall[]) => void
		): () => void;
	};
	/** Whether the panel's tab can be on screen: the side panel is open, or the tab was moved to the main pane. */
	panelHosted(panelId: string): boolean;
	onPanelHostChange(panelId: string, listener: (hosted: boolean) => void): () => void;
	/** Calls `listener` just before the app removes `element` or an ancestor of it, while it is still on the page.
	 * Live content (an iframe) moved elsewhere then keeps running; after the removal it would restart.
	 */
	onBeforeRemoval(element: HTMLElement, listener: () => void): () => void;
	/** Brings the conversation back to the main pane when a tab is shown there instead of it. */
	showConversation(): void;
	/** Opens the panel's tab for the open session and shows `itemId` in it, as if the learner opened it. */
	openPanel(panelId: string, sessionId: string, itemId?: string): void;
}

export type AppEventName = 'turn-settled' | 'session-leaving';

/** What a plugin's `activate(ctx)` receives. */
export interface PluginFrontendContext {
	readonly id: string;
	/** Aborts when the plugin is disabled. */
	readonly signal: AbortSignal;
	readonly backend: Record<string, (input?: unknown) => Promise<unknown>>;
	readonly app: PluginAppControls;
	readonly ui: PluginUi;
	registerToolRenderer(renderer: ToolRenderer): () => void;
	registerView(view: ViewRegistration): () => void;
	registerPanel(panel: PanelRegistration): () => void;
	announceItem(item: PanelItem): void;
	/** Shows or hides an `onDemand` panel's tab for one session. */
	setPanelAvailable(panelId: string, sessionId: string, available: boolean): void;
	registerAction(action: ActionRegistration): () => void;
	placeAction(placement: PlacementRegistration): () => void;
	registerSettings(settings: SettingsRowsProps): WidgetHandle<SettingsRowsProps>;
	registerSettings(settings: SettingsMountRegistration): () => void;
	registerSettings(settings: SettingsRegistration): WidgetHandle<SettingsRowsProps> | (() => void);
	refreshActions(): void;
	onNotification(topic: string, listener: (data: unknown) => void | Promise<void>): () => void;
	onResync(listener: () => void | Promise<void>): () => void;
	onAppEvent(
		event: AppEventName,
		listener: (sessionId: string) => void | Promise<void>
	): () => void;
	cleanup(fn: Cleanup): void;
}

export interface PluginModule {
	activate?(ctx: PluginFrontendContext): void | Cleanup | Promise<void | Cleanup>;
}
