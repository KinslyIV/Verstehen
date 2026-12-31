# Custom endpoints

## Overview

**What changes.** The learner can add any number of OpenAI-compatible endpoints (CLIProxyAPI, Ollama,
llama.cpp, vLLM, LM Studio, …) in Settings → Accounts. Each is an account beside ChatGPT and Codex;
its models appear in the same Main, Cheap, and Vision menus. LearnHarness has one such endpoint
(`docs/custom-providers.md`, `src/server/custom-provider*.ts` at `069a6a11`).

**Structure afterwards.**

```
Settings → Accounts → /api/accounts/custom ─► CustomEndpointAdapter ─► GET <base>/models
                                                 │  credentials.json     POST <base>/chat/completions
AccountsService ─► ResolverService ─► ResolvedModel ─► lessons, jobs, side chat (unchanged)
```

**What the learner notices.** A **Custom endpoints** section: add, edit, remove, one background
switch, and per-model corrections. Nothing changes without an endpoint.

**Non-obvious effects.** No migration: endpoints live in `credentials.json`, one new `background`
field has a default. The compaction reserve shrinks for context limits under 32,768 (below).

## User decisions (2026-12-31)

- General OpenAI-compatible accounts with a name, address, and optional key, for a proxy and local
  models alike. **Several endpoints**; LH allows one.
- **Context size is detected and can be corrected per model** (option A): the learner's value, then
  the endpoint's reported value, then 8,192. This relaxes "the user never enters a model's context
  limit" for custom endpoints only. A size known only from the model's name is never used.
- Desktop and local use only, not `--server`. Keys never sync. No native web search.

## Behavior

**Endpoint record** (`credentials.json`, private, atomic): `id` (`custom:<uuid>`), `name`,
`base_url`, `api_key | None`, `manual_models`, `overrides` by model id (`context_limit`, `thinking`),
a reasoning identity that changes with the address, and the last discovered models with their
reported metadata. Key and address share one record, so LH's separate binding nonce is not needed.
There is no environment-variable key.

**Address.** As LH's `normalizeBaseUrl`: http or https, private addresses allowed; credentials in
the URL, query strings, and fragments are refused; `/v1` is never appended.

**Key.** Never returned by the API (only `has_key`), logged, or put in the saved catalog. Changing
the address drops the saved key unless the request supplies a new one; the form says so. Requests
and discovery never follow redirects. Without a key, send a placeholder bearer only if the client
needs one for chat; discovery sends no `Authorization`.

**Discovery.** Port LH `discoverModels`, `extractModels`, `detectReasoning`, and `mergeManualModels`:
`{data}`, `{models}`, or a bare array; LH's context keys, then `meta.n_ctx`, then `limit.context`;
never `n_ctx_train`. When the list has no context size at all, one more request asks for the
Codex-format list (`?client_version=1`, where CLIProxyAPI reports `context_window`); its failure is ignored. Limits: 15 s, 8 MiB, 10,000 models. 401/403, redirects, and limit violations
fail even with typed models; another failure falls back to typed models plus, at the same address,
the last discovered ones. A failed add or edit without a fallback saves nothing.

**Editing.** Saving discovers again. Overrides survive for model ids that remain at the same address
and are dropped when the address changes. Correcting a model works offline, without discovery.
An edit or removal invalidates the account (`ModelCatalogStore.forget`, cached models, client);
requests in flight keep their setup. Saved picks are never remapped; a missing model or removed
account refuses with the existing 503.

**Models.** `OpenAIChatModel` over Pydantic AI's `OpenAICompatibleProvider` (Chat Completions), with
an explicit conservative profile that does not depend on the model's name. `accepts_images=True` for
every model (LH: all are vision-selectable and errors surface). Thinking levels `minimal`, `low`,
`medium`, `high` only when reported or switched on by the learner; none otherwise, and then no effort
is sent. Unpriced. `model.system` uses the endpoint’s reasoning identity. Editing the address
rotates it while keeping the account id and saved picks. No output cap is sent (LH sends 4,096 by default).

**Errors.** Map to `AccountUnavailable` like ChatGPT's client: unreachable, timeout, 401/403 (check
the key), 404 model, 413 or context overflow, 429. Messages name the endpoint, never the key.

**Background.** One switch for all custom endpoints, on by default (`background.custom`).

**Small contexts.** `COMPACTION_RESERVE_TOKENS` (16,384) exceeds 8,192, so today side answers and
note edits would always be refused and compaction would be attempted every turn. Use one helper,
`context_budget(limit) = max(1, limit - min(16_384, limit // 2))`, at all four call sites
(`teaching/compaction.py`, `sidechat/service.py`, `sidechat/delivery.py`, `session/note_edit.py`).
The input budget is unchanged at limits of 32,768 or above. Compaction retains at most
`min(20_000, context_budget(limit) // 2)` tokens when the context limit is known, and uses the
20,000-token tail when it is unknown. LearnHarness uses a fixed tail and also bounds the reserve
for side chat and wakes by the model’s maximum output.

**Settings UI.** For each endpoint: name, address, state, Edit, Remove, and a model list with the
context size labelled *reported*, *set by you*, or *unknown, using 8,192*, an input to correct it
(blank removes it), and a **Supports thinking** switch. An unknown size carries a visible hint: the
teacher's instructions alone need more than 8,192 tokens, so set the size the server really uses.
Long lists need a filter. The form has name, address, key (password field, blank keeps the saved
one), and optional model IDs. Hidden with `--server` and in remote mode, whose routes also refuse.
Setup's connect text mentions custom endpoints on desktop and in local mode.

## Tasks

1. **Backend account.** `providers/custom/` (`discovery.py`, `client.py`, `adapter.py`), the
   credential record, `AccountKind` and `BackgroundSettings`, wiring in `app.py` (not `--server`;
   also available beside the fake model so flows can use it), routes in `api/` following the ChatGPT
   account routes, `context_budget`. Heavy imports stay deferred.
2. **Frontend.** `custom-endpoints.svelte` used by `settings-accounts.svelte`, API client functions,
   regenerated schema, model-menu icon, job provider label.
3. **Flow and docs.** `custom-endpoint` verify flow, feature map, `architecture/providers.md`,
   decisions, status, roadmap (M11b's custom endpoint is done; API keys, Copilot stay).

## Tests

Offline, against a local fake HTTP endpoint: address rules; each list shape and context key;
`n_ctx_train` ignored; redirect, 401, oversize, timeout; typed-model fallback; failed edit saves
nothing; address change drops key and overrides; key absent from responses, catalog, logs, and
`repr`; edit during a refresh cannot restore old models; streamed tool call, thinking, and image
requests; no effort without thinking support; thinking not resent across endpoints; two endpoints
side by side; background switch; `--server` refusal; `context_budget` at 8,192, 32,768, and 200,000.
Component tests for the form, the context labels, and clearing a correction.

**Verify flow `custom-endpoint`:** a fake endpoint; add it, see its models, correct a context size,
pick it for Main, run one streamed lesson turn with a question card, reload, edit, remove, and see the
saved pick refused. Screenshots of the section, the form, the menu, and the lesson.
