const storageKey = 'verstehen-adaptive-question-layout';

/** The stored switch: on unless the learner turned it off (also for a missing or invalid value). */
export function parseEnabled(stored: string | null): boolean {
	return stored !== 'off';
}

function read(): boolean {
	try {
		return parseEnabled(localStorage.getItem(storageKey));
	} catch {
		return true;
	}
}

/** Whether question cards may widen and split into columns, kept per device in `localStorage`. */
export class AdaptiveQuestionLayout {
	enabled = $state(read());

	set(next: boolean): void {
		this.enabled = next;
		try {
			if (next) localStorage.removeItem(storageKey);
			else localStorage.setItem(storageKey, 'off');
		} catch {
			/* The switch still applies for this visit. */
		}
	}
}

export const adaptiveQuestionLayout = new AdaptiveQuestionLayout();
