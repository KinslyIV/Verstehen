import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import { ABORTED } from '#lib/abort.js';
import { getCodeDemo, listCodeDemos, type CodeDemoItem } from '#lib/api/client.js';
import { clientMode } from '#lib/api/connection.js';
import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';

export const CODE_DEMOS_CHANGED = 'verstehen:code-demos-changed';

/** What the learner of one Code session has not noticed yet; it outlives the controller. */
class DemoNotices {
	/** A demo arrived or failed while the Demos tab was out of sight. */
	unseen = $state(false);
	/** Demos that failed their check since the chooser was last opened. */
	unopened = new SvelteSet<string>();
}

const notices = new SvelteMap<string, DemoNotices>();
/** The sessions whose Demos tab is on screen: they show their own arrivals. */
const onScreen = new SvelteMap<string, CodeDemosController>();

/** Forget a deleted session's unnoticed demos and their message. */
export function forgetDemoNotices(sessionId: string): void {
	notices.delete(sessionId);
	sidePanelNotices.dismiss(sessionId, 'demos');
}

/** Whether a session has demos its learner has not noticed. */
export function hasDemoNotices(sessionId: string): boolean {
	return notices.has(sessionId);
}

/** Whether a session has a demo its learner has not seen yet (the dot on its row and tab). */
export function hasUnseenDemo(sessionId: string): boolean {
	return notices.get(sessionId)?.unseen ?? false;
}

/** A demo of `sessionId` just passed its check: unless that session is on screen, tell the learner. */
export function demoArrived(sessionId: string, demo: { id: string; title: string }): void {
	if (clientMode() === 'remote' || onScreen.has(sessionId)) return;
	let entry = notices.get(sessionId);
	if (!entry) notices.set(sessionId, (entry = new DemoNotices()));
	entry.unseen = true;
	sidePanelNotices.show({
		sessionId,
		tab: 'demos',
		itemId: demo.id,
		label: `New demo: ${demo.title}`
	});
}

/** One Code session's demos: the list, the selected demo's checked copy, and what is new.
 * The backend checks an unchecked demo as soon as an engine can; this only reads the outcome.
 */
export class CodeDemosController {
	demos = $state.raw<CodeDemoItem[]>([]);
	selectedId = $state<string | null>(null);
	/** The selected demo's last copy that passed its check; null before it loads or if none did. */
	html = $state<string | null>(null);
	loaded = $state(false);
	/** Set when a demo is new or changed after the first read; the layout takes it and clears it. */
	arrived = $state(false);
	/** A demo failed its check after the first read; the layout takes it and clears it. */
	failed = $state(false);
	private notices: DemoNotices;
	/** A failed demo other than the selected one is waiting in the chooser. */
	chooserDot = $derived([...this.unopened].some((id) => id !== this.selectedId));
	selected = $derived(this.demos.find((demo) => demo.id === this.selectedId) ?? null);
	private known = new SvelteMap<string, string>();
	private reading = false;
	private again = false;
	private lifetime = new AbortController();
	private detailRequest?: AbortController;

	constructor(readonly sessionId: string) {
		this.notices = notices.get(sessionId) ?? new DemoNotices();
		notices.set(sessionId, this.notices);
		onScreen.set(sessionId, this);
		sidePanelNotices.dismiss(sessionId, 'demos');
		window.addEventListener(CODE_DEMOS_CHANGED, this.onChanged);
		void this.refresh();
	}

	private onChanged = (event: Event) => {
		const id = (event as CustomEvent<string>).detail;
		if (!id || id === this.sessionId) void this.refresh();
	};

	get unseen(): boolean {
		return this.notices.unseen;
	}

	set unseen(value: boolean) {
		this.notices.unseen = value;
	}

	get unopened(): SvelteSet<string> {
		return this.notices.unopened;
	}

	select(id: string): void {
		this.unopened.delete(id);
		this.choose(id);
		void this.loadHtml();
	}

	/** The Demos tab is in front, so the learner sees the selected demo and its failure. */
	noticed(): void {
		this.unseen = false;
		if (this.selectedId) this.unopened.delete(this.selectedId);
	}

	/** The learner opened the chooser, so the failures in it are noticed. */
	chooserOpened(): void {
		this.unopened.clear();
	}

	private choose(id: string | null): void {
		if (id !== this.selectedId) this.html = null;
		this.selectedId = id;
	}

	async refresh(): Promise<void> {
		if (this.reading) {
			this.again = true;
			return;
		}
		this.reading = true;
		try {
			do {
				this.again = false;
				await this.read();
			} while (this.again && !this.lifetime.signal.aborted);
		} finally {
			this.reading = false;
		}
	}

	private async read(): Promise<void> {
		let demos: CodeDemoItem[];
		try {
			demos = await listCodeDemos(this.sessionId, this.lifetime.signal);
		} catch {
			return; // The next change announcement reads again.
		}
		if (this.lifetime.signal.aborted) return;
		const arrivals = demos.filter(
			(demo) => demo.state === 'checked' && this.known.get(demo.id) !== demo.updated_at
		);
		const failures = demos.filter(
			(demo) => demo.state === 'rejected' && this.known.get(demo.id) !== demo.updated_at
		);
		const first = !this.loaded;
		this.demos = demos;
		for (const id of this.unopened) {
			if (demos.find((demo) => demo.id === id)?.state !== 'rejected') this.unopened.delete(id);
		}
		for (const demo of demos) this.known.set(demo.id, demo.updated_at);
		this.loaded = true;
		if (!first && failures.length > 0) {
			for (const demo of failures) this.unopened.add(demo.id);
			this.failed = true;
		}
		if (!first && arrivals.length > 0) {
			this.choose(arrivals[0].id);
			this.arrived = true;
		} else if (!this.selected) {
			this.choose(demos.find((demo) => demo.state === 'checked')?.id ?? demos[0]?.id ?? null);
		}
		void this.loadHtml();
	}

	private async loadHtml(): Promise<void> {
		const id = this.selectedId;
		this.detailRequest?.abort(ABORTED);
		if (!id) {
			this.html = null;
			return;
		}
		const request = new AbortController();
		this.detailRequest = request;
		const signal = AbortSignal.any([request.signal, this.lifetime.signal]);
		try {
			const detail = await getCodeDemo(this.sessionId, id, signal);
			if (!signal.aborted && this.selectedId === id) this.html = detail.html;
		} catch {
			/* The next change announcement loads again. */
		}
	}

	dispose(): void {
		window.removeEventListener(CODE_DEMOS_CHANGED, this.onChanged);
		this.lifetime.abort(ABORTED);
		if (onScreen.get(this.sessionId) === this) onScreen.delete(this.sessionId);
		if (!this.unseen && this.unopened.size === 0) forgetDemoNotices(this.sessionId);
	}
}
