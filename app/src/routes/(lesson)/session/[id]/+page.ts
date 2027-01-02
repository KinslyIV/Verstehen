import { getSession } from '#lib/api/client.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ params }) => {
	try {
		return { initial: await getSession(params.id) };
	} catch {
		return { initial: undefined };
	}
};
