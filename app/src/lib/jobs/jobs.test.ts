import { expect, test } from 'vitest';
import {
	demoFrameMounted,
	demoLoadMargin,
	demoSrcDoc,
	isDemoEscape,
	embedLearnerImage,
	formatElapsed,
	INITIAL_DEMO_BRIDGE_STATE,
	jobCostLabel,
	reduceDemoBridgeState,
	resetDemoFrameError,
	svgSize,
	svgDataUri,
	totalCostLabel
} from './jobs.js';
import type { JobRecord } from '#lib/api/client.js';

test('unpriced_job_cost_uses_the_subscription_label_and_total_deduplicates', () => {
	const chatgpt = { usage: { account_kind: 'chatgpt' } } as JobRecord;
	const claude = { usage: { account_kind: 'claude_code' } } as JobRecord;
	const codex = { usage: { account_kind: 'codex' } } as JobRecord;
	expect(jobCostLabel(chatgpt)).toBe('ChatGPT');
	expect(jobCostLabel(codex)).toBe('Codex');
	expect(totalCostLabel([chatgpt, codex])).toBe('ChatGPT + Codex');
	expect(jobCostLabel(claude)).toBe('—');
	expect(totalCostLabel([chatgpt, chatgpt, claude])).toBe('ChatGPT');
	expect(totalCostLabel([claude])).toBe('—');
	expect(formatElapsed(4320)).toBe('1h 12m');
});

test('demo_bridge_bounds_height_and_reports_errors', () => {
	const state = INITIAL_DEMO_BRIDGE_STATE;
	expect(reduceDemoBridgeState(state, { type: 'demo-resize', height: NaN })).toBe(state);
	expect(reduceDemoBridgeState(state, { type: 'demo-resize', height: 5000 }).height).toBe(2400);
	expect(reduceDemoBridgeState(state, { type: 'demo-error', message: 'Oops' }).error).toBe('Oops');
	expect(demoSrcDoc('<body>demo</body>')).toContain('postMessage');
	expect(demoSrcDoc('<body>demo</body>')).toMatch(/<script>[\s\S]*<\/script><\/body>$/);
	expect(demoSrcDoc('<body>demo</body>')).toContain('"demo-escape"');
	expect(isDemoEscape({ type: 'demo-escape' })).toBe(true);
	expect(isDemoEscape({ type: 'demo-resize' })).toBe(false);
	expect(isDemoEscape('demo-escape')).toBe(false);
});

test('demo_frame_mounts_near_the_viewport_and_never_unloads_while_zoomed', () => {
	expect(demoFrameMounted(true, false)).toBe(true);
	expect(demoFrameMounted(false, false)).toBe(false);
	expect(demoFrameMounted(false, true)).toBe(true);
});

test('demo_load_margin_is_twice_the_viewport_height_and_a_frame_error_ends_with_the_frame', () => {
	expect(demoLoadMargin(600)).toBe('1200px 0px');
	const state = { height: 300, error: 'Oops' };
	expect(resetDemoFrameError(state)).toEqual({ height: 300, error: null });
	expect(resetDemoFrameError(INITIAL_DEMO_BRIDGE_STATE)).toBe(INITIAL_DEMO_BRIDGE_STATE);
});

test('annotation_embeds_only_the_image_placeholder_and_svg_is_an_image', () => {
	const svg = '<svg width="10"><image href="learner-image"/><text>learner-image</text></svg>';
	const embedded = embedLearnerImage(svg, 'data:image/png;base64,AAA');
	expect(embedded).toContain('href="data:image/png;base64,AAA"');
	expect(embedded).toContain('<text>learner-image</text>');
	expect(decodeURIComponent(svgDataUri(embedded))).toContain('xmlns="http://www.w3.org/2000/svg"');
});

test('svg_size_reads_pixel_size_or_else_the_view_box', () => {
	expect(svgSize('<svg width="400" height="300px" viewBox="0 0 8 6">')).toEqual({
		width: 400,
		height: 300
	});
	expect(svgSize('<svg viewBox="0 0 800 450" stroke-width="2">')).toEqual({
		width: 800,
		height: 450
	});
	expect(svgSize('<svg width="100%">')).toBeNull();
});
