import { getImage } from '#lib/api/client.js';
import { readDataUrl } from '#lib/utils.js';

/** The learner photo a figure annotates, as a data URI (the store keeps PNG or JPEG). */
export async function loadSnapshot(sha256: string, signal: AbortSignal): Promise<string> {
	try {
		return await readDataUrl(await getImage(sha256, 'png', signal));
	} catch (error) {
		if (signal.aborted) throw error;
		return readDataUrl(await getImage(sha256, 'jpeg', signal));
	}
}
