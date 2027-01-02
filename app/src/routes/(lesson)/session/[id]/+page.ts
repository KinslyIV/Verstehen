import { preloadSession } from '#lib/session/preload.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ params }) => ({
	initial: await preloadSession(params.id)
});
