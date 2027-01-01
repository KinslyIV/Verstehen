const listeners = new WeakMap<HTMLElement, Set<() => void>>();

/** Lets content hear that the app is about to remove its element, while it is still on the page. */
export const beforeRemoval = {
	listen(element: HTMLElement, listener: () => void): () => void {
		let set = listeners.get(element);
		if (!set) listeners.set(element, (set = new Set()));
		set.add(listener);
		return () => set.delete(listener);
	},

	/** Tells every listener on `root` and inside it; one that throws does not stop the rest. */
	announce(root: HTMLElement): void {
		for (const element of [root, ...root.querySelectorAll<HTMLElement>('*')]) {
			for (const listener of [...(listeners.get(element) ?? [])]) {
				try {
					listener();
				} catch (error) {
					console.error('Removal listener failed', error);
				}
			}
		}
	}
};
