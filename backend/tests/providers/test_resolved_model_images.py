import asyncio
from pathlib import Path

from pydantic_ai.models.function import FunctionModel

from backend.tests.session.test_composer_images import fake_adapter, idle
from backend.tests.session.test_turns import turn_service_context
from verstehen.store.settings import Settings


def test_a_resolved_model_reports_whether_its_catalog_entry_accepts_images(
    tmp_path: Path,
):
    async def scenario():
        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=idle)
        ) as (
            service,
            _,
        ):
            resolver = service.resolver_service
            assert (await resolver.resolve("teacher")).accepts_images is True
            adapter = fake_adapter(service)
            adapter.models_by_id["fake-title"] = adapter.models_by_id["fake"]
            for model, expected in (("fake-claude", True), ("fake-title", False)):
                await service.settings_store.write(
                    Settings.model_validate(
                        {"models": {"strong": {"account": "fake", "model": model}}}
                    )
                )
                resolved = await resolver.resolve("sideQuestion")
                assert resolved.accepts_images is expected

    asyncio.run(scenario())
