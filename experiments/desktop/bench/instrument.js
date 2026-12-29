(() => {
	if (window.__bench) return;
	const events = [];
	const longTasks = [];
	const armed = {};
	let frames = null;

	const afterPaint = (callback) => requestAnimationFrame(() => setTimeout(callback, 0));

	for (const type of ['click', 'keydown'])
		addEventListener(
			type,
			(event) => {
				if (!event.isTrusted) return;
				const start = event.timeStamp;
				for (const pending of Object.values(armed)) pending.start ??= start;
				afterPaint(() => events.push({ type, ms: performance.now() - start }));
			},
			true
		);

	new PerformanceObserver((list) => {
		for (const task of list.getEntries())
			longTasks.push({ start: task.startTime, ms: task.duration });
	}).observe({ type: 'longtask', buffered: true });

	/** Time from the next trusted click or key press until `condition` holds and is painted. */
	function arm(name, condition) {
		const pending = (armed[name] = { start: null, ms: null });
		const poll = () => {
			if (armed[name] !== pending) return;
			if (pending.start !== null && condition())
				return afterPaint(() => (pending.ms = performance.now() - pending.start));
			requestAnimationFrame(poll);
		};
		poll();
	}

	function startFrames() {
		const run = { gaps: [], last: performance.now(), active: true, from: performance.now() };
		frames = run;
		const tick = (now) => {
			if (!run.active) return;
			run.gaps.push(now - run.last);
			run.last = now;
			requestAnimationFrame(tick);
		};
		requestAnimationFrame(tick);
	}

	function stopFrames() {
		frames.active = false;
		frames.gaps.push(performance.now() - frames.last);
		return { from: frames.from, to: performance.now(), gaps: frames.gaps };
	}

	/** The first visible element matching a selector whose label or text equals `name`. */
	function find(selector, name) {
		return [...document.querySelectorAll(selector)].find(
			(element) =>
				element.checkVisibility() &&
				(name === undefined ||
					(element.getAttribute('aria-label') ?? element.textContent.trim()) === name)
		);
	}

	/** Scroll an element into view and return its center, or why it cannot be clicked. */
	function point(selector, name) {
		const element = find(selector, name);
		if (!element) return { error: 'not found' };
		element.scrollIntoView({ block: 'nearest', inline: 'nearest' });
		const box = element.getBoundingClientRect();
		const x = box.x + box.width / 2;
		const y = box.y + box.height / 2;
		const top = document.elementFromPoint(x, y);
		if (!top || !(element === top || element.contains(top)))
			return { error: `covered by ${top?.outerHTML.slice(0, 120)}` };
		return { x, y, width: box.width, height: box.height, left: box.x, top: box.y };
	}

	window.__bench = { events, longTasks, armed, arm, startFrames, stopFrames, find, point };
})();
