import type { Nodes, Parents } from 'mdast';

const isBreak = (node: Nodes) => node.type === 'html' && node.value === '<br />';

/** Whether a node is the `<br />` Crepe writes for an empty paragraph, not a break inside text. */
export function isEmptyLine(node: Nodes, parent: Parents): boolean {
	if (parent.type === 'tableCell') return parent.children.length === 1 && isBreak(node);
	if (!['root', 'blockquote', 'listItem'].includes(parent.type)) return false;
	const only = node.type === 'paragraph' && node.children.length === 1 ? node.children[0] : node;
	return isBreak(only);
}

/** Whether removing an empty line changes the note: it starts a list item or splits numbered lists. */
export function needsEmptyLine(line: Nodes, parent: Parents): boolean {
	const siblings: Nodes[] = parent.children;
	const index = siblings.indexOf(line);
	if (parent.type === 'listItem' && index === 0) return true;
	const hasText = (node: Nodes) => !isEmptyLine(node, parent);
	const isNumbered = (node?: Nodes) => node?.type === 'list' && !!node.ordered;
	return (
		isNumbered(siblings.slice(0, index).findLast(hasText)) &&
		isNumbered(siblings.slice(index + 1).find(hasText))
	);
}
