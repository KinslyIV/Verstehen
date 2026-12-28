import {
	ApiError,
	getImage,
	readPastedImage,
	uploadImage,
	type UserImage
} from '#lib/api/client.js';
import { clientMode } from '#lib/api/connection.js';

export const MAX_USER_IMAGES = 5;
export const MAX_IMAGE_BYTES = 25 * 1024 * 1024;
export const TEXT_ONLY_NOTICE = 'Current model does not accept images';
const IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/gif', 'image/webp', 'image/bmp'];
const IMAGE_EXTENSION = /\.(png|jpe?g|gif|webp|bmp)$/i;

export interface PendingImage {
	id: string;
	name: string;
	/** Local preview of the picked file; absent for an image restored from a stashed message. */
	previewUrl?: string;
	status: 'uploading' | 'ready' | 'failed';
	image?: UserImage;
	error?: string;
	controller?: AbortController;
}

/** An image the server already stores, ready to send. */
export type ReadyImage = PendingImage & { image: UserImage };

const looksLikeImage = (file: File) =>
	file.type.startsWith('image/') || IMAGE_EXTENSION.test(file.name);
const isSupported = (file: File) =>
	IMAGE_TYPES.includes(file.type) || (file.type === '' && IMAGE_EXTENSION.test(file.name));

/** The files of a paste or drop that look like images; empty for plain text or other data. */
function imageFilesOf(transfer: DataTransfer | null): File[] {
	if (!transfer || transfer.getData('text/plain')) return [];
	return [...transfer.files].filter(looksLikeImage);
}

/** One pasted line as an absolute path: a plain or quoted path, or a `file://` URI. */
function pastedPath(line: string): string | null {
	const unquoted = line.replace(/^(['"])(.*)\1$/, '$2');
	if (unquoted.startsWith('file://')) {
		try {
			return decodeURIComponent(new URL(unquoted).pathname);
		} catch {
			return null;
		}
	}
	return unquoted.startsWith('/') ? unquoted : null;
}

/** The image paths of a paste that is nothing but image paths, one per line; else empty. */
export function pastedImagePaths(text: string): string[] {
	const lines = text
		.split(/\r?\n/)
		.map((line) => line.trim())
		.filter(Boolean);
	const paths = lines.map(pastedPath);
	return paths.length && paths.every((path) => path !== null && IMAGE_EXTENSION.test(path))
		? (paths as string[])
		: [];
}

/** Reads pasted laptop paths into files; a path that cannot be read is reported, not inserted. */
async function attachPastedPaths(
	paths: string[],
	attach: (files: File[]) => void,
	refuse: (message: string) => void
): Promise<void> {
	const results = await Promise.allSettled(paths.map((path) => readPastedImage(path)));
	const files: File[] = [];
	const refusals: string[] = [];
	results.forEach((result, index) => {
		const name = paths[index].split('/').pop() ?? paths[index];
		if (result.status === 'fulfilled')
			files.push(new File([result.value], name, { type: result.value.type }));
		else
			refusals.push(
				`${name}: ${result.reason instanceof Error ? result.reason.message : result.reason}`
			);
	});
	if (files.length) attach(files);
	if (refusals.length) refuse(refusals.join(' '));
}

/** True when a paste carries images or image paths, which the input group attaches instead. */
export function pasteIsImages(transfer: DataTransfer | null): boolean {
	if (imageFilesOf(transfer).length) return true;
	if (clientMode() === 'remote') return false;
	return pastedImagePaths(transfer?.getData('text/plain') ?? '').length > 0;
}

/** Attaches a paste's images, or on the laptop the files a paste of image paths names. */
export function pasteImages(
	event: ClipboardEvent,
	attach: (files: File[]) => void,
	refuse: (message: string) => void
): void {
	const files = imageFilesOf(event.clipboardData);
	if (files.length) {
		event.preventDefault();
		attach(files);
		return;
	}
	if (clientMode() === 'remote') return;
	const paths = pastedImagePaths(event.clipboardData?.getData('text/plain') ?? '');
	if (!paths.length) return;
	event.preventDefault();
	void attachPastedPaths(paths, attach, refuse);
}

export function dragOverFiles(event: DragEvent): void {
	if (event.dataTransfer?.types.includes('Files')) event.preventDefault();
}

/** Attaches every dropped file, so one that is not an image gets a notice instead of opening. */
export function dropFiles(event: DragEvent, attach: (files: File[]) => void): void {
	if (!event.dataTransfer?.types.includes('Files')) return;
	event.preventDefault();
	attach([...event.dataTransfer.files]);
}

const storedImage = (image: UserImage): ReadyImage => ({
	id: crypto.randomUUID(),
	name: 'Attached image',
	status: 'ready',
	image
});

/** Images attached to the message being written: each uploads at once and can be removed. */
export class ComposerImages {
	items = $state<PendingImage[]>([]);
	notice = $state<string | null>(null);
	/** Taken images still being sent: they keep their slots, since a failed send restores them. */
	private inFlight = $state.raw<ReadyImage[]>([]);
	uploaded = $derived(this.items.flatMap((item) => (item.image ? [item.image] : [])));
	/** Every stored image not known to be delivered: those being sent, then those attached. */
	undelivered = $derived([...this.inFlight.map((item) => item.image), ...this.uploaded]);
	uploading = $derived(this.items.some((item) => item.status === 'uploading'));
	failed = $derived(this.items.some((item) => item.status === 'failed'));
	/** How many images must go before sending; restored images can exceed the limit. */
	excess = $derived(Math.max(0, this.items.length - MAX_USER_IMAGES));
	blocked = $derived(this.uploading || this.failed || this.excess > 0);

	/** Starts uploading the valid files; a refused file or a full message sets `notice`. */
	add(files: File[], acceptsImages = true): void {
		this.notice = null;
		if (!acceptsImages) {
			this.notice = TEXT_ONLY_NOTICE;
			return;
		}
		for (const file of files) {
			const name = file.name || 'That file';
			if (!isSupported(file)) this.notice = `${name} is not a PNG, JPEG, GIF, WebP or BMP image.`;
			else if (file.size > MAX_IMAGE_BYTES) this.notice = `${name} is larger than 25 MB.`;
			else if (this.items.length + this.inFlight.length >= MAX_USER_IMAGES) {
				this.notice = `At most ${MAX_USER_IMAGES} images per message.`;
				return;
			} else this.upload(file);
		}
	}

	/** Adds images the server already stores, such as those of a stashed opening message. */
	addUploaded(images: UserImage[]): void {
		this.items.push(...images.map(storedImage));
	}

	/** Restores persisted draft images, checking availability before allowing send. */
	addRestored(images: UserImage[]): void {
		for (const image of images) {
			const controller = new AbortController();
			this.items.push({
				id: crypto.randomUUID(),
				name: 'Attached image',
				status: 'uploading',
				image,
				controller
			});
			const live = this.items.at(-1)!;
			getImage(image.sha256, image.extension, controller.signal).then(
				(blob) => {
					if (controller.signal.aborted) return;
					live.status = 'ready';
					live.previewUrl = URL.createObjectURL(blob);
				},
				(error) => {
					if (controller.signal.aborted) return;
					if (error instanceof ApiError && error.status === 404) {
						live.status = 'failed';
						live.image = undefined;
						live.error = 'Image expired and is no longer available.';
					} else {
						live.status = 'ready';
					}
				}
			);
		}
	}

	/** Puts stored images before those attached since, even past the limit. */
	putFirst(images: UserImage[]): void {
		this.items = [...images.map(storedImage), ...this.items];
	}

	/** Moves another field's images here, even past the limit; their uploads keep running. */
	takeOver(other: ComposerImages): void {
		this.items.push(...other.items);
		other.items = [];
	}

	/** Drops what is attached and holds only these images, which the server already stores. */
	replaceWith(images: UserImage[]): void {
		for (const item of this.items) this.discard(item);
		this.items = [];
		this.notice = null;
		this.addUploaded(images);
	}

	remove(id: string): void {
		const item = this.items.find((candidate) => candidate.id === id);
		if (item) this.discard(item);
		this.items = this.items.filter((candidate) => candidate.id !== id);
		this.notice = null;
	}

	/** Detaches the uploaded images for sending; `release` them once accepted, else `restore` them. */
	take(): ReadyImage[] {
		const ready = this.items.filter((item): item is ReadyImage => item.image !== undefined);
		this.items = this.items.filter((item) => item.image === undefined);
		this.inFlight = [...this.inFlight, ...ready];
		return ready;
	}

	restore(taken: ReadyImage[]): void {
		this.inFlight = this.inFlight.filter((item) => !taken.includes(item));
		this.items = [...taken, ...this.items];
	}

	release(taken: ReadyImage[]): void {
		this.inFlight = this.inFlight.filter((item) => !taken.includes(item));
		for (const item of taken) this.discard(item);
	}

	clear(): void {
		for (const item of this.items) this.discard(item);
		this.items = [];
		this.inFlight = [];
		this.notice = null;
	}

	private discard(item: PendingImage): void {
		item.controller?.abort();
		if (item.previewUrl) URL.revokeObjectURL(item.previewUrl);
	}

	private upload(file: File): void {
		const controller = new AbortController();
		this.items.push({
			id: crypto.randomUUID(),
			name: file.name || 'Pasted image',
			previewUrl: URL.createObjectURL(file),
			status: 'uploading',
			controller
		});
		const item = this.items.at(-1)!;
		const settle = (change: Partial<PendingImage>) => {
			if (!controller.signal.aborted) Object.assign(item, change);
		};
		uploadImage(file, controller.signal).then(
			(image) => settle({ status: 'ready', image }),
			(error) =>
				settle({
					status: 'failed',
					error: error instanceof Error ? error.message : 'The image could not be uploaded.'
				})
		);
	}
}
