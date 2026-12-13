# Ref2Video & Video Generation Types

> 📚 [Docs Index](../DOCS_INDEX.md) › Features › Ref2Video
>
> Implementation plan: [development/plans/REF2VIDEO_MODE_PLAN.md](../development/plans/REF2VIDEO_MODE_PLAN.md)

## Overview

Projects carry a standalone **video generation type setting** — the visual input strategy
for shot videos, independent of (and combinable with) the existing project types
(documentary, then-vs-now, movie, ASMR):

| Type | Name | Visual inputs | Pipeline |
| --- | --- | --- | --- |
| `i2v` | Image to Video (default) | generated first-frame image per shot | today's standard pipeline |
| `r2v` | Reference to Video | character / background / prop **reference sheets** — no first frame | MiniMax H3 Reference-to-Video |
| `t2v` | Text to Video | none — prompt only | MiniMax H3 r2v workflow with zero refs, or any no-reference workflow |

The type is a **project-level setting** (`video_generation_type` in project meta), chosen
in the new-project dialog's "Video Generation" selector and stored on `meta.json`; the
existing `ProjectType` values are unchanged. All backend logic branches on this field —
never on the project-type enum.

```bash
# Create an r2v project via the REST API (programmatic equivalent)
curl -X POST http://127.0.0.1:8000/api/projects \
  -H "Content-Type: application/json" \
  -d '{
    "idea": "A baker opens his shop at dawn",
    "video_generation_type": "r2v"
  }'

# r2v with the enhanced Singularity prompt format (also the web UI default)
curl -X POST http://127.0.0.1:8000/api/projects \
  -H "Content-Type: application/json" \
  -d '{
    "idea": "A baker opens his shop at dawn",
    "video_generation_type": "r2v",
    "r2v_mode": "singularity"
  }'

# t2v: the simplest path — prompt in, video out
curl -X POST http://127.0.0.1:8000/api/projects \
  -H "Content-Type: application/json" \
  -d '{
    "idea": "A storm over the mountains",
    "video_generation_type": "t2v"
  }'
```

## r2v Prompt Modes (Standard vs Singularity)

`r2v` projects additionally carry an **`r2v_mode`** — which full-reference prompt format
the shots director uses (and which checkpoint family renders by default):

| Mode | Shots director | Format | Default video workflow |
| --- | --- | --- | --- |
| `standard` | `base/base_shots_r2v` | six-section full-reference prompt ([Ref2VA guide](../guides/Minimax_H3_VIDEO_PROMPT_WRITING_GUIDE_ref_en.md)) | `minimax_h3_r2v` |
| `singularity` | `base/base_shots_r2v_singularity` | enhanced `id` + six-section prompt per the [Singularity specification](../guides/MiniMax_H3_Singularity_Prompt_Writing_Specification_Enhanced_EN.md) | `minimax_h3_r2v_singularity_v20_4s` (falls back to any `minimax_h3_r2v_singularity*`, then `minimax_h3_r2v`) |

- **Singularity** prompts keep the six named sections (so the composer's structural
  validation and voice-text embedding work unchanged) but add the enhanced writing rules:
  action chains (preparation → trigger → contact → recovery), five-element camera specs,
  VFX as trigger + form + motion + consequence, physical feedback, observable
  lighting/material behavior, micro-acting, and cross-shot continuity/damage carry-forward.
- Mode is set at creation (`r2v_mode` on create/update requests; web UI "Reference Mode"
  sub-select, defaulting to **Singularity**) and stored on `meta.json`. Projects without
  the field (pre-Singularity) resolve to `standard`.
- Changing the mode swaps the sibling r2v base director on replan; rendering then targets
  the matching checkpoint family unless a workflow was chosen explicitly.
- The Singularity workflows differ from the standard r2v ones **only in the UNET
  checkpoint** (`Minimax-h3_Singularity_ref2va_v2_pruned_int8` for the `v20` variants,
  `..._v1.3_Pruned_w4a8` for `v13`); the `_4s`/`_8s` suffix is the usual steps preset.

## r2v Pipeline

```
Idea → Story → Scene Graph → Shots (r2v director)
                          ↓
   Character sheets (8-view)  +  Scene backgrounds  +  Prop sheets   (once each, idempotent)
                          ↓
   sync_shot_video_refs: attach refs to shots in priority order
   (characters → scene background → props, capped at 9 image slots)
                          ↓
   MiniMax H3 Reference-to-Video per shot (NO first-frame image)
                          ↓
   video with native audio (dialogue, SFX, music — all authored in the prompt)
```

- **Shot prompts** use the MiniMax H3 **full-reference format** (six sections:
  `subject_definitions`, `summary`, `retention_analysis`, `detailed_description`,
  `overall_soundscape`, `non_diegetic_music`) — see the
  [Ref2VA guide](../guides/Minimax_H3_VIDEO_PROMPT_WRITING_GUIDE_ref_en.md). Prompts are
  capped at 7000 characters (validated + LLM-repaired).
- **Shots directors**: `base/base_shots_r2v` (r2v standard), `base/base_shots_r2v_singularity`
  (r2v singularity) and `base/base_shots_t2v` (t2v) — enforced for r2v/t2v projects in the
  web UI: the unset default, the I2VA `base/base_shots_standard` base, or a
  sibling r2v base is swapped for the format-correct one (camera/style/context packs are
  kept); other explicit directors pass through unchanged.
- **`<Picture N>` convention**: references attach characters-first, then the scene
  background, then props; the composer prunes citations for refs the 12-file/9-slot budget
  dropped and embeds each character's **voice text** verbatim so voices stay consistent
  across separately generated clips.
- **Voice IDs**: characters carry `voice: {type: "text"|"audio", text: "...", ref: "..."}`, or —
  what the story directors write — a `voice_type` string (used when `voice.text` is absent). The
  text voice is embedded in every shot prompt **where someone speaks** (an audio voice additionally
  references a sample asset — timbre anchor — used by the pipeline once the node's audio inputs
  land); silent shots are left unchanged.
- **Dialogue**: movie scenes carry scripted lines (`dialogue: [{speaker, line, delivery}]`) that the
  shot planner must speak verbatim — see the [Movie Dialogue Layer](MOVIE_DIALOGUE.md).
- **Workflow**: `workflow/video/minimax_h3_r2v.json` wires 9 tagged `[ref_0..8]`
  reference slots; unfilled slots are simply omitted from the submission. The `Ns` suffix
  in H3 workflow filenames = N sampling **steps** (speed/quality preset), never seconds.
- r2v/t2v require the ComfyUI engine (`VIDEO_GENERATION_MODE=comfyui`).

## What each piece is

- **Character sheet** — one 8-view identity image per character (4 full-body + 4 face
  close-ups), `images/` dir, stored at `characters[].character_reference_image_path`.
  Optional per-character **expression sheet** (6-expression grid) as an identity anchor for
  close-ups.
- **Character sheet variants** — alternate looks per character (outfits, weapon states),
  `characters[].variants[]` with `name`/`image_prompt`/`reference_image_path`/`scenes`.
  A variant **replaces** the base sheet in the character's `<Picture>` slot (never adds one):
  `sync_shot_video_refs` picks, per shot character — (1) a manual override in
  `shot.character_variants` (`{character name: variant name}`, editable per shot in the
  references dialog), (2) else the variant whose `scenes` list contains the shot's scene,
  (3) else the base sheet. Files version per variant (`shot_000_var_<name>_001.png`);
  generate/upload/asset-pick accept `variant_name` (API `generate-reference`, `upload-reference`,
  `use-asset`); `DELETE /characters/{idx}/variants/{name}` removes the entry. The shot planner
  lists each variant (with its scene assignment) in the STORY CHARACTERS block so shot
  descriptions match the attached look.
- **Background sheet** — one environment image per scene (no characters), `backgrounds/`
  dir, `scenes[].background_image_path`.
- **Prop sheet** — one product-style image per story prop (`props[]` in story.json with
  `name/category/image_prompt/owner`), `references/` dir, `props[].reference_image_path`;
  queue type `PROP_IMAGE`, API `POST /api/projects/{id}/stories/props/{idx}/generate-reference`.
- **Reference attachment** — `ProjectManager.sync_shot_video_refs()` fills each shot's
  `reference_asset_ids` in priority order (r2v projects only; supersedes the character-ref
  sync there; manual refs preserved; idempotent). Shot character/prop names resolve tolerantly
  against the story cast (`core.character_matching` — short forms like "Chi She" attach to
  "Chi She (Red Snake)") and are canonicalized to the story spelling on the shot. The shot
  planner likewise canonicalizes scene cast strings to story display names before planning,
  so shots come back naming characters exactly as the story cast does.

## Sheet prompt templates

Reference-sheet prompts (character / prop / background) can come from **system prompt
templates** stored in the committed repo-root `templates/` folder — `Character Sheets/`,
`Props/`, `Backgrounds/`, plus `Shared/` for reusable fragments. The Reference Style
(styles.json) dropdown on these generation dialogs is **replaced** by the template system;
styles.json remains only for the ShotGrid r2v video-batch dropdown.

- **Format**: `.md` files, name = filename stem. Placeholders: `{name}` and `{description}`
  auto-fill from the character/prop/scene at generation time; `{Field:Name:Value|Name2:Value2}`
  renders a dropdown where each **Name** is the option label and each **Value** fills the
  prompt (plain `{field:opt|opt}` options are their own value; any other `{field}` renders a
  text input). Dropdowns default to their first option's value and include a **None** entry
  that strips the placeholder; leftover fields are stripped on headless (batch) generation.
- **`Shared/Styles.md`** is an option-template carrying the migrated styles.json entries as
  `{Style:<Name>:<full style text>|...}` Name:Value options; templates inline it with
  `{@Shared/Styles}` (recursive inlining, cycle-safe — same semantics as the asset-template
  `{@Ref}` composition).
- **Selection**: the character/prop/background Generate dialogs and the batch-generate image
  step show a **Sheet Template** dropdown ("Built-in (project default)" + templates); the
  dialog renders each template's fields for filling and previews the final prompt. The
  backend `render_sheet_template()` renders the same result server-side (`template` +
  `template_values` on the generate/queue payloads).
- **Assets integration**: system templates appear inside the asset **Templates** category as
  a virtual **Templates → System** sub-tree (`Templates/System/Character Sheets` etc.), browsed
  and edited with the same text-asset editor as user templates (refs are
  `sys/{kind}/{name}`, routed to `core/sheet_templates.py` in the assets endpoints). Files are
  committed to source control and re-read on every call — edits apply without a restart.
- **Background styles** (legacy): `styles.json` entries also live on as
  `templates/Shared/Styles.md` (the `{Style:...}` option template above); `styles.json` itself
  remains only for the ShotGrid r2v video-batch style dropdown (`GET /api/config/styles`,
  `apply_background_style()` helper still honored by the API).

## Web API additions

- `CreateProjectRequest` / `UpdateProjectRequest`: `video_generation_type` (`t2v| i2v| r2v`)
  and `r2v_mode` (`standard` | `singularity`, r2v only) — standalone validated fields;
  existing project types are untouched and any type can run any video generation type.
- Batch generation for r2v queues **reference sheets first** (characters → backgrounds →
  props); video items don't wait on images, and an explicit batch image request is honored
  (parity with single-shot generation).
- Single-shot video generation works without an image in r2v/t2v projects.
- **Background styles**: `styles.json` (repo root) holds named `name`/`style` pairs served by
  `GET /api/config/styles` (re-read per call — edits apply without a restart). The story tab's
  scene-background manager and the r2v batch-images modal offer a style dropdown; the selected
  style text is appended to the **end** of the background prompt at generation time
  (`background_style` request/queue field, `apply_background_style()` helper).
- **Background prompt comes from `set_prompt`**: the story directors' shared schema
  (`directors/story/_base/base_story_format.md`) has the story LLM write a detailed environment
  description into each scene's `set_prompt` (location stays a short setting name). Background
  sheets build from `set_prompt` (`background_base_text()`; `location` is the fallback for
  stories generated before the field existed). The per-scene sheet template and the batch
  sheet queue both use it — batch items carry no `prompt_override`, which used to replace the
  built prompt with the raw location.

## Regeneration

In r2v/t2v projects the image precondition for video generation is relaxed: regenerate any
shot's video directly from its shot card, or queue videos in batch from the generation
panel — shots without images render fine.

## Related docs

- [Ref2VA prompt guide](../guides/Minimax_H3_VIDEO_PROMPT_WRITING_GUIDE_ref_en.md)
- [Singularity prompt specification](../guides/MiniMax_H3_Singularity_Prompt_Writing_Specification_Enhanced_EN.md)
- [Base prompt guide (T2VA/I2VA)](../guides/Minimax_H3_VIDEO_PROMPT_WRITING_GUIDE_base_en.md)
- [Configuration reference](../getting-started/CONFIGURATION.md)
- [Implementation plan](../development/plans/REF2VIDEO_MODE_PLAN.md)
