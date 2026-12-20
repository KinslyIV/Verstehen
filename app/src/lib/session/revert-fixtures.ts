import type { RewindPreview } from '#lib/api/client.js';

export const rewindPreview = (changes: Partial<RewindPreview> = {}): RewindPreview => ({
	version: 'v',
	messages: 0,
	questions: 0,
	side_threads: 0,
	side_messages: 0,
	jobs: 0,
	queued: 0,
	stops_reply: false,
	unextracted_count: 0,
	...changes
});
