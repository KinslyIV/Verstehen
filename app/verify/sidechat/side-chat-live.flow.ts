import { test, expect } from '../fixtures';
import { installFakeLive, liveProbe, setProbe } from '../side-chat-live';
import { openSideChatTab, sideThread, startTaughtLesson } from '../side-chat';

test.use({ script: 'verify/scripts/side-chat-live.json' });

test('side-chat-live', async ({ page, request }, testInfo) => {
	const sessionId = () => page.url().split('/').pop();
	let hungUp = false;
	let reloadsAfterHangUp = 0;
	// The backend saves the finalized transcript; the fake socket stands in for it.
	await page.route('**/api/sessions/*/side-chats', async (route) => {
		const response = await route.fetch();
		if (!hungUp || route.request().method() !== 'GET') return route.fulfill({ response });
		reloadsAfterHangUp++;
		const { side_segments } = await (await request.get(`/api/sessions/${sessionId()}`)).json();
		const segment = side_segments.current as string;
		const exchange = (id: string, role: string, text: string) => ({
			id,
			role,
			text,
			model: 'codex-live',
			stopped: false,
			pending: false
		});
		await route.fulfill({
			response,
			json: {
				threads: [
					{
						id: 'side_live',
						anchor: { entry_id: segment, block_text: '' },
						share_with_tutor: true,
						messages: [
							exchange('live-q', 'user', 'What is a tangent?'),
							exchange(
								'live-a',
								'assistant',
								'A tangent matches the slope of the curve at that point.'
							),
							exchange('live-follow-up', 'user', 'Let me sketch that first.')
						]
					}
				],
				answering: {}
			}
		});
	});
	await installFakeLive(page);
	await startTaughtLesson(page, 'A derivative describes how quickly');
	await openSideChatTab(page);
	const thread = sideThread(page);
	const live = thread.getByTestId('side-live');

	// Before a call: the button and what Live costs and saves.
	await expect(thread.getByTestId('side-live-hint')).toContainText('Codex limit');
	await expect(thread.getByTestId('side-live-hint')).toContainText("each step's side chat");
	await page.screenshot({ path: testInfo.outputPath('live-idle.png') });

	// A call: one send-and-receive audio track, the oai-events channel, captions, mute.
	await page.keyboard.press('Control+Shift+L');
	await expect(live).toBeVisible();
	await expect(thread.getByTestId('side-live-status')).toHaveText('Listening');
	await expect(thread.getByTestId('side-share-toggle')).toBeEnabled();
	await expect(page.getByTestId('lesson-live-status')).toHaveText('Live');
	const caption = thread.getByTestId('side-live-caption');
	await expect(caption).toHaveCount(2);
	await expect(caption.first()).toHaveText('You: What is a tangent?');
	await expect(caption.last()).toContainText('Helper: A tangent matches');
	await thread.getByRole('button', { name: 'Mute microphone' }).click();
	await expect(thread.getByTestId('side-live-status')).toHaveText('Muted');
	await page.screenshot({ path: testInfo.outputPath('live-muted-captions.png') });
	let probe = await liveProbe(page);
	expect(probe.constraints).toEqual({
		audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
	});
	expect(probe.transceiver).toEqual({ kind: 'audio', direction: 'sendrecv' });
	expect(probe.channel).toBe('oai-events');
	expect(probe.socketUrl).toMatch(/\/api\/sessions\/[^/]+\/live$/);
	expect(probe.sent[0]).toMatchObject({
		type: 'offer',
		sdp: 'v=0 fake-offer',
		segmentId: expect.any(String),
		shareWithTutor: true
	});
	expect(probe.remoteAnswer).toBe('v=0 fake-answer');
	expect(probe.micEnabled).toBe(false);

	// Closing the panel and advancing the lesson preserve the same muted call.
	await page.keyboard.press('Control+j');
	await expect(thread).toBeHidden();
	await expect(page.getByTestId('lesson-live-status')).toHaveText('Live muted');
	const next = await request.post(`/api/sessions/${sessionId()}/input`, {
		data: { type: 'text', text: 'Keep going' }
	});
	expect(next.ok()).toBe(true);
	await expect(page.getByText('The tangent line is a local approximation.')).toBeVisible();
	await expect(page.getByTestId('lesson-live-status')).toHaveText('Live muted');
	expect((await liveProbe(page)).sent).toHaveLength(1);
	await page.screenshot({ path: testInfo.outputPath('live-next-step.png') });
	await page.keyboard.press('Control+j');
	await expect(thread.getByTestId('side-live-status')).toHaveText('Muted');

	// Hang up: media stops at once, the stop message goes out, and the saved chat reloads.
	hungUp = true;
	await page.keyboard.press('Control+Shift+L');
	await expect(live).toHaveCount(0);
	expect((await liveProbe(page)).sent.at(-1)).toEqual({ type: 'stop' });
	probe = await liveProbe(page);
	expect([probe.micStopped, probe.peerClosed, probe.socketClosed]).toEqual([true, true, true]);
	expect(reloadsAfterHangUp).toBeGreaterThan(0);
	await expect(thread.getByTestId('side-learner-message').first()).toContainText(
		'What is a tangent?'
	);
	await expect(thread.getByTestId('side-learner-message').last()).toContainText(
		'Let me sketch that first.'
	);
	await expect(thread.getByRole('button', { name: 'Retry answer' })).toHaveCount(0);
	await expect(thread.getByTestId('side-helper-message')).toContainText(
		'A tangent matches the slope of the curve at that point.'
	);
	await expect(thread.getByTestId('side-share-toggle')).toBeEnabled();
	await page.screenshot({ path: testInfo.outputPath('live-saved.png') });

	// A failed start shows the server's message and leaves nothing running.
	await setProbe(page, { failNextWith: 'Sign in to Codex in Settings to use Live voice.' });
	await thread.getByTestId('side-live-start').click();
	await expect(thread.getByTestId('side-live-error')).toHaveText(
		'Sign in to Codex in Settings to use Live voice.'
	);
	await expect(live).toHaveCount(0);
	await page.screenshot({ path: testInfo.outputPath('live-error.png') });

	// Leaving the lesson ends a running call.
	await setProbe(page, { micStopped: false, peerClosed: false, socketClosed: false });
	await thread.getByTestId('side-live-start').click();
	await expect(thread.getByTestId('side-live-status')).toHaveText('Listening');
	await page.getByRole('link', { name: 'New session' }).click();
	await expect(page).toHaveURL(/\/session\/new|\/$/);
	probe = await liveProbe(page);
	expect([probe.micStopped, probe.peerClosed, probe.socketClosed]).toEqual([true, true, true]);
	expect(probe.sent.at(-1)).toEqual({ type: 'stop' });
});
