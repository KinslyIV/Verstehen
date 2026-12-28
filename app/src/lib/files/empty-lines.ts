import type { Nodes, Parents } from 'mdast';

/** The `<br />` Crepe writes for an empty paragraph. */
export const isEmptyLine = (node: Nodes) => node.type === 'html' && node.value === '<br />';

/** Whether removing an empty line changes the note: it starts a list item or splits numbered lists. */
export function needsEmptyLine(line: Nodes, parent: Parents): boolean {
	const siblings: Nodes[] = parent.children;
	const index = siblings.indexOf(line);
	if (parent.type === 'listItem') return index === 0;
	const isNumbered = (node?: Nodes) => node?.type === 'list' && !!node.ordered;
	return isNumbered(siblings[index - 1]) && isNumbered(siblings[index + 1]);
}
