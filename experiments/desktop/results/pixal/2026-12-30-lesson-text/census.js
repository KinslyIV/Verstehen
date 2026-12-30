() => {
	const selectors = [
		['katex mathml', '.katex-mathml'],
		['katex html', '.katex-html'],
		['katex wrappers', '.katex, .katex-display'],
		['code block', '[data-testid="code-block"], pre, .code-block'],
		['table', 'table'],
		['question card', '[data-testid="answered-card"]'],
		['composer', '.ProseMirror, .milkdown, [data-testid="composer"]'],
		['side chat', '[data-testid="side-chat-panel"], [data-testid="side-thread"]'],
		['markdown prose', '.markdown'],
		['plan diagram', '[data-testid="plan-block"]'],
		['sidebar', '[data-slot="sidebar"], [data-sidebar="sidebar"]'],
		['thread other', '[data-testid="session-thread"], [data-testid="thread"]']
	];
	const counts = {};
	const walker = document.createTreeWalker(document, NodeFilter.SHOW_ALL);
	const bump = (key, node) => {
		const entry = (counts[key] ??= { nodes: 0, elements: 0, comments: 0, emptyText: 0 });
		entry.nodes++;
		if (node.nodeType === 1) entry.elements++;
		else if (node.nodeType === 8) entry.comments++;
		else if (node.nodeType === 3 && !node.data.length) entry.emptyText++;
	};
	while (walker.nextNode()) {
		const node = walker.currentNode;
		const element = node.nodeType === 1 ? node : node.parentElement;
		const found = element && selectors.find(([, selector]) => element.closest(selector));
		bump(found ? found[0] : 'other page', node);
	}
	return {
		counts,
		roots: Object.fromEntries(
			selectors.map(([key, selector]) => [key, document.querySelectorAll(selector).length])
		)
	};
};
