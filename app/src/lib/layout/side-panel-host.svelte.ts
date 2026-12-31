import { untrack } from 'svelte';
import type { Entry } from '#lib/api/client.js';

/** What the lesson layout tells plugins about the right panel of the session on screen. */
class SidePanelHost {
	/** The side panel is open on a desktop or tablet. */
	open = $state(false);
	/** The session on screen and its kind (`teaching`, `practice`, `chat` or `code`). */
	sessionId = $state<string | null>(null);
	sessionKind = $state<string | null>(null);
	/** Every saved entry of the session on screen, including the messages the thread has not loaded yet. */
	entries = $state.raw<Entry[]>([]);
	/** The tab shown in the main pane instead of the lesson. */
	mainTab = $state<string | null>(null);

	/** Counts requests to bring the conversation back from a tab shown in the main pane. */
	lessonRequests = $state(0);

	showLesson(): void {
		this.lessonRequests++;
	}

	/** The lesson layout left the page: no session is on screen. */
	clear(): void {
		this.open = false;
		this.mainTab = this.sessionId = this.sessionKind = null;
		this.entries = [];
	}

	/** Whether this tab can be on screen: in the open panel or in the main pane. */
	hosts(tab: string): boolean {
		return this.open || this.mainTab === tab;
	}
}

export const sidePanelHost = new SidePanelHost();

/** Calls `listener` when `read()` changes, not for its first value; the returned function stops it. */
export function watchValue<T>(read: () => T, listener: (value: T) => void): () => void {
	return $effect.root(() => {
		let first = true;
		$effect(() => {
			const value = read();
			if (first) return void (first = false);
			untrack(() => {
				try {
					listener(value);
				} catch (error) {
					console.error('Plugin listener failed', error);
				}
			});
		});
	});
}
