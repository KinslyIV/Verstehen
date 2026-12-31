"""LearnHarness's custom-endpoint address rules and `GET /models` discovery."""

import json
from urllib.parse import urlsplit

import anyio
import httpx2

from verstehen.providers.credentials import ReportedModel

TIMEOUT_SECONDS = 15
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_MODELS = 10_000
CODEX_LIST_QUERY = "client_version=1"
CONTEXT_KEYS = (
    "max_input_tokens",
    "context_length",
    "context_window",
    "max_context",
    "n_ctx",
    "max_seq_len",
    "max_position_embeddings",
)


class DiscoveryFailed(Exception):
    """`fatal` failures save nothing even when the learner typed model ids."""

    def __init__(self, reason: str, *, fatal: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.fatal = fatal


def normalize_base_url(raw: str) -> str | None:
    """The canonical http(s) address without trailing slashes, or None when it is not allowed."""
    value = raw.strip()
    if "?" in value or "#" in value or any(char.isspace() for char in value):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
            return None
        if parts.username or parts.password or parts.port == 0:
            return None
        # A lowercase scheme lets httpx drop the default port.
        lowered = parts.scheme.lower() + value[len(parts.scheme) :]
        return str(httpx2.URL(lowered)).rstrip("/")
    except ValueError, httpx2.InvalidURL:
        return None


def parse_model_ids(raw: str) -> list[str]:
    """Typed ids, separated by commas or whitespace, without duplicates."""
    return list(dict.fromkeys(raw.replace(",", " ").split()))


def positive_int(row: object, keys: tuple[str, ...]) -> int | None:
    if not isinstance(row, dict):
        return None
    for key in keys:
        value = row.get(key)
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and value > 0
            and (isinstance(value, int) or value.is_integer())
        ):
            return int(value)
    return None


def detect_reasoning(row: dict[str, object]) -> bool:
    """Metadata only: a wrong guess would send an effort the endpoint rejects."""
    if any(row.get(k) is True for k in ("reasoning", "supports_reasoning", "thinking")):
        return True
    architecture = row.get("architecture")
    lists = [
        row.get("supported_parameters"),
        row.get("capabilities"),
        row.get("tags"),
        architecture.get("output_modalities")
        if isinstance(architecture, dict)
        else None,
    ]
    return any(
        "reasoning" in value.lower() or value.lower() == "thinking"
        for values in lists
        if isinstance(values, list)
        for value in values
        if isinstance(value, str)
    )


def extract_models(body: object) -> list[ReportedModel]:
    """Models from `{data}`, `{models}` or a bare array; `n_ctx_train` is never a context size."""
    rows = body
    if isinstance(body, dict):
        rows = body.get("data")
        if not isinstance(rows, list):
            rows = body.get("models")
    if not isinstance(rows, list):
        raise DiscoveryFailed("The endpoint's response was not a model list.")
    if len(rows) > MAX_MODELS:
        raise DiscoveryFailed(f"Model list exceeds {MAX_MODELS} entries.", fatal=True)
    found: dict[str, ReportedModel] = {}
    for row in rows:
        if isinstance(row, str):
            if row.strip():
                found[row] = ReportedModel(id=row)
            continue
        if not isinstance(row, dict):
            continue
        model_id = row.get("id")
        if not isinstance(model_id, str) or not model_id.strip():
            continue
        context = (
            positive_int(row, CONTEXT_KEYS)
            or positive_int(row.get("meta"), ("n_ctx",))
            or positive_int(row.get("limit"), ("context",))
        )
        found[model_id] = ReportedModel(
            id=model_id, context_limit=context, reasoning=detect_reasoning(row)
        )
    return sorted(found.values(), key=lambda model: model.id)


def merge_manual_models(
    discovered: list[ReportedModel], manual_ids: list[str]
) -> list[ReportedModel]:
    """The advertised models plus every typed id they lack; advertised metadata wins."""
    models = {model.id: model for model in discovered}
    for model_id in manual_ids:
        models.setdefault(model_id, ReportedModel(id=model_id))
    return sorted(models.values(), key=lambda model: model.id)


async def fetch_list(
    client: httpx2.AsyncClient, url: str, api_key: str | None
) -> object:
    """One bounded probe that never follows a redirect; no key means no Authorization."""
    headers = {"authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        with anyio.fail_after(TIMEOUT_SECONDS):
            async with client.stream(
                "GET",
                url,
                headers=headers,
                follow_redirects=False,
                timeout=TIMEOUT_SECONDS,
            ) as response:
                status = response.status_code
                if 300 <= status < 400:
                    raise DiscoveryFailed(
                        "The endpoint redirected. Enter its final address.", fatal=True
                    )
                if status in (401, 403):
                    raise DiscoveryFailed(
                        f"The endpoint refused access (HTTP {status}). Check the API key.",
                        fatal=True,
                    )
                if not response.is_success:
                    raise DiscoveryFailed(f"The endpoint returned HTTP {status}.")
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    content += chunk
                    if len(content) > MAX_RESPONSE_BYTES:
                        raise DiscoveryFailed(
                            "The model list is larger than 8 MiB.", fatal=True
                        )
    except TimeoutError, httpx2.TimeoutException:
        raise DiscoveryFailed("The endpoint timed out.") from None
    except httpx2.HTTPError:
        raise DiscoveryFailed("The endpoint could not be reached.") from None
    try:
        return json.loads(content)
    except ValueError, RecursionError:
        raise DiscoveryFailed("The endpoint's response was not a model list.") from None


def codex_context_sizes(body: object) -> dict[str, int]:
    rows = body.get("models") if isinstance(body, dict) else None
    sizes: dict[str, int] = {}
    for row in rows if isinstance(rows, list) else []:
        size = positive_int(row, ("context_window",))
        if size and isinstance(slug := row.get("slug"), str):
            sizes[slug] = size
    return sizes


async def discover_models(
    client: httpx2.AsyncClient, base_url: str, api_key: str | None
) -> list[ReportedModel]:
    """The endpoint's models. CLIProxyAPI reports context sizes only in its Codex-format list,
    so a list without any size is completed from that one when the server has it.
    """
    url = f"{base_url}/models"
    models = extract_models(await fetch_list(client, url, api_key))
    if not models or any(model.context_limit for model in models):
        return models
    try:
        sizes = codex_context_sizes(
            await fetch_list(client, f"{url}?{CODEX_LIST_QUERY}", api_key)
        )
    except DiscoveryFailed:
        return models
    return [
        model.model_copy(update={"context_limit": sizes.get(model.id)})
        for model in models
    ]
