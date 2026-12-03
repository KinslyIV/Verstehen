import { uploadImage, type UserImage } from '#lib/api/client.js';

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

/** Attaches the images of a paste; leaves ordinary text pastes to the browser. */
export function pasteImages(event: ClipboardEvent, attach: (files: File[]) => void): void {
	const files = imageFilesOf(event.clipboardData);
	if (!files.length) return;
	event.preventDefault();
	attach(files);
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

/** Images attached to the message being written: each uploads at once and can be removed. */
export class ComposerImages {
	items = $state<PendingImage[]>([]);
	notice = $state<string | null>(null);
	/** Taken images still being sent: they keep their slots, since a failed send restores them. */
	private inFlight = $state(0);
	uploaded = $derived(this.items.flatMap((item) => (item.image ? [item.image] : [])));
	uploading = $derived(this.items.some((item) => item.status === 'uploading'));
	failed = $derived(this.items.some((item) => item.status === 'failed'));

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
			else if (this.items.length + this.inFlight >= MAX_USER_IMAGES) {
				this.notice = `At most ${MAX_USER_IMAGES} images per message.`;
				return;
			} else this.upload(file);
		}
	}

	/** Adds images the server already stores, such as those of a stashed opening message. */
	addUploaded(images: UserImage[]): void {
		this.items.push(
			...images.map((image) => ({
				id: crypto.randomUUID(),
				name: 'Attached image',
				status: 'ready' as const,
				image
			}))
		);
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
		this.inFlight += ready.length;
		return ready;
	}

	restore(taken: ReadyImage[]): void {
		this.inFlight = Math.max(0, this.inFlight - taken.length);
		this.items = [...taken, ...this.items];
	}

	release(taken: ReadyImage[]): void {
		this.inFlight = Math.max(0, this.inFlight - taken.length);
		for (const item of taken) this.discard(item);
	}

	clear(): void {
		for (const item of this.items) this.discard(item);
		this.items = [];
		this.inFlight = 0;
		this.notice = null;
	}

	private discard(item: PendingImage): void {
		item.controller?.abort();
		if (item.previewUrl) URL.revokeObjectURL(item.previewUrl);
	}

	private upload(file: File): void {
		const controller = new AbortController();
		const id = crypto.randomUUID();
		this.items.push({
			id,
			name: file.name || 'Pasted image',
			previewUrl: URL.createObjectURL(file),
			status: 'uploading',
			controller
		});
		const settle = (change: Partial<PendingImage>) => {
			const item = this.items.find((candidate) => candidate.id === id);
			if (item && !controller.signal.aborted) Object.assign(item, change);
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
