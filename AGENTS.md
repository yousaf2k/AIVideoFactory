# AGENTS.md

Guidance for AI coding agents (and humans) working in this repository. This is the canonical instruction file for the project — tool-specific entry points (`CLAUDE.md`, `GEMINI.md`) import it.

## Project Overview

AI Video Factory is an end-to-end pipeline that transforms text ideas into cinematic videos using AI. It combines multiple LLM providers (Gemini, OpenAI, Zhipu, DeepSeek, Qwen, Kimi, Ollama, LM Studio, Strata) for story/prompt generation with ComfyUI (and Gemini Flow web automation) for image/video rendering, wrapped in a FastAPI + React web UI.

## Development Commands

All video generation runs through the Web UI. Directors (including `asmr/asmr_glass_cutting`) are selected in the new-project dialog; ASMR projects accept a category as the idea text and the director expands it to 5-10 objects.

### Web UI

```bash
# Start both backend (FastAPI :8000) and frontend (Next.js :3000)
python web_ui/start.py

python web_ui/start.py --backend-only
python web_ui/start.py --frontend-only

# Backend only (direct)
cd web_ui/backend && python main.py
```

### Frontend Development

```bash
cd web_ui/frontend
npm install       # Install dependencies
npm run dev       # Start development server
npm run build     # Build for production
npm run lint      # Run linter
```

### Testing

```bash
python run_tests.py                      # Run all tests (offline unit tests)
pytest tests/test_director_loader.py -v     # Specific test file
pytest tests/ --cov=core --cov-report=html
```

`pytest tests/` collects only offline unit tests (`tests/*.py`, `tests/unit/`). Files listed in `collect_ignore` in `tests/conftest.py` are manual verification scripts that need live services (LLM providers, the web backend on :8000, ComfyUI, Gemini Flow) — run them directly, e.g. `python tests/test_queue.py`. Mock external services (ComfyUI, LLM providers) in unit tests; shared fixtures live in `tests/conftest.py`.

## Architecture Overview

### Pipeline Flow

```
Idea → Story → Scene Graph → Shots → Images → Videos → Narration
        ↓        ↓            ↓       ↓        ↓         ↓
     LLM     Scene       Shot      Image    ComfyUI   TTS
    Engine    Graph      Planner  Generator  /Flow    Engine
```

### Core Components (`core/`)

- **LLM layer** (`llm_engine.py`, `gemini_engine.py`): provider abstraction, text + JSON-structured outputs, selected via `LLM_PROVIDER`.
- **Director system** (`director_loader.py`): modular prompt templates in `directors/` with `{{include:name}}` composition and `{USER_INPUT}` placeholder.
- **Story pipeline** (`story_engine.py`, `shot_planner.py`): story → visual scenes → shots with camera movements, prompts, durations; scene duration validation and auto-correction.
- **Dialogue layer** (`dialogue.py`): scripted movie dialogue — speech matching/normalisation helpers shared by the story pass and the shot planner's coverage check (see `docs/features/MOVIE_DIALOGUE.md`).
- **Generation layer** (`image_generator.py`, `comfyui_image_generator.py`, `geminiweb_image_generator.py`, `flowweb_image_generator.py`, `comfy_client.py`, `flowweb_video_generator.py`): Gemini API / ComfyUI (Flux, Krea2, HiDream, Z-Image) / GeminiWeb + Google Flow browser automation for images; Wan 2.2, MiniMax H3, LTX-2 via ComfyUI for video.
- **ComfyUI server pool** (`comfyui_servers.py`): registry of ComfyUI servers, each with a URL, optional input/output directories, a concurrent-request limit and the asset types it renders (`all` / `image` / `video` / `audio` / `background` / `music`). The queue routes every ComfyUI item to an enabled, online server allowed for its asset type with a free slot (least busy wins), so several machines render in parallel. The default server is the `.env` setup (`COMFY_URL`, `COMFY_OUTPUT_DIR`, `COMFY_INPUT_DIR`, `CONCURRENT_COMFYUI_LIMIT`) — editable, not deletable; extra servers live in `comfyui_servers.json` next to `.env`. Code binds the chosen server with `comfyui_servers.use_server()` / `bind()`; `comfy_client` resolves every URL and directory through `current_server()`, so unbound callers keep using the default server. Remote servers fetch results and send input images over HTTP.
- **Workflow compiler** (`prompt_compiler.py`, `workflow_loader.py`): auto-discovers workflows from `workflow/`, supports API JSON and Workflow JSON, detects node IDs via title tags (`[prompt]`, `[image_in]`, `[video_out]`, …) or heuristics.
- **Project management** (`project_manager.py`): atomic file-locking, crash recovery, thumbnails, selective regeneration; re-renders are driven by the web backend's `generation_service.py` (`video_regenerator.py` holds the shared unique-filename helper).
- **Narration** (`narration_generator.py`): ElevenLabs, Edge-TTS, or ComfyUI voice workflows.
- **Security** (`secrets.py`): optional encryption of API keys stored in `.env`.

### Web UI Architecture

**Backend** (`web_ui/backend/`) — FastAPI + WebSocket (`/api/ws/progress/{project_id}`):
- `api/`: routers — `projects.py`, `stories.py`, `editor.py`, `shots.py`, `queue.py`, `assets.py`, `config_api.py`, `comfyui.py` (server pool CRUD / status / test), `agent.py` (AI Agent Assistant REST + `/api/agent/ws` streaming chat)
- `services/`: business logic — `project_service.py`, `generation_service.py`, `queue_service.py`, `asset_service.py`, `export_service.py`, `agent/` (engine, 57-tool registry incl. `view_image` vision, skills loader, MCP client — see `docs/features/AGENT_ASSISTANT.md`)
- `models/`: Pydantic schemas per domain (project, story, shot, queue, asset, agent)

**Frontend** (`web_ui/frontend/`) — Next.js 14 App Router, React Query, Radix UI + Tailwind CSS, Zustand, DnD Kit:
- Feature components in `src/components/{feature}/` (directors, assets, characters, editor, queue, scenes, shots, …)
- API client in `src/services/api.ts`

### Asset Library

Global asset library with nested categories (top-level category = asset type: `Images`/`Videos`/`Audio`/`Music`/`Guides`/`Templates`, aliased `i`/`v`/`a`/`m`/`g`/`t`). There is **no metadata JSON** — the filename is the metadata: `{id}-{Title}.{ext}` (8-char hex id). Assets attach to shots as references (`reference_asset_ids`), resolved either as library refs (`i/9f3ab21c`) or project-media refs (`p/{project_id}/{media_dir}/{filename}`). Templates (`t`) are text files with `{placeholder}` fields; the asset generate dialog fills them to build prompts. Library roots come from `ASSET_LIBRARY_DIRS` (default `output/Assets`). See `docs/features/ASSET_LIBRARY.md`.

## Configuration System

**`models.json`** (project root, PI models.json format) is the canonical model
registry AND the source of truth for provider/model details: per provider it
holds `baseUrl`, `api`, `apiKey` as a `${ENV_VAR}` reference (keys live in
`.env`), and `models[]` with `id`, `reasoning`, `compat.thinkingFormat` and
`thinkingLevelMap`. `core/model_registry.py` loads it;
`llm_engine.get_provider()` resolves base URLs, keys and the active model from
it (non-empty `{PROVIDER}_BASE_URL` settings override the file). At request
time the thinking wire format is **dispatched per model** from
`compat.thinkingFormat` (all 11 PI formats implemented in
`core/thinking_formats.py`; the provider class default is only a fallback),
and the configured level is translated through the model's
`thinkingLevelMap` (a null mapping = unsupported: hidden from the dropdown
and never sent). The model's `"reasoning"` flag is the primary gate: a model
with `"reasoning": false` (the PI default) gets no thinking dropdown and
never sends a thinking field, regardless of its map.

LLM output is **streamed to the console** token-by-token as it generates
(all providers; `LLM_STREAM_TO_CONSOLE`, default on) — the assembled text is
still what the pipeline parses, and the JSONL/file logs are unchanged.

Every LLM call logs its **full raw wire traffic** (final URL, redacted
headers, exact JSON body incl. thinking fields, raw response) into
`output/logs/llm_io.log` and the structured `llm_calls.jsonl` — visible on the
Logs page via the "Raw Request" / "Raw Response" tabs. Toggle with
`LOG_LLM_RAW_REQUESTS` (default on).

**`config.py`** is the central hub: LLM provider selection, image/video dimensions and workflows, camera-to-LoRA mappings, concurrent generation limits, and path resolution (`config.resolve_path()` for cross-drive compatibility).

Key environment variables (`.env` at project root):

```bash
GEMINI_API_KEY="..."               # Primary LLM key
OPENAI_API_KEY="..."               # Optional
LLM_PROVIDER="gemini"              # gemini, openai, zhipu, deepseek, qwen, kimi, ollama, lmstudio, strata, chatjimmy
IMAGE_GENERATION_MODE="comfyui"    # comfyui, gemini, geminiweb, flow
VIDEO_GENERATION_MODE="comfyui"    # comfyui, geminiweb
COMFY_URL="http://127.0.0.1:8188"   # Default ComfyUI server — more servers on the Configuration page
COMFY_OUTPUT_DIR="E:/ComfyUI/Output"
ASSET_LIBRARY_DIRS="output/Assets" # semicolon-separated extra library roots
```

Notable defaults: `IMAGE_WORKFLOW = "krea2_reference"`, `VIDEO_WORKFLOW = "wan22_workflow"`. Workflows are auto-discovered from `workflow/` on startup; supported image resolutions up to 2048, aspect ratios 1:1, 16:9, 9:16, 4:3, 3:4.

**ComfyUI servers**: `COMFY_URL`, `COMFY_OUTPUT_DIR`, `COMFY_INPUT_DIR` and `CONCURRENT_COMFYUI_LIMIT` describe the *default* server. Extra ones are added on the Configuration page ("ComfyUI Servers" — URL, concurrent requests, asset types, enable/disable) and stored in `comfyui_servers.json` next to `.env` (machine-specific, not committed). Managed through `/api/config/comfyui-servers`; see `docs/getting-started/CONFIGURATION.md`.

## Director Development

1. Create a `.md` file in the right category: `directors/story/…` or `directors/shots/…`
2. Use `{USER_INPUT}` for dynamic content and `{{include:name}}` for composition — name has no `.md` extension and is resolved relative to the including file's directory, its sibling subdirectories, and the director type root (e.g. `{{include:styles/style_shots_artistic}}`, `{{include:_base/base_movie_standard}}`)
3. Select it by name as the story or shots director in the Web UI's new-project dialog (subdirectory paths like `asmr/asmr_glass_cutting` work)
4. Story generation is two-pass: Pass 1 writes a master script from `<family>/_base/master_script.md` (movie and documentary ship one; other families fall back to the documentary version), Pass 2 breaks it into scenes with the selected director — Pass 2 is authoritative for `title`/`style`
5. Movie stories are **screenplays with a dialogue layer**: Pass 1 is dialogue-first, Pass 2 uses the movie-family `movie/_base/_output_format.md` (an include resolves to a same-folder file before the type-root one), and every scene carries `dialogue: [{speaker, line, delivery}]`. Budgets come from `{DIALOGUE_WORD_COUNT}` / `{NARRATION_WORD_COUNT}` (`MOVIE_DIALOGUE_SHARE` / `MOVIE_NARRATION_SHARE`). Because models cannot be trusted with word counts or dialogue language, `story_engine` checks the result deterministically: the dialogue language named in the idea (`detect_dialogue_language` → `{DIALOGUE_LANGUAGE}`, with a translation pass when the script is wrong) and `fit_story_dialogue` (too few lines, or a scene that cannot play its speech). `shot_planner.enforce_dialogue_coverage` then rewrites a scene whose shots do not speak every line as `<d>` speech, and `rebalance_speech_durations` moves time to the clips whose lines need it. Speech time is one model everywhere (`dialogue.speaking_seconds`: words ÷ 2.5 plus a breath per line, at most 75% of a scene or a clip). Documentaries keep the narration-only scene shape — see `docs/features/MOVIE_DIALOGUE.md`

Director layout:

```
directors/
├── story/
│   ├── asmr/            # ASMR glass cutting
│   ├── documentary/     # default, netflix/youtube documentary, historical, _base/_contexts/_styles
│   ├── movie/           # action, horror, comedy, drama, sci-fi, thriller, … + _base/_contexts/_styles (screenplay + scene dialogue schema)
│   └── then_vs_now/     # FLFI2V comparative storytelling
└── shots/
    ├── base/            # base_shots_standard, base_shots_r2v, base_shots_r2v_singularity, base_shots_t2v
    ├── cameras/         # gopro, disney/ghibli/pixar animation, imax, horror, rockstar
    ├── contexts/        # visual context packs (greek, roman, indus, gta6, prehistoric, …)
    ├── soundfx/         # soundfx_default
    ├── styles/          # artistic, ghibli, horror, pixar, vlog, …
    └── videoprompt/     # videoprompt_minimax_h3 (prompt rules; r2v and r2v_singularity variants for full-reference formats)
```

Character references use a **unified schema**: a single `image_prompt` and `character_reference_image_path` per character; reference generation produces 8-view character sheets (4 full-body + 4 face close-ups). Shots directors may emit `soundfx_prompt` and `music_prompt`; blank soundfx falls back to generic sounds.

## Workflow Development

- **Video** (`workflow/video/`): Wan 2.2 (t2v/i2v/FLFI2V, VFI + super-resolution variants), MiniMax H3 (`minimax_h3_i2v*.json`; r2v reference-to-video in standard and Singularity checkpoint variants — `minimax_h3_r2v*`, `minimax_h3_r2v_singularity_*`), LTX-2. Title tags: `[prompt]`, `[image_in]`, `[video_out]`, `[seed]`, `[steps]`, `[ref_N]` (r2v reference slots); FLFI2V uses `[image_in_first]`/`[image_in_last]`. Per-workflow Steps overrides (generation dialogs, reset button) persist to `workflow_steps.json` via `core/workflow_steps.py` — workflow JSONs stay pristine.

r2v prompt modes: projects with `video_generation_type: r2v` pick a `r2v_mode` — `standard` (base full-reference format, `base/base_shots_r2v`) or `singularity` (enhanced format per `docs/guides/MiniMax_H3_Singularity_Prompt_Writing_Specification_Enhanced_EN.md`, `base/base_shots_r2v_singularity`). Web UI: Reference Mode sub-select in the new-project dialog (defaults to Singularity). Singularity mode also defaults the video workflow to a Singularity checkpoint.
- **Image** (`workflow/image/`): Flux, Flux 2, Krea 2 reference, HiDream, Z-Image Turbo, IPAdapter (then/now). Tags: `[positive]`, `[negative]`, `[ksampler]`, `[vae]`, `[save]`; IPAdapter uses `[reference]`/`[ipadapter]`.
- **Sound FX** (`workflow/soundfx/`): MMAudio and woosh workflows for shot SFX.
- **Music** (`workflow/music/`): text-to-music workflows (sample: native ACE-Step). Tags: `[prompt]`, `[lyrics]`, `[duration]`, `[audio_out]`. Music generation modes: `MUSIC_GENERATION_MODE` = `comfyui` or `geminiweb` (Gemini Web sends "N seconds of …" with the shot/scene duration and downloads the audio attachment). Scene and shot music prompts are editable in the UI; outputs land in the project's `music/` dir as mp3. Music can also be uploaded per scene/shot (upload-music endpoints); the editor auto-places scene music across its scene's shots (BGM/SFX track) and shot music on a dedicated Shot Music track.
- **Voice** (`workflow/voice/`): TTS workflows.

Camera LoRA system: up to 4 simultaneous camera types via the `LORA_NODES` array and `CAMERA_LORA_MAPPING` (high/low noise LoRA pairs with trigger keywords).

## Important Patterns

- **Error handling**: image retry via `IMAGE_GENERATION_MAX_RETRIES`, graceful degradation with `CONTINUE_ON_PARTIAL_IMAGE_FAILURE`, render timeout `VIDEO_RENDER_TIMEOUT`.
- **Concurrency**: per-engine limits in `CONCURRENT_GENERATION_LIMITS` (ComfyUI's is the default server's limit — each extra server has its own); queue-based processing with WebSocket progress; atomic file locking for project metadata. Code that talks to a chosen ComfyUI server runs inside `comfyui_servers.use_server(server)`.
- **Path resolution**: use `config.resolve_path()`; forward slashes in config values; `output/` prefix handled specially across drives.
- **LLM batching**: `SHOT_GENERATION_BATCH_SIZE` + `MAX_PARALLEL_BATCH_THREADS` (cloud only); raise `LLM_MAX_TOKENS` for many shots.

## Common Issues

- **ComfyUI connection**: the default server must be reachable at `COMFY_URL` (default `http://127.0.0.1:8188`); verify `COMFY_OUTPUT_DIR`; workflow JSON must match the API format. With several servers, "Test Connection" on the Configuration page probes each one; a server that stops answering is skipped for 15 s and items wait for the next allowed one.
- **Workflow detection**: add title tags to nodes; validate JSON (no trailing commas; string node IDs).
- **Web UI CORS**: configured via `WEB_UI_CORS_ORIGINS`; set `BACKEND_HOST`/`FRONTEND_HOST` for LAN access; check `startup_debug.txt` and `output/logs/`.
- **Paths**: prefer `config.resolve_path()` over manual joins; check `ABS_OUTPUT_DIR`/`ABS_PROJECTS_DIR`.

## Development Workflow

1. Implement in `core/`
2. Add API endpoints in `web_ui/backend/api/` (+ Pydantic model in `models/`, service in `services/`)
3. Add frontend components in `web_ui/frontend/src/components/`
4. Add tests in `tests/`
5. Update documentation in `docs/` (keep `docs/DOCS_INDEX.md` accurate)

## Documentation Map

- `README.md` — project overview and quick start
- `docs/DOCS_INDEX.md` — full documentation index (start here)
- `docs/getting-started/` — quick start, setup checklist, configuration reference
- `docs/setup/` — ComfyUI, ElevenLabs, and local-LLM (Ollama/LM Studio) setup
- `docs/guides/` — pipeline, camera LoRA, video length, MiniMax H3 prompt guides
- `docs/features/` — Asset Library, Ref2Video, Then Vs Now, ASMR Glass Cutting documentation
- `docs/directors/` — guides for the built-in story/shots directors
- `docs/reference/` — API reference and security guide
- `docs/development/` — design/implementation plans for in-progress work (currently the Ref2Video plan)
