import { layout } from './tiers.svelte.js';

export type LessonDemoPlace = 'conversation' | 'panel';

const storageKey = 'verstehen-lesson-demos-in';

function read(): LessonDemoPlace {
	try {
		return localStorage.getItem(storageKey) === 'panel' ? 'panel' : 'conversation';
	} catch {
		return 'conversation';
	}
}

/** Where this device shows a lesson's interactive demos and notebooks: the conversation or the side panel.
 * The choice is kept per device in `localStorage`; the phone has no side panel and never uses it.
 */
export class LessonDemoPlacement {
	choice = $state<LessonDemoPlace>(read());
	readonly effective = $derived<LessonDemoPlace>(
		layout.tier === 'phone' ? 'conversation' : this.choice
	);

	set(next: LessonDemoPlace): void {
		this.choice = next;
		try {
			if (next === 'panel') localStorage.setItem(storageKey, next);
			else localStorage.removeItem(storageKey);
		} catch {
			/* The choice still applies for this visit. */
		}
	}
}

export const lessonDemoPlacement = new LessonDemoPlacement();
