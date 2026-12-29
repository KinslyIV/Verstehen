.PHONY: setup check check-backend check-frontend test fmt lock-migrations dev verify verify-run verify-live api-types app app-image app-deb app-deb-image app-rpm app-rpm-image app-macos android-setup android-debug android android-key desktop-bench

MARIMO_PLUGIN_DIST := backend/src/verstehen/core_plugins/marimo-visualizer/dist
MCP_PLUGIN_DIST := backend/src/verstehen/core_plugins/mcp-servers/dist
DRAWING_PAD_PLUGIN_DIST := backend/src/verstehen/core_plugins/drawing-pad/dist

setup:
	uv sync --project backend --locked
	npm ci --prefix app
	cd app && npx playwright install chromium

check:
	$(MAKE) check-backend
	$(MAKE) check-frontend

check-backend:
	uv run --project backend python tools/api_types.py --check
	uv run --project backend ruff check . $(MARIMO_PLUGIN_DIST)/backend/*.py $(MARIMO_PLUGIN_DIST)/backend/server/*.py
	uv run --project backend ruff format --check . $(MARIMO_PLUGIN_DIST)/backend/*.py $(MARIMO_PLUGIN_DIST)/backend/server/*.py
	uv run --project backend pyrefly check --config pyrefly.toml
	uv run --project backend pyrefly check --config pyrefly.toml --search-path $(MCP_PLUGIN_DIST) $(MCP_PLUGIN_DIST)/backend/*.py
	uv run --project backend pyrefly check --config pyrefly.toml --search-path $(DRAWING_PAD_PLUGIN_DIST) $(DRAWING_PAD_PLUGIN_DIST)/backend/*.py
	uv run --project backend pyrefly check --config pyrefly.toml --search-path $(MARIMO_PLUGIN_DIST) $(MARIMO_PLUGIN_DIST)/backend/*.py
	cd backend && uv run lint-imports
	uv run --project backend python tools/check_comments.py
	uv run --project backend python tools/check_migrations.py
	uv run --project backend python tools/check_feature_map.py
	uv run --project backend python tools/test_areas.py --check
	uv run --project backend python tools/test_areas.py pytest $(if $(AREA),--area "$(AREA)") $(if $(filter 1,$(SLOW)),--slow)

check-frontend:
	npm run check --prefix app
	cd app && npx eslint . --cache --cache-strategy content --cache-location node_modules/.cache/eslint/
	cd app && npx prettier --check . --cache
	uv run --project backend python tools/test_areas.py vitest $(if $(AREA),--area "$(AREA)")

test:
	uv run --project backend python tools/test_areas.py pytest $(if $(AREA),--area "$(AREA)") $(if $(filter 1,$(SLOW)),--slow)
	uv run --project backend python tools/test_areas.py vitest $(if $(AREA),--area "$(AREA)")

fmt:
	uv run --project backend ruff check --fix .
	uv run --project backend ruff format .
	cd app && npx prettier --write . --cache

lock-migrations:
	uv run --project backend python tools/check_migrations.py --lock

dev:
	uv run --project backend python tools/dev.py

verify verify-run: export VERIFY_FLOW = $(value FLOW)

verify:
	uv run --project backend python tools/verify_build.py build
	uv run --project backend python tools/test_areas.py verify $(if $(AREA),--area "$(AREA)") $(if $(value FLOW),--flow="$$VERIFY_FLOW")

verify-run:
	uv run --project backend python tools/verify_build.py check
	uv run --project backend python tools/test_areas.py verify $(if $(AREA),--area "$(AREA)") $(if $(value FLOW),--flow="$$VERIFY_FLOW")

verify-live:
	@command -v claude >/dev/null 2>&1 || { echo "make verify-live requires Claude Code (claude) on PATH." >&2; exit 1; }
	@claude auth status >/dev/null 2>&1 || { echo "make verify-live requires a logged-in Claude Code. Run claude auth login." >&2; exit 1; }
	uv run --project backend python tools/verify_build.py build
	cd app && npx playwright test --config=playwright.live.config.ts

app:
	bash packaging/build.sh

app-image:
	docker build --pull --no-cache --tag verstehen-build - < packaging/Dockerfile

app-deb:
	bash packaging/build.sh deb

app-deb-image:
	docker build --pull --no-cache --tag verstehen-build-deb - < packaging/Dockerfile.debian

app-rpm:
	bash packaging/build.sh rpm

app-rpm-image:
	docker build --pull --no-cache --tag verstehen-build-rpm - < packaging/Dockerfile.fedora

app-macos:
	bash packaging/macos.sh

api-types:
	uv run --project backend python tools/api_types.py

android-setup:
	bash packaging/android.sh setup

android-debug:
	bash packaging/android.sh debug

android:
	bash packaging/android.sh release

android-key:
	bash packaging/android.sh key

# Desktop experiments (experiments/desktop/bench): VARIANT=qt runs one, ARGS passes the CLI.
desktop-bench:
	PYTHONPATH=experiments/desktop uv run --project backend --no-sync python -m bench $(if $(VARIANT),run $(VARIANT)) $(ARGS)
