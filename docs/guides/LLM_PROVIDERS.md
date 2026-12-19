# LLM Providers

> 📚 [Docs Index](../DOCS_INDEX.md) › Guides › LLM Providers

## Overview

All text generation — story, scenes, shots, dialogue, narration scripts, JSON repair,
asset prompts, the Agent Assistant — goes through `core/llm_engine.py` and runs on one
configured provider. Image and video generation are separate settings (see the
[Configuration Guide](../getting-started/CONFIGURATION.md)).

## Supported providers

| Provider | API | Default endpoint | API key (`.env`) |
|----------|-----|------------------|------------------|
| `gemini` | google-generative-ai | `https://generativelanguage.googleapis.com` | `GEMINI_API_KEY` |
| `openai` | openai-completions | `https://api.openai.com/v1` | `OPENAI_API_KEY` |
| `anthropic` | anthropic-messages | `https://api.anthropic.com` | `ANTHROPIC_API_KEY` |
| `zhipu` (Z.AI GLM) | openai-completions | `https://api.z.ai/api/coding/paas/v4` | `ZHIPU_API_KEY` |
| `deepseek` | openai-completions | `https://api.deepseek.com` | `DEEPSEEK_API_KEY` |
| `qwen` (DashScope) | openai-completions | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `QWEN_API_KEY` |
| `kimi` (Moonshot) | openai-completions | `https://api.moonshot.cn/v1` | `KIMI_API_KEY` |
| `ollama` | openai-completions | `http://localhost:11434` | — none needed |
| `lmstudio` | openai-completions | `http://localhost:1234` | — none needed |
| `strata` | openai-completions | `http://127.0.0.1:8080` | — none needed |
| `chatjimmy` | chatjimmy (custom) | `https://chatjimmy.ai/api/chat` | — none needed |

The three local entries (`ollama`, `lmstudio`, `strata`) work with any
OpenAI-compatible local server — no API key, fully offline. Setup guides:
[Ollama](../setup/OLLAMA_SETUP.md) · [LM Studio](../setup/LMSTUDIO_SETUP.md). For
Strata, point `STRATA_BASE_URL` at your server and set `STRATA_MODEL` to a model name
it exposes.

`chatjimmy` is a free community chat endpoint (fast Llama inference, no API
key, not OpenAI-compatible) — handy for testing the pipeline without keys.
`CHATJIMMY_BASE_URL` is the full endpoint URL; `CHATJIMMY_MODEL` maps to the
site's `chatOptions.selectedModel` (e.g. `llama3.1-8B`).

## Selecting a provider

- **Web UI (recommended):** Global **Configuration** page → LLM provider and model.
  Saving writes `.env` at the project root.
- **`.env`:** set `LLM_PROVIDER` (one of the names above; default `gemini`) and the
  per-provider model, e.g. `ZHIPU_MODEL=glm-5.4`.

Every provider also accepts `{PROVIDER}_BASE_URL` — a non-empty value overrides the
endpoint from `models.json` (useful for proxies and self-hosted gateways).

## Where endpoints and models live: `models.json`

`models.json` (project root, PI models.json format) is the source of truth for
provider endpoints, API names and the model catalog:

```json
{
  "providers": {
    "zhipu": {
      "baseUrl": "https://api.z.ai/api/coding/paas/v4",
      "api": "openai-completions",
      "apiKey": "${ZHIPU_API_KEY}",
      "models": [
        { "id": "glm-5.4", "reasoning": true,
          "compat": { "thinkingFormat": "..." },
          "thinkingLevelMap": { "off": null, "low": "enabled", "high": "thinking" } }
      ]
    }
  }
}
```

- `apiKey` is a `${ENV_VAR}` reference — the actual key lives in `.env` (optionally
  encrypted, see the [Security Guide](../reference/SECURITY_GUIDE.md)).
- `core/model_registry.py` loads the file; `llm_engine.get_provider()` resolves base
  URL, key and the active model from it.

## Model catalog and thinking control

Each model entry carries:

- `"reasoning"` — the primary gate. `false` (the default) means no thinking dropdown
  in the UI and no thinking field is ever sent.
- `compat.thinkingFormat` — which wire format the provider expects for thinking
  (all PI formats are implemented in `core/thinking_formats.py`; dispatched per model).
- `thinkingLevelMap` — translates the configured level (off/low/medium/high) into the
  provider's own scale; a `null` mapping means that level is unsupported and it is
  hidden from the dropdown and never sent.

## Streaming and raw request logging

- `LLM_STREAM_TO_CONSOLE` (default on) streams output to the console token-by-token
  as it generates; the assembled text is still what the pipeline parses.
- `LOG_LLM_RAW_REQUESTS` (default on) logs the full wire traffic of every call —
  final URL, redacted headers, exact JSON body including thinking fields, raw
  response — to `output/logs/llm_io.log` and the structured `llm_calls.jsonl`.
  Browse both on the [Logs Page](../features/LOGS_PAGE.md).

## Anthropic prompt caching

The `anthropic` provider sends `cache_control: {"type": "ephemeral"}` on every
`/v1/messages` request, so repeated prompt prefixes (director templates, story
context) are served from the server-side cache instead of being re-read at full
input rate. Disable with `ANTHROPIC_PROMPT_CACHING=false`.

Cache activity is visible in the response usage, which the provider logs with
every call (debug log + the Raw Response tab on the Logs page):

- `cache_read_input_tokens` — prefix served from the cache (a hit; the cheaper path)
- `cache_creation_input_tokens` — prefix written to the cache on this call
- `input_tokens` — uncached input

The first call after a prompt change pays the cache write; repeat calls with the
same leading content show `cache_read` and cost less.

## Timeouts and token budget

| Setting | Default | Purpose |
|---------|---------|---------|
| `LLM_TIMEOUT` | 300 s | Request timeout; `0` falls back to the per-provider hard default |
| `{PROVIDER}_TIMEOUT` | — | Per-provider override, e.g. `OLLAMA_TIMEOUT=600` for slow hardware |
| `LLM_MAX_TOKENS` | 16384 | Raise when generating many shots in one batch |

## Quick test

From the project root, with the server (if local) running:

```bash
python -c "from core.llm_engine import get_provider; p = get_provider(); print(p.name, '-', p.ask('Say hello')[:60])"
```

---
**Related docs:** [Configuration Guide](../getting-started/CONFIGURATION.md) · [Ollama Setup](../setup/OLLAMA_SETUP.md) · [LM Studio Setup](../setup/LMSTUDIO_SETUP.md) · [Logs Page](../features/LOGS_PAGE.md) · [Security Guide](../reference/SECURITY_GUIDE.md) · [📚 Index](../DOCS_INDEX.md)
