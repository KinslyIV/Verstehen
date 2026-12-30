import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import { ABORTED } from '#lib/abort.js';
import { checkCodeDemo, getCodeDemo, listCodeDemos, type CodeDemoItem } from '#lib/api/client.js';

export const CODE_DEMOS_CHANGED = 'verstehen:code-demos-changed';

/** One Code session's demos: the list, the selected demo's checked copy, and what is new.
 * An unchecked demo is checked here, in this window, as soon as the list shows it.
 */
export class CodeDemosController {
	demos = $state.raw<CodeDemoItem[]>([]);
	selectedId = $state<string | null>(null);
	/** The selected demo's last copy that passed its check; null before it loads or if none did. */
	html = $state<string | null>(null);
	loaded = $state(false);
	/** Set when a demo is new or changed after the first read; the layout takes it and clears it. */
	arrived = $state(false);
	/** A demo arrived while the Demos tab was out of sight. */
	unseen = $state(false);
	selected = $derived(this.demos.find((demo) => demo.id === this.selectedId) ?? null);
	private known = new SvelteMap<string, string>();
	private checking = new SvelteSet<string>();
	private reading = false;
	private again = false;
	private lifetime = new AbortController();

	constructor(readonly sessionId: string) {
		window.addEventListener(CODE_DEMOS_CHANGED, this.onChanged);
		void this.refresh();
	}

	private onChanged = (event: Event) => {
		const id = (event as CustomEvent<string>).detail;
		if (!id || id === this.sessionId) void this.refresh();
	};

	select(id: string): void {
		this.choose(id);
		void this.loadHtml();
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
		const first = !this.loaded;
		this.demos = demos;
		for (const demo of demos) this.known.set(demo.id, demo.updated_at);
		this.loaded = true;
		if (!first && arrivals.length > 0) {
			this.choose(arrivals[0].id);
			this.arrived = true;
		} else if (!this.selected) {
			this.choose(demos.find((demo) => demo.state === 'checked')?.id ?? demos[0]?.id ?? null);
		}
		void this.loadHtml();
		for (const demo of demos) if (demo.state === 'unchecked') void this.check(demo);
	}

	private async loadHtml(): Promise<void> {
		const id = this.selectedId;
		if (!id) {
			this.html = null;
			return;
		}
		try {
			const detail = await getCodeDemo(this.sessionId, id, this.lifetime.signal);
			if (this.selectedId === id) this.html = detail.html;
		} catch {
			/* The next change announcement loads again. */
		}
	}

	private async check(demo: CodeDemoItem): Promise<void> {
		const key = `${demo.id}:${demo.updated_at}`;
		if (this.checking.has(key)) return;
		this.checking.add(key);
		try {
			await checkCodeDemo(this.sessionId, demo.id); // The check outlives this view.
		} catch {
			return; // It stays unchecked until a window can run it.
		}
		void this.refresh();
	}

	dispose(): void {
		window.removeEventListener(CODE_DEMOS_CHANGED, this.onChanged);
		this.lifetime.abort(ABORTED);
	}
}
