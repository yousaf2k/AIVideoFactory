# Workflow Guide

> 📚 [Docs Index](../DOCS_INDEX.md) › Guides › Workflow Guide
## Overview

The AI Video Factory follows a structured 7-step pipeline to transform ideas into fully rendered videos with narration. This guide explains each step and how to customize the workflow.

## Pipeline Steps

```
Step 1: Idea
  ↓
Step 2: Story Generation
  ↓
Step 3: Scene Graph
  ↓
Step 4: Shot Planning
  ↓
Step 4.5: Image Generation
  ↓
Step 5: Video Rendering
  ↓
Step 6: Narration (optional)
```

## Step Details

### Step 1: Idea

**Input:** Video idea (text)
**Output:** Raw idea text

The idea is the starting point for your video. It can be:

- A brief concept: "A beautiful sunset over the ocean"
- A detailed description: "An elderly woman named Anna tends her garden at sunset, remembering her late husband through the flowers they planted together"

**How to provide idea:**

Enter it in the **idea** field of the new-project dialog in the web UI.

### Step 2: Story Generation

**Input:** Idea
**Output:** Structured story with character descriptions, setting, and narrative arc
**Module:** `core/story_engine.py`
**Director:** a story template from `directors/story/` (e.g. `documentary/default.md`), selected in the new-project dialog

The story is expanded into a full narrative including:

- **Title**: Video title
- **Logline**: One-sentence summary
- **Characters**: Character descriptions with physical details
- **Setting**: Time, place, atmosphere
- **Story Arc**: Beginning, middle, end structure
- **Themes**: Key themes and motifs

**Output file:** `output/projects/{project}/story.json`

### Step 3: Scene Graph

**Input:** Story
**Output:** Visual scene breakdown with characters, locations, and visual elements

The scene graph organizes the story into visual scenes:

- **Scene Number**: Sequential scene identifier
- **Location**: Where the scene takes place
- **Characters Present**: Who appears in the scene
- **Key Visual Elements**: Important objects, lighting, mood
- **Time of Day**: Lighting conditions
- **Action Summary**: What happens visually

**Output file:** `output/projects/{project}/scene_graph.json`

### Step 4: Shot Planning

**Input:** Story + Scene Graph
**Output:** Detailed shot list with camera movements and prompts
**Module:** `core/shot_planner.py`
**Director:** a shots template from `directors/shots/` (e.g. `base/base_shots_standard.md`), selected in the new-project dialog

Shots are planned with complete specifications:

- **Shot Number**: Sequential shot identifier
- **Scene**: Which scene this shot belongs to
- **Image Prompt**: Detailed description for image generation
- **Motion Prompt**: Camera movement and action description
- **Camera**: Camera type(s) for LoRA selection
- **Duration**: Length of shot in seconds

**Camera types include:** static, pan, dolly, zoom, orbit, tracking, drone, arc, walk (and combinations)

**Output file:** `output/projects/{project}/shots.json`

### Step 4.5: Image Generation

**Input:** Shot list
**Output:** Generated images for each shot
**Module:** `core/image_generator.py`
**Modes:** Gemini API or ComfyUI (Flux/SDXL)

Images are generated from the image prompts:

- **Multiple variations**: Generate multiple images per shot with different seeds
- **Consistent style**: All images use same model and settings
- **Organized output**: Named as `shot_001_001.png`, `shot_001_002.png`, etc.

**Output directory:** `output/projects/{project}/images/`

**Configuration:**

```python
# In config.py (or .env)
IMAGE_GENERATION_MODE = "comfyui"  # "gemini", "comfyui", "geminiweb", or "flow"
IMAGE_WORKFLOW = "krea2_reference" # active ComfyUI image workflow
IMAGES_PER_SHOT = 1                # Number of variations
IMAGE_ASPECT_RATIO = "16:9"
IMAGE_RESOLUTION = "2048"
```

### Step 5: Video Rendering

**Input:** Generated images + Shot specifications
**Output:** Rendered video clips
**Module:** `core/comfy_client.py`
**Workflow:** ComfyUI Wan 2.2 workflow

Videos are rendered by:

1. Loading each image into ComfyUI
2. Injecting motion prompt (enhanced with camera trigger keywords)
3. Loading camera-specific LoRAs
4. Rendering with Wan 2.2 video model
5. Saving output video

**Output directory:** `output/projects/{project}/videos/`

**Configuration:**

```python
# In config.py (or .env)
DEFAULT_SHOT_LENGTH = 5.0      # Seconds per shot
VIDEO_FPS = 16                 # Frames per second
VIDEO_RENDER_TIMEOUT = 900    # Max wait time (15 min)
```

**Multi-Camera LoRA System:**

- Each shot can have multiple cameras: `"drone, orbit"` or `["dolly", "zoom"]`
- Cameras are assigned sequentially to LORA_NODES pairs
- Trigger keywords are appended to motion prompts

**See:** [Camera LoRA Guide](CAMERA_LORA_GUIDE.md)

### Step 6: Narration (Optional)

**Input:** Story + Shot list
**Output:** Narration audio track
**Module:** `core/narration_generator.py`
**TTS:** Local (Edge TTS), ComfyUI, or ElevenLabs

Narration is generated from the story:

- **Narration script**: Text narration based on story and scenes
- **Voice synthesis**: Convert script to audio using TTS
- **Timing**: Sync narration with video timing

**Output directory:** `output/projects/{project}/narration/`

**Configuration:**

```python
# In config.py
GENERATE_NARRATION = False
TTS_METHOD = "local"           # "local", "comfyui", or "elevenlabs"
TTS_VOICE = "en-US-AriaNeural"
```

## Project Management

### Project Structure

Each video generation creates a project:

```
output/projects/project_YYYYMMDD_HHMMSS/
├── project_YYYYMMDD_HHMMSS_meta.json
├── story.json
├── shots.json
├── images/
│   ├── shot_001_001.png
│   ├── shot_002_001.png
│   └── ...
├── videos/
│   ├── shot_001.mp4
│   ├── shot_002.mp4
│   └── ...
├── narration/
│   ├── narration.txt
│   └── narration.mp3
└── music/
```

### Project Tracking

The project's meta file tracks progress:

```json
{
  "project_id": "project_20260210_174844",
  "idea": "A beautiful sunset over the ocean",
  "status": "completed",
  "steps": { "story": true, "scene_graph": true, "shots": true, "images": true, "videos": true },
  "total_shots": 5,
  "images_generated": 5,
  "videos_rendered": 5,
  "start_time": "2026-02-10T17:48:44",
  "end_time": "2026-02-10T18:15:30"
}
```

## Execution Modes

In the web UI, each stage runs from the project page — generate the story, then scenes, then shots, then images and videos. You can review and edit the output of each step (story text, scene list, shot prompts) before continuing, or let the batch generation run everything through the queue with live progress and ETA.

## Regeneration

Regenerate from the project page in the web UI:

- **Regenerate images** — use the per-shot "regenerate image" button
- **Regenerate videos** — use the per-shot "regenerate video" button
- **Regenerate specific shots** — open the shot and re-run just that shot

## Customization

### Custom Directors

Create custom prompt templates in `directors/` — e.g. save a custom story prompt as `directors/story/cinematic.md`. The director is auto-discovered and appears on the **Directors page**, where you can select it for new projects.

### Custom Workflows

Modify ComfyUI workflows in `workflow/` — files are auto-discovered on startup:

```
workflow/
├── video/
│   └── wan22_workflow.json      # Main video generation (default)
├── image/
│   └── krea2_reference.json     # Image generation (default)
└── voice/
    └── tts_workflow_example.json  # Text-to-speech
```

### Workflow Discovery and Node Tags

Node IDs are **auto-detected** per workflow — there are no node-ID settings to
maintain in `config.py`. Detection uses title tags first, then class-type
heuristics:

- Video: `[prompt]`, `[image_in]`, `[video_out]`, `[seed]`, `[steps]`, `[ref_N]` (r2v reference slots; FLFI2V uses `[image_in_first]` / `[image_in_last]`)
- Images: `[positive]`, `[negative]`, `[ksampler]`, `[vae]`, `[save]`; IPAdapter flows use `[reference]` / `[ipadapter]`
- Sound FX / Music / Voice: `[seed]` on the sampler/generate node (also found
  by heuristics — any node with a `seed` / `noise_seed` input)

**Seeds**: every ComfyUI generation supports a sticky seed. The first
generation for a shot/scene rolls a random seed and stores it
(`image_seed` / `video_seed` / `soundfx_seed` / `music_seed` on the shot,
`narration_seed` / `music_seed` on the scene); regenerations reuse it so
outputs are reproducible. Generation dialogs expose a ± stepper and dice
re-roll; an explicit seed there always wins.

**Steps**: every ComfyUI generation also honours a per-workflow Steps
override. The generation dialogs show a Steps field next to the workflow
picker (when the workflow exposes an overridable steps node), pre-filled with
the value baked into the workflow JSON. Editing it saves the value per
workflow to `workflow_steps.json` (next to `.env`, machine-specific — the
workflow file itself is never modified); picking that workflow again loads
the saved value, and the small reset button restores the workflow's baked-in
value. Steps detection: a `[steps]` title tag wins; otherwise every
`KSampler` / `KSamplerAdvanced` / `BasicScheduler`-class node with a `steps`
input is a target — literal values are written in place (a two-stage Wan 2.2
graph has its `start_at_step`/`end_at_step` split rescaled proportionally),
and linked inputs are traced to the primitive feeding them (through switches,
following whichever branch the workflow's baked-in control value selects —
e.g. MiniMax H3's lightning-LoRA steps switch, so a lightning `_4s` file
defaults to 4 and a non-lightning one to 20). UI-format workflow files (saved
from the ComfyUI editor without exporting the API JSON) carry no widget
literals, so they expose no overridable steps.

To add a workflow: save it (API format preferred) into `workflow/video/` or
`workflow/image/`, tag its nodes, restart the web UI, and pick it in the
new-project dialog (or set `VIDEO_WORKFLOW` / `IMAGE_WORKFLOW` in `.env`).

## Web UI Project Options

The new-project dialog in the web UI exposes the main generation options:

- **Idea** — your video idea text
- **Story director / Shots director** — pick from the available directors
- **Max shots** — cap the number of shots
- **Shot length** — seconds per shot
- **Video / Image workflows** — choose the ComfyUI workflows to use
- **Narration** — enable TTS and pick a voice via the settings

## Error Handling

### Crash Recovery

All progress is saved per project. If the app or pipeline stops, reopen the project from the **Projects page** — incomplete projects are detected automatically and you can continue from the last completed step.

### Failed Shots

Failed video renders are tracked and can be regenerated:

- Check shot status on the project page to spot failures
- Use the per-shot "regenerate video" button to re-render only the failed shots

## Performance Optimization

### Parallel Processing

Images are generated sequentially, but you can adjust:

- `IMAGES_PER_SHOT`: More variations = longer generation time
- `DEFAULT_MAX_SHOTS`: Limit shots for faster testing

### Video Rendering

- Reduce `DEFAULT_SHOT_LENGTH` for faster renders
- Lower resolution: `IMAGE_RESOLUTION = "1024"` instead of `"2048"`
- Use faster FPS: `VIDEO_FPS = 16` (recommended for Wan 2.2)

### API Rate Limits

Gemini API has rate limits. If you hit them:

- Reduce `IMAGES_PER_SHOT`
- Reduce `DEFAULT_MAX_SHOTS`
- Add delays between requests

## Troubleshooting

### Step Fails

Check the error message and:

1. Verify API keys are set correctly
2. Ensure ComfyUI is running (for video rendering)
3. Check file permissions in `output/`
4. Review logs in project directory

### Video Rendering Hangs

If video rendering exceeds timeout:

```python
# Increase timeout in config.py (or VIDEO_RENDER_TIMEOUT in .env)
VIDEO_RENDER_TIMEOUT = 1800  # 30 minutes
```

Check ComfyUI console for errors.

### Image Generation Fails

- Ensure API key is valid (for the Gemini image mode)
- Check internet connection
- Verify `IMAGE_GENERATION_MODE` setting
- For ComfyUI mode: check ComfyUI is running and the console for errors

## See Also

- [Configuration Guide](../getting-started/CONFIGURATION.md)
- [Camera LoRA Guide](CAMERA_LORA_GUIDE.md)
- [API Reference](../reference/API_REFERENCE.md)
- [Quick Start](../getting-started/QUICK_START.md)

---
**Related docs:** [Workflow Guide](WORKFLOW_GUIDE.md) · [Configuration Guide](../getting-started/CONFIGURATION.md) · [Camera LoRA Guide](CAMERA_LORA_GUIDE.md) · [API Reference](../reference/API_REFERENCE.md) · [📚 Index](../DOCS_INDEX.md)
