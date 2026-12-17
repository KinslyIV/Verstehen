# Plan: Drawing Pad Core Plugin

Approved 2026-12-17 on branch `t3/drawing-pad-plugin` (off `origin/dev`).
Verstehen-only feature (LearnHarness's `f2cb91b0` drawing pad is an in-app canvas, not a phone/tablet companion web server or plugin).

## Overview

A built-in desktop core plugin (`drawing-pad`, starting disabled like `mcp-servers`) that serves an offline Excalidraw canvas on the user's LAN so they can draw math or illustrations on a tablet/phone and attach the PNG directly to their open Verstehen session.

## Tasks

### 1. Host Plugin API: `ctx.app.attachSessionImages`
- **Files:**
  - `app/src/lib/plugins/types.ts` (`AttachImagesResult`, `PluginAppControls.attachSessionImages`)
  - `app/src/lib/plugins/context.ts` (forward `attachSessionImages` through `Navigation` / host)
  - `app/src/lib/plugins/host.svelte.ts` (register/unregister active session image attacher)
  - `app/src/lib/session/controller.svelte.ts` (`attachToActiveInput(files)` routing to `dockImagesFor(dockOwner)` when a Question Dock or Practice Dock is open, else `images` for the composer)
  - `app/src/lib/components/session-thread.svelte` (register active `SessionController` with `plugins` host while mounted)
- **Behavior:**
  - When a Question Dock or Practice Dock is open (`dockOwner`), attaches into that dock; otherwise attaches into the main composer.
  - Respects `acceptsImages`, max 5 images, and upload validation.
  - Returns `{ ok: true, target: 'composer' | 'question' | 'practice' }` or `{ ok: false, reason: string }`.

### 2. Core Plugin Backend (`backend/src/verstehen/core_plugins/drawing-pad/dist/backend/`)
- Register `drawing-pad` in `backend/src/verstehen/plugins/core.py`.
- Add pure-Python `segno` dependency to `backend/pyproject.toml` for QR SVG generation.
- `settings.py`: Pydantic `DrawingPadSettings` (`port: int = 0`, `host: str = ""`) saved atomically in `ctx.data_directory / "settings.json"`.
- `network.py`: detect local LAN IPv4 addresses (Wi-Fi/Ethernet/Tailscale) and render QR SVGs with `segno`.
- `server.py`: lightweight Starlette + `uvicorn.Server` bound to `0.0.0.0` on the configured/ephemeral port, started on `activate` and shut down cleanly on `ctx.cleanup`.
  - Token-protected HTML and API routes (`/?token=...`, `POST /api/send`, `GET /api/health`); public Excalidraw static assets served from `dist/pad/`.
  - `POST /api/send` validates PNG magic bytes and 25 MiB limit, stores bytes in memory briefly, emits `ctx.emit("drawing-received", { id, filename })`, awaits desktop ack (15 s timeout), and returns `{ ok, target }` or `{ ok: false, error }`.
- `__init__.py`: `activate(ctx)` exposing `status`, `rotate_token`, `get_settings`, `save_settings`, `get_drawing`, `ack_drawing`.

### 3. Tablet Excalidraw Web App (`app/drawing-pad/` → `dist/pad/`)
- Install `@excalidraw/excalidraw`, `react`, `react-dom` in `app/package.json` (devDependencies).
- Build a full-screen (`100dvh × 100vw`) Excalidraw page with a slim top bar (**Send**, **Clear**, inline status toast) via `app/vite.drawing-pad.config.ts` into `backend/src/verstehen/core_plugins/drawing-pad/dist/pad/` (gitignored).
- Self-host all Excalidraw assets/fonts offline (`EXCALIDRAW_ASSET_PATH`).
- Keep canvas open after sending so the learner can send multiple drawings without re-scanning.
- Wire `npm run build:drawing-pad --prefix app` into `tools/verify_build.py`, `tools/dev.py`, `packaging/compile.sh`, `packaging/macos.sh`, and `Makefile` (`pyrefly` check on the new core plugin backend).

### 4. Desktop Plugin Frontend (`dist/main.js`, `dist/styles.css`, `dist/manifest.json`)
- Register top-bar action (**Drawing pad**) on `teaching`, `practice`, and `chat` sessions.
- Clicking opens a `ctx.ui.openDialog` showing the QR code SVG, copyable URL, LAN interface selector (when multiple IPs exist), **New link** token rotation button, and live status.
- Register plugin Settings page (`Settings → Plugins → Drawing Pad`) for fixed port and custom host override.
- Handle `drawing-received` notification: fetch PNG from `ctx.backend.get_drawing`, construct `File`, call `ctx.app.attachSessionImages([file])`, and acknowledge via `ctx.backend.ack_drawing`.

### 5. Tests, Verification & Docs
- Backend unit tests: `backend/tests/plugins/test_drawing_pad.py`.
- Frontend unit tests: `app/src/lib/plugins/` and `app/src/lib/session/controller.svelte.test.ts`.
- Playwright verify flow: `app/verify/plugins/drawing-pad.flow.ts` (enables plugin, opens QR dialog, opens Excalidraw page in a tablet viewport, draws, taps Send, verifies image attaches in composer and in a Question Dock, inspects screenshots).
- Update `docs/status.md`, `docs/architecture/plugins.md`, `docs/plugin-authoring.md`, `docs/feature-map.md`, `docs/decisions.md`.
