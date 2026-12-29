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

	/** Whether the learner can see `text`: rendered, not transparent, in the viewport, on top. */
	function onScreen(node, text) {
		const element = node.parentElement;
		if (!element.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) return false;
		const range = document.createRange();
		range.setStart(node, node.data.indexOf(text));
		range.setEnd(node, node.data.indexOf(text) + text.length);
		const box = range.getBoundingClientRect();
		if (!box.width || !box.height) return false;
		const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
		return !!top && element.contains(top);
	}

	/** Track the text nodes under `root` holding `text`, looking only at what the page changes. */
	function textWatch(root, text) {
		const nodes = new Set();
		const collect = (node) => {
			if (!node.textContent?.includes(text)) return;
			if (node.nodeType === Node.TEXT_NODE) return nodes.add(node);
			const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
			while (walker.nextNode())
				if (walker.currentNode.data.includes(text)) nodes.add(walker.currentNode);
		};
		const observer = new MutationObserver((list) => {
			for (const change of list)
				if (change.type === 'characterData') collect(change.target);
				else change.addedNodes.forEach(collect);
		});
		observer.observe(document, { subtree: true, childList: true, characterData: true });
		collect(document.body);
		const held = () =>
			[...nodes].filter(
				(node) => node.isConnected && node.data.includes(text) && node.parentElement.closest(root)
			);
		return {
			present: () => held().length > 0,
			visible: () => held().some((node) => onScreen(node, text)),
			stop: () => observer.disconnect()
		};
	}

	/** A `{root, text}` or `{condition}` target; a condition is rechecked only after DOM changes. */
	function watch(target) {
		if (target.text) return textWatch(target.root, target.text);
		let changed = true;
		const observer = new MutationObserver(() => (changed = true));
		observer.observe(document, {
			subtree: true,
			childList: true,
			attributes: true,
			characterData: true
		});
		const visible = () => {
			if (!changed) return false;
			changed = false;
			return !!target.condition();
		};
		return { visible, stop: () => observer.disconnect() };
	}

	function holds(target) {
		const watched = watch(target);
		const result = watched.visible();
		watched.stop();
		return result;
	}

	/** Time from the next trusted click or key press until the target is seen and painted. */
	function arm(name, target) {
		const pending = (armed[name] = { start: null });
		const watched = watch(target);
		pending.done = new Promise((resolve) => {
			const poll = () => {
				if (armed[name] !== pending) return watched.stop();
				if (pending.start === null || !watched.visible()) return requestAnimationFrame(poll);
				watched.stop();
				afterPaint(() =>
					resolve({
						ms: performance.now() - pending.start,
						start: performance.timeOrigin + pending.start
					})
				);
			};
			poll();
		});
	}

	/** Resolves once `text` is anywhere under `root`, without the harness polling the page. */
	function untilText(root, text) {
		const watched = textWatch(root, text);
		return new Promise((resolve) => {
			const poll = () => {
				if (!watched.present()) return requestAnimationFrame(poll);
				watched.stop();
				resolve(true);
			};
			poll();
		});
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

	const updates = {};

	/** Gaps between the changes of text under `root`, which is how a stream reaches the learner. */
	function startUpdates(name, root) {
		const run = { gaps: [], last: null };
		run.observer = new MutationObserver((list) => {
			const changed = list.some((change) => {
				const node = change.target;
				const element = node.nodeType === Node.TEXT_NODE ? node.parentElement : node;
				if (!element?.closest(root) || element.closest('[data-testid="dispatch-card"]'))
					return false;
				return change.type === 'characterData' || change.addedNodes.length > 0;
			});
			if (!changed) return;
			const now = performance.now();
			if (run.last !== null) run.gaps.push(now - run.last);
			run.last = now;
		});
		run.observer.observe(document, { subtree: true, childList: true, characterData: true });
		updates[name] = run;
	}

	function stopUpdates(name) {
		updates[name].observer.disconnect();
		return updates[name].gaps;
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

	window.__bench = {
		events,
		longTasks,
		armed,
		arm,
		holds,
		untilText,
		startFrames,
		stopFrames,
		startUpdates,
		stopUpdates,
		find,
		point
	};
})();
