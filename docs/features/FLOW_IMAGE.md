# Google Flow Image Generation (FlowWeb)

Browser-based image generation via [Google Flow](https://flow.google.com/) — the `flow` image
generation mode. Like the GeminiWeb mode, it drives a real Chrome window with Playwright using
the persisted Google login, so there is **no API key** and no extra setup beyond a one-time
Google sign-in.

## Quick Start

1. Log in once: Web UI → **Global Configuration → Browser Management → Launch Browser for
   Session Login** (same profile as GeminiWeb; already done if GeminiWeb works).
2. Global Configuration → **Image Mode** → `Flow - Google Flow (Browser)`, and set the
   **Flow Image Model / Outputs per Prompt** defaults (see below).
3. Generate images as usual — per-shot dialog, batch grid, character references, thumbnails and
   scene backgrounds all honor the `flow` mode.

Config: `IMAGE_GENERATION_MODE="flow"` in `.env` (or `IMAGE_GENERATION_MODE` in `config.py`).

## Settings

Flow exposes its generation settings in the prompt-bar settings chip
(`settings trigger`, showing e.g. `Nano Banana 3 16:9 x1`). They are mapped in the
Web UI and applied in Flow before every generation:

| Setting | Where in our UI | Default | Behavior in Flow |
|---------|-----------------|---------|------------------|
| Media type (Image/Video) | fixed to Image for image generations | Image | switched only if Video is active |
| Aspect ratio | follows each project's aspect ratio | `16:9` | `16:9`, `4:3`, `1:1`, `3:4`, `9:16`, `21:9`, `3:2`, `2:3`, `5:4`, `4:5`, `4:1`, `1:4`, `8:1`, `1:8` supported; picked from the aspect-ratio menu only when it differs |
| Model | Generate dialog *Flow Model* select (fallback: Global Config → *Flow Image Model*) | **Nano Banana 3** | `Nano Banana 2 Lite`, `Nano Banana 2.1`, `Nano Banana 3`; only changed when the picker shows a different model |
| Outputs per prompt | Global Config → *Flow Outputs* | **x1** | `x1`–`x4`; only clicked when it differs |
| Director mode | shown as fixed "Off (default)" | **Off** | **never toggled** by the automation |

Time-saving rule: every setting is read first — if Flow already shows the requested value, the
automation skips the click ("already selected → don't change").

### Flow Agent mode (project toggle)

New Flow projects default to the **Flow Agent** (the ✦ switch in the prompt bar): the prompt
bar becomes an agent chat, a side panel shows the conversation, and the settings chip is gone —
generations would then follow the agent's own *Image defaults* (its model/aspect/outputs) and
ignore the requested settings. Before every generation the automation therefore:

1. closes the agent side panel (`right_panel_close` / aria `Close`) if it is open, and
2. switches the Flow Agent **off** (`button[aria-label="Flow Agent"]`, `aria-pressed=true`),
   which restores the classic prompt bar and the settings chip.

The popover's per-project **1k/2k resolution** and **thinking level** toggles (added with the
agent update) are left at their project defaults.

## Project Reuse (same as Gemini chat)

Each pipeline project maps to one Flow project workspace, tracked in
`output/flow_project_registry.json` (project title → project URL). Shots,
characters, props, backgrounds and thumbnails all build the same title
(`<story title> - <project id>`), so they share the project's single
workspace. Newly created Flow projects are **renamed to that title** (Flow
defaults to timestamp names like 'Oct 16 - 12:57'); already-named projects are
left untouched, and workspaces still carrying an auto-generated timestamp name
are renamed on the next run — so the project is identifiable by name in
Flow's project grid and the title-based card search works as a fallback:

1. **First generation for a project**: opens `https://flow.google.com/` — since the December
   2026 redesign this lands on the unified prompt page, so the automation switches to its
   **Projects tab** (role=tab pill), searches the grid for a card with the project's title
   (`a[href*="/project"]`), and clicks it if found; otherwise creates a new one via the tab's
   **New project** button. A redirect to `/about` or `accounts.google.com` means the Google
   login is gone — the run fails immediately with a clear message instead of timing out.
   The resulting URL is registered for future runs.
2. **Subsequent generations**: navigate straight to the registered project URL (falls back to
   card-clicking if the registered project is gone).
3. **No-title generations** (callers that don't pass a project title) share one self-healing
   default workspace registered under `__flow_default_workspace__`.
3. Concurrency inside one project is controlled by `FLOW_PROJECT_CONCURRENCY` (default **2**):
   - **Generation slots** (`output/flow_project_lock_<title>_slotN.lock`) allow up to N
     parallel generations per project — Flow's grid handles concurrent generations natively
     (that is what its x2–x4 outputs option does). Extra workers wait for a free slot.
   - **Settings lock** (`output/flow_settings_lock_<title>.lock`, single slot) serializes the
     phase that must not race between parallel workers: project lookup/creation, the settings
     popover, and prompt submit (Flow applies settings to future outputs, so a concurrent
     change could land in the other worker's generation). Generation + download then run in
     parallel.
   - **Result attribution**: each worker matches new tiles against its own prompt (Flow derives
     the tile label from the prompt) so side-by-side generations never download each other's
     image. Keep parallel prompts distinct — identical prompts in one project cannot be told
     apart. The chosen tile's match score is logged (`prompt-match 0.80, label='…'`).
     Tile labels are English, so a prompt written in a non-Latin script (e.g. an Urdu scene
     location inside a background-sheet prompt) can never word-match its own label; such
     prompts are first rendered into English label keywords via one LLM call
     (`_label_hints_for_prompt`, logged as `label hints for tile matching`) and the tile is
     matched against those (`hint-match 0.60`). ASCII-only prompts skip the LLM entirely.
     Two guards keep attribution honest under `FLOW_PROJECT_CONCURRENCY > 1`:
     - **Generic-label guard**: a label whose matched words are ALL sheet boilerplate
       (`character`, `reference`, `sheet`, `creation`, …) — e.g. Flow's summaries
       *"Character reference sheet creation"* or *"… character reference"* — scores 0.67-0.75
       for every concurrent worker and is never claimed via prompt-match (regression fix:
       a Nazir worker downloaded Baala's sheet because only boilerplate words matched).
     - **Placeholder transition**: our queued tile carries the FULL prompt as its label
       (score ≈ 1.0 for us, ≈ 0.8 for a sibling). When it disappears and exactly one new
       unclaimed tile appears within a few seconds, that tile is ours
       (`placeholder-transition`) — this recovers generically-summarized results.
   - **Ownership under concurrency**: matched tiles are atomically claimed in
     `output/flow_tile_claims.json` (pid + timestamp); tiles claimed by a live sibling are
     skipped, a lost claim race means the tile was a sibling's and the worker keeps waiting.
     With no sibling slot held, a single new tile is accepted even with a generic label.
   - **Queued generations**: while a busy tile (progress %, 'Queued', shimmer) matching our
     prompt is visible *and the nominal timeout has expired*, the deadline extends in 60s
     increments up to `FLOWWEB_BUSY_WAIT_EXTEND` beyond `FLOWWEB_TIMEOUT` — heavily queued
     models (Nano Banana 3) often outlast the nominal timeout. The extension never applies
     before expiry (the old early-extend logic used to shrink a 300s wait to ~60s and fail
     runs ~90s in). On timeout a tile is saved only when it is the single unclaimed candidate;
     with several unclaimed tiles the run fails and retries instead of saving whichever
     sibling image happened to finish first.

## How a Generation Runs

`core/flowweb_image_generator.py` checks out a cloned worker browser profile
(`output/chrome_profile_worker_N`, shared with GeminiWeb) and launches
`core/flowweb_image_subprocess.py` (Playwright must run outside the FastAPI process):

1. Open/reuse the Flow project (registry → Projects-tab card click → New project).
2. Enforce classic mode (agent side panel closed, Flow Agent off) and align the settings
   popover (Image tab, aspect ratio, model, outputs) — skipping anything already selected.
3. Attach reference images as **ingredients** via the prompt-bar **+** add-media panel:
   - Uploaded assets are looked up by file name (list scan, then the **Search assets** box —
     file names are unique per project and uploads keep their original name)
   - Assets **generated in Flow** (backgrounds, character sheets) are listed under Flow's
     prompt-derived titles instead, so each generation registers `{label, src}` in
     `output/flow_asset_registry.json` (earlier generations are back-filled from the
     subprocess log) and the attach finds them by label search + exact tile-src match
   - The asset is selected and confirmed with **Add to prompt**; only genuinely unknown
     files go through the panel's **Upload media** file chooser (which registers the file
     name for future attaches)
   - Flow's **Uploading image…** modal is awaited (dismissed + retried when stuck) because
     its backdrop blocks every other control.
4. Type the prompt into the editor and click the arrow (Start generation) button.
5. Wait for OUR tile to finish rendering (percentage indicator gone, image loaded): the tile
   label must word-match the prompt, or — when no sibling worker holds a generation slot —
   be the only new tile. A still-generating tile matching the prompt extends the wait by up
   to `FLOWWEB_BUSY_WAIT_EXTEND` past `FLOWWEB_TIMEOUT` (queued Nano Banana 3 runs).
6. Download: native download action if available, else an authenticated fetch of the tile's
   same-origin URL (`https://flow.google.com/asb/...`), converted to PNG. An element screenshot
   is the last-resort fallback.

Failures save diagnostic screenshots next to the target image path
(`*_diagnostic.png`, `*_download_diagnostic.png`, `*_project_diagnostic.png`,
`*_upload_diagnostic.png`).

## Configuration

```bash
FLOWWEB_URL=https://flow.google.com/
FLOW_IMAGE_MODEL=Nano Banana 3   # Nano Banana 2 Lite | Nano Banana 2.1 | Nano Banana 3
FLOW_IMAGE_OUTPUTS=x1              # x1 | x2 | x3 | x4
FLOW_AGENT_MODE=false              # the per-project Flow Agent switch is forced OFF
FLOWWEB_TIMEOUT=300                # seconds to wait for a generation
FLOWWEB_BUSY_WAIT_EXTEND=240       # extra seconds while our tile is still generating
FLOW_PROJECT_CONCURRENCY=2         # parallel generations inside ONE Flow project
```

Browser settings are shared with GeminiWeb (`PLAYWRIGHT_BROWSER`, `PLAYWRIGHT_CHANNEL`,
`GEMINIWEB_CHROME_PROFILE`).

## Files

- `core/flowweb_image_generator.py` — worker-profile checkout + subprocess wrapper
- `core/flowweb_image_subprocess.py` — Playwright automation (registry, locks, settings, download)
- `web_ui/backend/api/config_api.py` — `flow_image_model` / `flow_image_outputs` config endpoints
- `web_ui/frontend/src/lib/flowModes.ts` — model/output choices for the UI
- `tests/unit/test_flowweb_image.py` — offline unit tests
- `output/flow_tile_claims.json` — cross-process tile ownership (claim per downloaded tile)

## Troubleshooting

- **"Google login is missing in the Flow browser profile"**: launch *Browser for Session Login*
  and sign in to Google once (flow.google.com now redirects to a sign-in wall / the `/about`
  landing page when logged out); the worker profiles clone the master profile.
- **"usage limit reached" failure card**: the Google AI plan's quota for the picked model is
  exhausted (Flow shows *Failed — You have not been charged for this generation*). The
  automation detects the new failure card and aborts immediately instead of waiting out
  `FLOWWEB_TIMEOUT`; retry behavior stays config-driven. Nano Banana 3 has the tightest caps —
  Nano Banana 2.1 / 2 Lite allow far more generations per plan window.
- **Settings popover not applied**: check `output/logs/flowweb_image_subprocess.log` — the
  automation logs each setting with "already …; skipping" or the value it set. A missing chip
  usually means the Flow Agent switch is still on for that project.
- **Google account changes**: delete the `chrome_profile_worker_*` folders to re-clone the
  master profile after re-login.
