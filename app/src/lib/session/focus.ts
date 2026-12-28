import { setLessonFocus } from '#lib/api/client.js';

let client: string | undefined;
let sequence = 0;
let readLesson: (() => string | null) | undefined;
let announced: string | null = null;

function announce(session: string | null) {
	if (!client || session === announced) return;
	announced = session;
	const request = ++sequence;
	void setLessonFocus(client, request, session).catch(() => {
		if (request === sequence) announced = null;
	});
}

function publish() {
	announce(
		document.visibilityState === 'visible' && document.hasFocus() ? (readLesson?.() ?? null) : null
	);
}

const hide = () => announce(null);

export const lessonFocus = {
	connect(connection: string | undefined) {
		client = connection;
		announced = null;
		publish();
	},
	refresh: publish,
	watch(read: () => string | null) {
		readLesson = read;
		let frame = 0;
		const focusChanged = () => {
			cancelAnimationFrame(frame);
			frame = requestAnimationFrame(publish);
		};
		window.addEventListener('focus', focusChanged);
		window.addEventListener('blur', focusChanged);
		window.addEventListener('pagehide', hide);
		document.addEventListener('visibilitychange', publish);
		publish();
		return () => {
			cancelAnimationFrame(frame);
			window.removeEventListener('focus', focusChanged);
			window.removeEventListener('blur', focusChanged);
			window.removeEventListener('pagehide', hide);
			document.removeEventListener('visibilitychange', publish);
			if (readLesson === read) {
				readLesson = undefined;
				publish();
			}
		};
	}
};
