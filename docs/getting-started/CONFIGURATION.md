# Configuration Guide

> 📚 [Docs Index](../DOCS_INDEX.md) › Getting Started › Configuration Guide
## Overview

The AI Video Factory is configured through three places:

- **`.env`** (project root) — API keys and runtime overrides; the Web UI's
  **Configuration** page edits it for you.
- **`config.py`** — defaults for generation parameters, workflow selection, LoRA
  mappings, paths.
- **`models.json`** — the LLM provider registry: endpoints, API names and the model
  catalog (see the [LLM Providers guide](../guides/LLM_PROVIDERS.md)).

## Configuration Sections

### 1. LLM Provider Configuration

The active provider is `LLM_PROVIDER` (default `gemini`), set on the Configuration
page or in `.env`. Endpoints and the model catalog come from `models.json`; API keys
live in `.env` (optionally encrypted):

```bash
# .env
LLM_PROVIDER=gemini
GEMINI_API_KEY="..."           # referenced by models.json as ${GEMINI_API_KEY}
```

Supported: `gemini`, `openai`, `anthropic`, `zhipu`, `deepseek`, `qwen`, `kimi`,
`ollama`, `lmstudio`, `strata` — full details, thinking control and overrides in the
[LLM Providers guide](../guides/LLM_PROVIDERS.md).

### 2. ComfyUI Configuration

```python
# ComfyUI server URL (default server; more servers on the Configuration page)
COMFY_URL = "http://127.0.0.1:8188"

# Active video workflow (must exist in VIDEO_WORKFLOWS)
VIDEO_WORKFLOW = "wan22_workflow"
```

**Workflows and node IDs are auto-discovered.** `workflow/video/` and
`workflow/image/` are scanned on startup; node IDs are detected from title tags
(`[prompt]`, `[image_in]`, `[video_out]`, `[seed]`, `[steps]`, `[ref_N]` for video;
`[positive]`, `[negative]`, `[ksampler]`, `[vae]`, `[save]` for images) or, when a
node is untagged, from class-type heuristics. There are no global node-ID settings
to maintain in `config.py` — to add a workflow, drop the JSON (API format
preferred) into the folder, optionally tag its nodes, and restart; it then appears
in the workflow selectors.

#### Multiple ComfyUI Servers

One ComfyUI machine is the default setup. To render on several at once — the
queue then spreads the work over them the same way it does over Gemini Web
sessions — manage them under **Configuration → ComfyUI Servers** in the Web UI
(or through `/api/config/comfyui-servers`, see the
[API Reference](../reference/API_REFERENCE.md)):

| Setting | What it does |
|---|---|
| URL | Where the server listens, e.g. `http://192.168.1.50:8188` |
| Concurrent requests | How many prompts this server runs at the same time |
| Generate for | Checkboxes for what the server renders: All, Images, Video, Audio (sound FX + ComfyUI TTS), Backgrounds, Music. Items only go to servers allowed for their type — e.g. the fast machine for video, the other one for images and music. |
| Enabled | A disabled server is skipped but keeps its settings. Toggle it in the server list. |
| Output / Input folder | Only needed when a folder is not found automatically. Leave both empty for a server on another computer. |

- The **Default** server is the `.env` setup: editing its URL, folders or
  concurrency writes `COMFY_URL`, `COMFY_OUTPUT_DIR`, `COMFY_INPUT_DIR` and
  `CONCURRENT_COMFYUI_LIMIT` back to `.env`. It can be disabled, not deleted.
- Other servers are stored in `comfyui_servers.json` next to `.env`
  (machine-specific, not committed).
- **Test Connection** checks a saved server or the URL typed in the dialog and
  reports GPU, VRAM and queue depth. The server list shows the same details live.
- **Routing**: each queued item goes to the server with the most free slots
  among the enabled, online servers allowed for its asset type. When none
  qualifies the item waits, and the Queue page says why — "all ComfyUI servers
  for Video are busy", "… are offline", or "no enabled ComfyUI server is
  configured for Video generation". A server that drops a connection is skipped
  for 15 seconds before it is probed again.
- **Files**: results are read straight from the server's output folder when
  this machine can reach it, otherwise they are downloaded from the server.
  Input images are copied into its input folder when that is reachable, or
  uploaded through its API.
- **Cancel and resume**: a queue item remembers its server and prompt id, so
  cancelling a shot stops only its own render, and an item still rendering
  after a backend restart is picked up again instead of starting over.

### 3. Image Generation Configuration

```python
# Image generation mode: "gemini", "comfyui", "geminiweb" or "flow"
IMAGE_GENERATION_MODE = "comfyui"

# Active image workflow (for ComfyUI mode; must exist in IMAGE_WORKFLOWS)
IMAGE_WORKFLOW = "krea2_reference"

# Default negative prompt for ComfyUI image generation
DEFAULT_NEGATIVE_PROMPT = "blurry, low quality, distorted, deformed, ..."

# Number of images to generate per shot (with different seeds)
IMAGES_PER_SHOT = 1

# Output directory for generated images
IMAGES_OUTPUT_DIR = "output/generated_images"

# Image aspect ratio (options: "1:1", "16:9", "9:16", "4:3", "3:4")
IMAGE_ASPECT_RATIO = "16:9"

# Image resolution (options: "512", "1024", "1280", "2048")
IMAGE_RESOLUTION = "2048"
```

#### Image Workflows

ComfyUI image workflows are **auto-discovered** from `workflow/image/` — every
`*.json` becomes an entry in `IMAGE_WORKFLOWS`, with its node IDs detected from
title tags (`[positive]`, `[negative]`, `[ksampler]`, `[vae]`, `[save]`;
IPAdapter flows use `[reference]` / `[ipadapter]`) or class-type heuristics. The
repo ships Flux, Flux 2, Krea 2 reference, HiDream, Z-Image Turbo and IPAdapter
(Then/Now) workflows.

**To add a workflow:**

1. Create your ComfyUI workflow and save it (API format preferred) to `workflow/image/`
2. Optionally title-tag its nodes so detection is exact
3. Restart the web UI — pick it in the new-project dialog, or set the default:

```bash
# .env
IMAGE_WORKFLOW=krea2_reference
```

**Modes:**

- `gemini`: Gemini API image generation
- `comfyui`: ComfyUI with the selected workflow
- `geminiweb`: browser automation of `gemini.google.com` (no API key)
- `flow`: browser automation of `flow.google.com` — see [Flow Image](../features/FLOW_IMAGE.md)

**Aspect Ratios:**

- `16:9`: Widescreen landscape (1920x1080, 1280x720, etc.)
- `9:16`: Portrait vertical (1080x1920, 720x1280, etc.)
- `1:1`: Square (1024x1024, 512x512, etc.)
- `4:3`: Standard landscape
- `3:4`: Standard portrait

### 4. Video Generation Configuration

```python
# Default video length per shot (in seconds)
DEFAULT_SHOT_LENGTH = 5.0

# Maximum number of shots to generate (for testing)
# Set to 0 for no limit
DEFAULT_MAX_SHOTS = 0

# Video framerate (fps)
VIDEO_FPS = 16

# Target total video length (in seconds)
TARGET_VIDEO_LENGTH = None

# Movie dialogue layer: share of a film's running time filled with spoken
# words (dialogue = lip-synced character speech, narration = voice-over).
# 0.40 is about 60 dialogue words per screen minute.
MOVIE_DIALOGUE_SHARE = 0.40
MOVIE_NARRATION_SHARE = 0.15

# Video rendering timeout (in seconds)
VIDEO_RENDER_TIMEOUT = 900  # 15 minutes
```

**Settings:**

- `DEFAULT_SHOT_LENGTH`: Length of each video clip in seconds
- `DEFAULT_MAX_SHOTS`: Limit shots for testing (0 = unlimited)
- `VIDEO_FPS`: Frames per second (16 recommended for Wan 2.2)
- `MOVIE_DIALOGUE_SHARE` / `MOVIE_NARRATION_SHARE`: how much of a movie's running time is spoken
  dialogue vs. narrator voice-over — see the [Movie Dialogue Layer](../features/MOVIE_DIALOGUE.md)
- `VIDEO_RENDER_TIMEOUT`: Maximum wait time for video rendering

### 5. Camera-to-LoRA Mapping

```python
LORA_NODES = [
    {"HIGH_NOISE_LORA_NODE_ID": "128", "LOW_NOISE_LORA_NODE_ID": "127"},
    {"HIGH_NOISE_LORA_NODE_ID": "130", "LOW_NOISE_LORA_NODE_ID": "131"},
    {"HIGH_NOISE_LORA_NODE_ID": "132", "LOW_NOISE_LORA_NODE_ID": "133"},
    {"HIGH_NOISE_LORA_NODE_ID": "134", "LOW_NOISE_LORA_NODE_ID": "135"},
]

CAMERA_LORA_MAPPING = {
    "drone": {
        "high_noise_lora": "wan22-video8-drone-16-sel-2.safetensors",
        "low_noise_lora": "",
        "trigger_keyword": "drone footage aerial",
        "strength_low": 0.7,
        "strength_high": 0.9
    },
    # ... more camera types
}
```

**See Also:** [Camera LoRA Guide](../guides/CAMERA_LORA_GUIDE.md)

### 6. Director Configuration

```python
# Default story generation director
STORY_DIRECTOR = "default"

# Default shots director (for image and motion prompts)
SHOTS_DIRECTOR = "default"
```

**Directors** are prompt templates stored as `.md` files under `directors/story/`
and `directors/shots/` (with subdirectory families such as `asmr/`,
`documentary/`, `movie/`, `then_vs_now/`, `cameras/`, `styles/`). They are
selected per project in the new-project dialog and can be created on the
Directors page.

### 7. Narration/TTS Configuration

```python
# Whether to generate narration for videos
GENERATE_NARRATION = False

# TTS method: "comfyui", "local" (edge-tts), or "elevenlabs"
TTS_METHOD = "local"
```

**TTS Methods:**

- `local`: Edge TTS (free, no API key needed)
- `comfyui`: ComfyUI TTS workflow
- `elevenlabs`: ElevenLabs API (requires API key)

**TTS Workflows (`workflow/voice/`):** With `TTS_METHOD = "comfyui"`, TTS
workflows are auto-discovered from `workflow/voice/*.json` (like sound FX and
music workflows). Tag the text input node `[tts_text]` and the save node
`[audio_out]` in ComfyUI; without tags the loader falls back to heuristics
(a node with a string `text` input, and `SaveAudio*`/`PreviewAudio*` for the
output). A `[seed]` tag (or any node with a `seed` input) enables sticky
TTS seeds — for Drama3 the seed picks the voice, so a stable seed reproduces
the same voice. Pick the workflow via `TTS_WORKFLOW` (or the Configuration
page's "TTS Workflow" dropdown shown for the ComfyUI method); `default`
follows the first discovered workflow. Example: `drama3_text_to_speech`.

### 8. ElevenLabs Configuration```python
# Get your API key from: https://elevenlabs.io/app/settings/api-keys
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")

# Default voice for TTS
TTS_VOICE = "en-US-AriaNeural"

# ElevenLabs model selection
ELEVENLABS_MODEL = "eleven_multilingual_v2"

# ElevenLabs voice settings
ELEVENLABS_STABILITY = 0.5   # 0.0 to 1.0
ELEVENLABS_SIMILARITY = 0.75 # 0.0 to 1.0
```

## Helper Functions

### calculate_image_dimensions()

Calculates image width and height from aspect ratio and resolution.

```python
def calculate_image_dimensions(aspect_ratio=IMAGE_ASPECT_RATIO, resolution=IMAGE_RESOLUTION):
    """
    Returns: (width, height) as integers
    Dimensions are multiples of 8 (required by most AI models)
    """
```

**Example:**

```python
width, height = calculate_image_dimensions("16:9", "1280")
# Returns: (1280, 720)

width, height = calculate_image_dimensions("9:16", "720")
# Returns: (408, 720)
```

## Environment Variables

Most settings are read from the environment first (via `os.getenv`), so they can be
overridden in `.env` at the project root without touching `config.py`:

```bash
# .env
LLM_PROVIDER=gemini
GEMINI_API_KEY="..."            # or any provider key: OPENAI_API_KEY, ZHIPU_API_KEY, ...
IMAGE_GENERATION_MODE=comfyui
IMAGE_WORKFLOW=krea2_reference
VIDEO_WORKFLOW=wan22_workflow
COMFY_URL=http://127.0.0.1:8188
```

The Web UI's **Configuration** page edits `.env` for you (API keys, provider/model,
ComfyUI servers, generation limits, TTS settings, …). API keys can be stored
encrypted in `.env` — see the [Security Guide](../reference/SECURITY_GUIDE.md).

## Common Configuration Tasks

### Change Image Aspect Ratio

```python
# In config.py (or .env)
IMAGE_ASPECT_RATIO = "9:16"  # Portrait for TikTok/Reels
IMAGE_RESOLUTION = "1280"    # Height for portrait → 720x1280
```

### Increase Video Length

```python
# In config.py
DEFAULT_SHOT_LENGTH = 10.0  # 10 seconds per shot
```

### Limit Shots for Testing

```python
# In config.py
DEFAULT_MAX_SHOTS = 3  # Only generate first 3 shots
```

### Switch to ComfyUI Image Generation

```python
# In config.py
IMAGE_GENERATION_MODE = "comfyui"
```

### Enable Narration

```python
# In config.py
GENERATE_NARRATION = True
TTS_METHOD = "local"
TTS_VOICE = "en-US-AriaNeural"
```

## Configuration Validation

The system automatically validates dimensions and prints settings:

```
[INFO] Set video length: 5.0s (80 frames at 16fps)
[INFO] Set dimensions: 1280x720 (16:9 aspect ratio)
```

## Troubleshooting

### Invalid Dimensions

If you see dimension errors, ensure:

1. Aspect ratio uses format "W:H" (e.g., "16:9")
2. Resolution is a string number (e.g., "1280")
3. Calculated dimensions are multiples of 8

### API Key Errors

```
[ERROR] Invalid API key
```

**Solution:** Set environment variable or update in config.py:

```bash
export GEMINI_API_KEY="your_key"
```

### ComfyUI Connection Failed

```
[ERROR] Failed to connect to ComfyUI
```

**Solution:** Ensure ComfyUI is running:

```bash
# Check if ComfyUI is accessible
curl http://127.0.0.1:8188/system_stats
```

## Default Configuration

A complete default configuration is maintained in `config.py`. Create a copy for custom configurations:

```bash
cp config.py config_custom.py
```

Then modify as needed.

## See Also

- [LLM Providers](../guides/LLM_PROVIDERS.md)
- [Camera LoRA Guide](../guides/CAMERA_LORA_GUIDE.md)
- [Workflow Guide](../guides/WORKFLOW_GUIDE.md)
- [ComfyUI Image Guide](../guides/COMFYUI_IMAGE_GUIDE.md)
- [Quick Start](QUICK_START.md)

---
**Related docs:** [Setup Checklist](SETUP_CHECKLIST.md) · [Workflow Guide](../guides/WORKFLOW_GUIDE.md) · [ComfyUI Setup](../setup/COMFYUI_SETUP_CHECKLIST.md) · [📚 Index](../DOCS_INDEX.md)
