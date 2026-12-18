import type { DrawingPadItem, DrawingPadSender } from './types.js';

/** The way to the learner's tablet, open while the Drawing Pad plugin runs.
 * Kept apart from the plugin host, whose Markdown widget renders the figures that use it.
 */
export class DrawingPadLink {
	private sender = $state.raw<DrawingPadSender>();
	readonly available = $derived(this.sender !== undefined);

	/** Returns a callback that closes the link, unless another sender replaced this one. */
	register(sender: DrawingPadSender): () => void {
		this.sender = sender;
		return () => {
			if (this.sender === sender) this.sender = undefined;
		};
	}

	/** Resolves to how many open pads received the item. */
	async send(item: DrawingPadItem): Promise<number> {
		if (!this.sender) throw new Error('Drawing Pad is turned off.');
		return (await this.sender(item)).clients;
	}
}

export const drawingPad = new DrawingPadLink();
