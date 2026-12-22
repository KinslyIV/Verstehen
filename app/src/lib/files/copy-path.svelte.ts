import { onDestroy } from 'svelte';

/** Transient feedback shared by the tree menu and the folder attachments dialog. */
export function pathClipboard() {
	let message = $state<'Copied' | 'Copy failed'>();
	let timer: ReturnType<typeof setTimeout>;
	onDestroy(() => clearTimeout(timer));

	return {
		get message() {
			return message;
		},
		async copy(path: string) {
			try {
				await navigator.clipboard.writeText(path);
				message = 'Copied';
			} catch {
				message = 'Copy failed';
			}
			clearTimeout(timer);
			timer = setTimeout(() => (message = undefined), 2000);
		}
	};
}
