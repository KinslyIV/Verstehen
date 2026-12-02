/** Teaching and Code sessions are extracted into the graph; Practice and Chat sessions are not. */
export function extractsToGraph(kind: string | null | undefined): boolean {
	return kind === 'teach' || kind === 'code';
}
