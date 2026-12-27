import { execFile } from 'node:child_process';
import { mkdir, mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import { promisify } from 'node:util';
import type { APIRequestContext, Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { dispatchEntries, seedTeaching } from '../jobs';
import { sendLessonMessage } from '../teaching';

const runFile = promisify(execFile);

const laptopChanges = `
import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from verstehen.store.database import open_database
from verstehen.store.jobs import JobDelivery, JobPatch, JobsStore, log_job
from verstehen.store.migrate import migrate
from verstehen.store.sessions import Session, insert_session
from verstehen.store.sync import SyncStore

async def main():
    directory, session_id, job_kind = sys.argv[1:]
    async with open_database(Path(directory) / "verstehen.db") as database:
        await migrate(database)
        async with database.transaction() as connection:
            await insert_session(connection, Session(id=session_id, title="Slope"))
        jobs = JobsStore(database)
        if job_kind == "demo":
            job = await jobs.create(session_id, "demo", "slope-demo", {"title": "Slope", "brief": "Move a point"})
            await jobs.update_running(job.id, JobPatch(
                status="done", activity="finished",
                result={"title": "Move the point", "html": """<button onclick="this.textContent='Moved'">Move point</button>"""},
                delivery=JobDelivery(kind="result", status="pending"),
            ), worker=job)
        else:
            job = await jobs.create(session_id, "pdf", "slope-pdf", {"path": "/missing/slope.pdf", "question": "What is slope?"})
            async with database.transaction() as connection:
                await connection.execute(
                    "UPDATE jobs SET updated_at = ?, revision = revision + 1 WHERE id = ?",
                    ((datetime.now(UTC) - timedelta(seconds=61)).isoformat(), job.id),
                )
                await log_job(connection, job.id)
        sync = SyncStore(database)
        print(json.dumps({
            "schema_version": await sync.schema_version(),
            "device_id": await sync.device_id(),
            "changes": [change.model_dump(mode="json") for change in await sync.list_pending_push()],
        }))

asyncio.run(main())
`;

test.use({
	client: 'remote',
	script: 'verify/scripts/job-cross-device-answer.json',
	viewport: { width: 360, height: 780 },
	isMobile: true,
	hasTouch: true,
	expectedStatuses: [422]
});

async function pairPhone(page: Page, admin: APIRequestContext, baseURL: string) {
	const pairing = await admin.post('/api/auth/pairing-code');
	expect(pairing.ok()).toBe(true);
	const { code } = await pairing.json();
	await page.goto('/');
	await page.getByLabel('Server address').fill(new URL(baseURL).host);
	await page.getByLabel('Pairing code').fill(code);
	await page.getByRole('button', { name: 'Pair', exact: true }).tap();
	await expect(page.getByRole('heading', { name: 'New session' })).toBeVisible();
}

async function pushLaptopJob(admin: APIRequestContext, id: string, kind: 'demo' | 'pdf') {
	const laptop = await mkdtemp(resolve(tmpdir(), 'verstehen-verify-laptop-'));
	try {
		const { stdout } = await runFile(
			resolve('../backend/.venv/bin/python'),
			['-c', laptopChanges, laptop, id, kind],
			{ env: { ...process.env, VERSTEHEN_DATA_DIR: laptop } }
		);
		const pulled = await (
			await admin.get('/api/sync/pull', {
				params: { schema_version: JSON.parse(stdout).schema_version }
			})
		).json();
		const pushed = await admin.post('/api/sync/push', {
			data: { ...JSON.parse(stdout), pulled_seq: pulled.latest_seq }
		});
		expect(pushed.ok()).toBe(true);
		expect((await pushed.json()).accepted).toBe(3);
		return JSON.parse(stdout).device_id as string;
	} finally {
		await rm(laptop, { recursive: true, force: true });
	}
}

test('the phone answers with a synced demo after the laptop closes', async ({
	page,
	playwright,
	baseURL,
	serverAdmin,
	dataDirectory,
	appendEntries
}, info) => {
	const admin = await playwright.request.newContext({
		baseURL,
		extraHTTPHeaders: { authorization: `Bearer ${serverAdmin.token}` }
	});
	try {
		const id = await seedTeaching(admin, appendEntries, 'Slope across devices');
		await appendEntries(id, [
			...dispatchEntries('demo', 'slope-demo', { title: 'Slope', brief: 'Move a point' }),
			{
				kind: 'assistant',
				stop_reason: 'stop',
				parts: [{ type: 'text', text: 'While it builds, imagine two points on a line.' }]
			}
		]);
		await pairPhone(page, admin, baseURL!);
		await page.goto(`/session/${id}`);
		await sendLessonMessage(page, 'Check my understanding of slope.');
		const dock = page.getByTestId('question-dock');
		await expect(dock).toBeVisible();

		const laptopId = await pushLaptopJob(admin, id, 'demo');

		await page.getByRole('button', { name: 'Jobs', exact: true }).tap();
		await expect(page.getByTestId('phone-tab-screen')).toBeVisible();
		await expect(page.getByTestId('job-row')).toContainText('Finished');
		await page.screenshot({
			path: info.outputPath('pending-demo-in-jobs.png'),
			animations: 'disabled'
		});
		await expect(page.getByTestId('job-row')).toContainText('Waiting for your answer');
		await page.getByRole('button', { name: 'Preview result' }).tap();
		const preview = page.getByRole('dialog', { name: 'Job result preview' });
		await expect(preview).toBeVisible();
		const previewButton = preview
			.frameLocator('[data-testid="demo-iframe"]')
			.getByRole('button', { name: 'Move point' });
		await previewButton.tap();
		await expect(
			preview.frameLocator('[data-testid="demo-iframe"]').getByText('Moved')
		).toBeVisible();
		const bounds = await preview.boundingBox();
		expect(bounds?.width).toBe(360);
		expect(bounds?.height).toBe(780);
		await page.screenshot({
			path: info.outputPath('phone-demo-preview.png'),
			animations: 'disabled'
		});
		await preview.getByRole('button', { name: 'Close preview' }).tap();
		await page.getByTestId('phone-lesson').tap();
		await expect(dock).toBeVisible();
		await expect(page.getByTestId('demo-card')).toHaveCount(0);
		const option = dock.getByRole('radio', { name: 'A. Horizontal line Slope zero', exact: true });
		await option.tap();
		await expect(option).toHaveAttribute('aria-checked', 'true');
		await dock.getByRole('button', { name: 'Submit answer' }).tap();
		await expect(page.getByTestId('answered-card')).toBeVisible();
		await expect(
			page.getByText('Start with the horizontal line. Try moving the point in the demo.')
		).toBeVisible();
		const demo = page.getByTestId('demo-card');
		await expect(demo).toHaveCount(1);
		await demo.scrollIntoViewIfNeeded();
		const button = demo.frameLocator('[data-testid="demo-iframe"]').getByRole('button', {
			name: 'Move point'
		});
		await button.tap();
		await expect(demo.frameLocator('[data-testid="demo-iframe"]').getByText('Moved')).toBeVisible();
		await page.screenshot({ path: info.outputPath('delivered-demo.png'), animations: 'disabled' });
		await page.reload();
		await expect(page.getByTestId('demo-card')).toHaveCount(1);
		const serverRoot = resolve(dataDirectory, 'course-material');
		await mkdir(serverRoot);
		await page.goto('/settings?section=connection');
		const mappings = page.getByRole('region', { name: 'Mapped folders' });
		await expect(mappings.getByText('No mapped folders.')).toBeVisible();
		const mapping = await admin.post('/api/file-mappings', {
			params: { laptop_id: laptopId },
			data: { laptop_root: '/home/learner/course-material', server_root: serverRoot }
		});
		expect(mapping.ok()).toBe(true);
		await expect(mappings.getByText('/home/learner/course-material')).toBeVisible();
		await expect(mappings.getByRole('button')).toHaveCount(0);
		await page.screenshot({ path: info.outputPath('phone-mappings.png'), animations: 'disabled' });
	} finally {
		await admin.dispose();
	}
});

test('a focused lesson can wake behind its phone Jobs panel', async ({
	page,
	playwright,
	baseURL,
	serverAdmin,
	appendEntries
}, info) => {
	const admin = await playwright.request.newContext({
		baseURL,
		extraHTTPHeaders: { authorization: `Bearer ${serverAdmin.token}` }
	});
	try {
		const id = await seedTeaching(admin, appendEntries, 'Jobs panel focus');
		await appendEntries(id, [
			...dispatchEntries('demo', 'slope-demo', { title: 'Slope', brief: 'Move a point' }),
			{
				kind: 'assistant',
				stop_reason: 'stop',
				parts: [{ type: 'text', text: 'While it builds, imagine two points on a line.' }]
			}
		]);
		await pairPhone(page, admin, baseURL!);
		await page.goto(`/session/${id}`);
		await page.getByRole('button', { name: 'Jobs', exact: true }).tap();
		const panel = page.getByTestId('phone-tab-screen');
		await expect(panel).toBeVisible();
		await pushLaptopJob(admin, id, 'demo');
		await expect(page.getByTestId('job-row')).toContainText('Finished');
		await expect
			.poll(async () => {
				const { entries } = await (await admin.get(`/api/sessions/${id}`)).json();
				return entries.filter(
					(entry: { marker_type?: string }) => entry.marker_type === 'subagent-steer'
				).length;
			})
			.toBe(1);
		await expect(panel).toBeVisible();
		await page.screenshot({
			path: info.outputPath('focused-jobs-panel.png'),
			animations: 'disabled'
		});
		await page.getByTestId('phone-lesson').tap();
		await expect(page.getByTestId('demo-card')).toHaveCount(1);
		await expect(page.getByTestId('question-dock')).toBeVisible();
	} finally {
		await admin.dispose();
	}
});

test('the phone restarts a stalled PDF job with an uploaded source', async ({
	page,
	playwright,
	baseURL,
	serverAdmin,
	dataDirectory,
	appendEntries
}, info) => {
	const admin = await playwright.request.newContext({
		baseURL,
		extraHTTPHeaders: { authorization: `Bearer ${serverAdmin.token}` }
	});
	try {
		const id = await seedTeaching(admin, appendEntries, 'PDF recovery');
		await appendEntries(
			id,
			dispatchEntries('pdf', 'slope-pdf', {
				path: '/missing/slope.pdf',
				question: 'What is slope?'
			})
		);
		await pushLaptopJob(admin, id, 'pdf');
		await pairPhone(page, admin, baseURL!);
		await page.goto(`/session/${id}`);
		await page.getByRole('button', { name: 'Jobs', exact: true }).tap();
		const row = page.getByTestId('job-row');
		await expect(row).toContainText('Owner offline');
		await row.getByRole('button', { name: 'Restart here' }).tap();
		const dialog = page.getByRole('dialog', { name: 'Restart background job' });
		await dialog.getByRole('button', { name: 'Restart', exact: true }).tap();
		await expect(dialog.getByRole('alert')).toContainText('Choose a readable replacement');
		await expect(dialog.getByLabel('File path on the server')).toBeVisible();
		await expect(dialog.getByLabel('Or upload a file for this job')).toBeAttached();
		await dialog.getByLabel('Search guidance').fill('Slope notes');
		await dialog.getByRole('button', { name: 'Ask agent to search' }).tap();
		await expect(dialog.getByRole('button', { name: 'Confirm search' })).toBeVisible();
		await page.screenshot({
			path: info.outputPath('phone-missing-source.png'),
			animations: 'disabled'
		});
		await dialog.getByRole('button', { name: 'Cancel search' }).tap();
		const pdf = resolve(dataDirectory, 'slope.pdf');
		await runFile(
			resolve('../backend/.venv/bin/python'),
			[
				'-c',
				'import sys, pymupdf; doc = pymupdf.open(); doc.new_page().insert_text((72, 72), "A horizontal line has slope zero."); doc.save(sys.argv[1])',
				pdf
			],
			{ env: { ...process.env, VERSTEHEN_DATA_DIR: dataDirectory } }
		);
		await dialog.getByLabel('Or upload a file for this job').setInputFiles(pdf);
		await page.screenshot({
			path: info.outputPath('phone-replacement-upload.png'),
			animations: 'disabled'
		});
		await dialog.getByRole('button', { name: 'Restart', exact: true }).tap();
		await expect(dialog).toBeHidden();
		await expect(row).toContainText('Finished');
		await expect(row).toContainText('Server');
		await row.getByRole('button', { name: 'Preview result' }).tap();
		await expect(page.getByRole('dialog', { name: 'Job result preview' })).toContainText(
			'A horizontal line has slope zero'
		);
	} finally {
		await admin.dispose();
	}
});
