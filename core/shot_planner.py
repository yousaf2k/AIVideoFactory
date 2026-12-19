"""
Shot Planner - Plan cinematic shots using LLM directors.
"""
from core.llm_engine import get_provider
from core.director_loader import load_director_prompt
from core.logger_config import setup_director_logger
from core.log_decorators import log_director_call
from core.character_matching import canonicalize_scene_cast, resolve_character_name
from core.scene_ids import next_scene_id
from core.dialogue import (SPEECH_FIT_SHARE, character_voice, format_dialogue,
                           scene_dialogue, shot_dialogue, speaking_seconds,
                           unplaced_dialogue)
import json
import math
import re
from config import (DEFAULT_SHOTS_PER_SCENE, MIN_SHOTS_PER_SCENE, MAX_SHOTS_PER_SCENE,
                    LLM_PROVIDER, get_llm_tuning,
                    DEFAULT_SHOT_LENGTH, MIN_SHOT_DURATION, MAX_SHOT_DURATION,
                    VIDEO_PROMPT_CUT_MARGIN_SECONDS)
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
import uuid


# Get logger for director operations
logger = setup_director_logger(__name__)

# Timing instruction appended to shot planning prompts so that timestamped
# cuts in video_prompt stay within each shot's rendered clip duration
VIDEO_PROMPT_TIMING_INSTRUCTION = (
    "VIDEO PROMPT TIMING: Each shot is rendered as a single video clip whose length is the "
    "shot's \"duration\" field in seconds. All timestamped cuts in video_prompt must be "
    "strictly increasing and fit inside that duration, leaving at least "
    f"{VIDEO_PROMPT_CUT_MARGIN_SECONDS} seconds before the end (format MM:SS.mmm)."
)

# Per-shot clip duration instruction: the LLM chooses each clip length so
# pacing matches the action instead of a fixed default

# r2v/t2v projects render from attached reference sheets instead of a
# first-frame image, so their video prompts must come from the format-specific
# base directors — an I2VA prompt has no subject_definitions, leaving
# characters named but never described (their look only exists in
# image_prompt, which r2v never renders).
_STANDARD_SHOTS_BASE = "base/base_shots_standard"
_R2V_SHOTS_BASE = "base/base_shots_r2v"
_R2V_SINGULARITY_SHOTS_BASE = "base/base_shots_r2v_singularity"
_REF_SHOTS_BASE_DIRECTORS = {"r2v": _R2V_SHOTS_BASE, "t2v": "base/base_shots_t2v"}

# MiniMax H3 r2v workflow aliases: the standard checkpoint and the Singularity
# variants (differ only in the loaded UNET). Preferred Singularity alias first;
# any other minimax_h3_r2v_singularity* workflow is an acceptable fallback.
DEFAULT_R2V_VIDEO_WORKFLOW = "minimax_h3_r2v"
DEFAULT_R2V_SINGULARITY_VIDEO_WORKFLOW = "minimax_h3_r2v_singularity_v20_4s"
_SINGULARITY_WORKFLOW_PREFIX = "minimax_h3_r2v_singularity"


def normalize_r2v_mode(r2v_mode):
    """Clamp an r2v prompt mode to 'standard' or 'singularity'.

    Unknown/unset values (including pre-Singularity projects with no stored
    mode) resolve to 'standard'.
    """
    return "singularity" if str(r2v_mode or "").strip().lower() == "singularity" else "standard"


def _ref_shots_base(video_generation_type, r2v_mode=None):
    """Format-correct shots base for a visual input strategy (None for i2v).

    r2v projects further split by prompt mode: 'singularity' plans with the
    enhanced Singularity base, everything else with the standard r2v base.
    """
    base = _REF_SHOTS_BASE_DIRECTORS.get((video_generation_type or "i2v").lower())
    if base == _R2V_SHOTS_BASE and normalize_r2v_mode(r2v_mode) == "singularity":
        return _R2V_SINGULARITY_SHOTS_BASE
    return base


def effective_r2v_video_workflow(r2v_mode, video_workflows):
    """Best available MiniMax H3 r2v workflow alias for the project's r2v mode.

    Singularity mode prefers the v2.0 Singularity checkpoint, then any other
    Singularity variant; with none installed it falls back to the standard
    r2v workflow (the prompts stay valid, only the tuned weights are lost).
    Returns None when no r2v workflow is available at all.
    """
    aliases = set(video_workflows or {})
    if normalize_r2v_mode(r2v_mode) == "singularity":
        if DEFAULT_R2V_SINGULARITY_VIDEO_WORKFLOW in aliases:
            return DEFAULT_R2V_SINGULARITY_VIDEO_WORKFLOW
        fallbacks = sorted(a for a in aliases if a.startswith(_SINGULARITY_WORKFLOW_PREFIX))
        if fallbacks:
            return fallbacks[0]
    return DEFAULT_R2V_VIDEO_WORKFLOW if DEFAULT_R2V_VIDEO_WORKFLOW in aliases else None


def effective_shots_director(shots_director, video_generation_type="i2v", r2v_mode=None):
    """Resolve the shots director against a project's visual input strategy.

    For r2v/t2v projects, replaces the unset default or the I2VA standard
    base with the matching format-correct base while keeping any
    camera/style/context packs appended after it; any other explicit
    director is left untouched. A stored sibling r2v base is also swapped
    so changing the project's r2v mode re-targets the matching base.
    """
    base = _ref_shots_base(video_generation_type, r2v_mode)
    if not base:
        return shots_director
    parts = [p.strip() for p in str(shots_director or "").split(",") if p.strip()]
    swappable = {"default", _STANDARD_SHOTS_BASE, _R2V_SHOTS_BASE, _R2V_SINGULARITY_SHOTS_BASE}
    if not parts or parts[0] in swappable:
        parts = [base] + parts[1:]
    return ", ".join(parts)

def normalize_shot_duration_cap(max_shot_duration=None):
    """Clamp a per-project max shot duration onto the supported range.

    None (or an unusable value) means "no project-level cap" and yields
    MAX_SHOT_DURATION; anything larger is clipped to it, anything below
    MIN_SHOT_DURATION is raised to it.
    """
    if max_shot_duration is None:
        return float(MAX_SHOT_DURATION)
    try:
        cap = float(max_shot_duration)
    except (TypeError, ValueError):
        return float(MAX_SHOT_DURATION)
    return max(float(MIN_SHOT_DURATION), min(float(MAX_SHOT_DURATION), cap))


def get_shot_duration_instruction(max_shot_duration=None):
    """PER-SHOT CLIP DURATION instruction worded for the project's cap.

    The duration bands scale with the cap so a 5s project (e.g. fixed-length
    Wan 2.2 renders) never gets offered the 8-15s multi-beat band.
    """
    cap = normalize_shot_duration_cap(max_shot_duration)
    bands = f"quick reactions or inserts 1-3s, standard beats 4-{cap:g}s"
    if cap >= 8:
        bands += f", complex multi-beat sequences 8-{cap:g}s"
    return (
        f"PER-SHOT CLIP DURATION: Give every shot a \"duration\" field - the rendered clip length "
        f"in seconds, between {MIN_SHOT_DURATION} and {cap:g}. Choose it from the "
        f"action's natural length: {bands}. The durations of the shots in each scene "
        f"should sum to approximately that scene's duration. Never exceed {cap:g} seconds."
    )


# Default (uncapped) variant, kept for callers/importers that have no cap
SHOT_DURATION_INSTRUCTION = get_shot_duration_instruction()

# Multi-shot clips: longer clips should be split into timestamped sub-shots
SUB_SHOT_INSTRUCTION = (
    "MULTI-SHOT CLIPS: A video_prompt may split its clip into timestamped sub-shots "
    "([Shot 2] At 00:04.500, the camera cuts to...). Clips of 6 seconds or more SHOULD contain "
    "2-3 sub-shots whenever the action has multiple distinct beats, viewpoints or moments; "
    "clips under 6 seconds stay a single sub-shot ([Shot 1] only). Every cut must introduce "
    "new information (subject, space, viewpoint or time); use camera motion for small "
    "framing changes."
)


def extract_scene_durations(scenes):
    """Collect (scene_id, seconds) for scenes that carry a duration field.

    Supports both scene_length and scene_duration spellings; scenes without a
    positive duration are skipped (the planner leaves their shot count free).
    Uses each scene's stored scene_id label ('1', '2', ... for new projects)
    so single-scene or subset planning keeps its real scene identity; scenes
    missing a label get one filled in without renumbering the rest.
    """
    budgets = []
    for i, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        scene_len = scene.get("scene_length") or scene.get("scene_duration", 0)
        try:
            scene_len = float(scene_len or 0)
        except (TypeError, ValueError):
            scene_len = 0
        if scene_len > 0:
            sid = scene.get("scene_id")
            if sid is None:
                # Label only: fill it so every budget carries a stable id
                sid = next_scene_id(scenes)
                scene["scene_id"] = sid
            budgets.append((sid, scene_len))
    return budgets


def build_scene_duration_plan(budgets, max_shot_duration=None):
    """Duration-driven shot planning instruction for scenes with durations.

    Instead of dictating a shot count per scene (which pins every clip to
    scene_length / count and forces ~5s shots), each scene gets a duration
    budget: the LLM decides how many shots the action needs and their
    individual lengths, constrained to the project's duration cap and the
    sum-to-scene-duration rule that preserves the target total runtime.

    Args:
        budgets: (scene_idx, seconds) pairs, e.g. from extract_scene_durations.
        max_shot_duration: Project-level cap applied to every shot.

    Returns:
        (instruction_text, max_shots_cap). max_shots_cap is a safety ceiling:
        the most shots that could fit the budgets at MIN_SHOT_DURATION, so the
        max_shots truncation can never clip a duration-valid plan.
    """
    cap = normalize_shot_duration_cap(max_shot_duration)
    plan_text = "\n".join(f"  Scene {idx}: ~{scene_len:g}s total" for idx, scene_len in budgets)
    total_seconds = sum(scene_len for _, scene_len in budgets)
    safety_cap = sum(math.ceil(scene_len / MIN_SHOT_DURATION) for _, scene_len in budgets)

    instruction = f"""
SCENE SHOT PLANNING (duration budgets):
Each scene below carries a target duration. For EVERY scene, YOU decide the number of shots and each shot's "duration":
{plan_text}

Total video: ~{total_seconds:g}s across {len(budgets)} scene(s)

RULES:
- Generate shots ONLY for the scenes listed above.
- Each shot's "duration" must be between {MIN_SHOT_DURATION} and {cap:g} seconds.
- The durations of a scene's shots must sum to approximately that scene's duration above.
- Each scene MUST have at least one shot, and shots within a scene must use different camera angles (wide, close-up, detail, etc.).
- Never add padding shots just to split time; prefer fewer, longer shots when the action supports them, and short inserts only when they add new information.
"""
    return instruction, safety_cap


def is_local_provider():
    """Check if the current LLM provider must avoid parallel batch threads.

    True for genuinely local servers (Ollama, LMStudio, Strata) and for free
    community endpoints (ChatJimmy) that shouldn't be hammered with
    concurrent requests.
    """
    no_parallel_providers = ['ollama', 'lmstudio', 'strata', 'chatjimmy']
    return LLM_PROVIDER.lower() in no_parallel_providers


def build_characters_block(characters):
    """Prompt block describing the story's cast for shot planning.

    Shot prompts must name characters consistently so reference images attach
    to the right shots and identity stays stable across clips. Each
    character's speaking voice rides along so a speaking line can quote it
    verbatim - identical wording in every shot is what keeps the voice
    consistent across separately generated clips. Returns '' when the input
    carries no characters (the CLI passes a bare scene list; the web UI
    replan passes the full story).
    """
    entries = []
    for char in characters or []:
        if not isinstance(char, dict):
            continue
        name = (char.get('name') or '').strip()
        if not name:
            continue
        desc = (char.get('image_prompt') or '').strip()
        attire = (char.get('attire') or '').strip()
        if attire and attire.lower() not in desc.lower():
            desc = f"{desc} {attire}".strip()
        entry = f"- {name}: {desc}" if desc else f"- {name}"
        voice = character_voice(char)
        if voice:
            entry += f"\n  voice: {voice}"
        personality = (char.get('personality') or '').strip()
        if personality:
            entry += f"\n  personality: {personality}"
        # Alternate looks (outfits, weapon states): tell the planner which
        # scenes each applies to so shot descriptions match the reference
        # sheet that gets attached there
        for v in char.get('variants') or []:
            if not isinstance(v, dict):
                continue
            v_name = (v.get('name') or '').strip()
            v_desc = (v.get('image_prompt') or '').strip()
            if not v_name:
                continue
            v_scenes = v.get('scenes') or []
            scene_note = f" (scenes {', '.join(str(s) for s in v_scenes)})" if v_scenes else ""
            look = f": {v_desc}" if v_desc else ""
            entry += f"\n  variant '{v_name}'{scene_note}{look}"
        entries.append(entry)
    if not entries:
        return ""
    return (
        "STORY CHARACTERS — refer to them by these exact names and keep each "
        "character's appearance consistent with the description. Wherever a "
        "character speaks in a shot, copy their \"voice\" description VERBATIM. "
        "For every shot, also return a 'characters' field listing the names of "
        "the characters visible in that shot (empty list or omitted when none "
        "appear):\n"
        + "\n".join(entries) + "\n\n"
    )


def build_props_block(props):
    """Prompt block describing the story's recurring props for shot planning.

    Shot prompts (especially r2v/t2v) reference recurring props by exact name
    so reference sheets attach reliably and prop appearance stays consistent
    across clips. Returns '' when the input carries no props.
    """
    entries = []
    for prop in props or []:
        if not isinstance(prop, dict):
            continue
        name = (prop.get('name') or '').strip()
        if not name:
            continue
        desc = (prop.get('description') or '').strip()
        img_prompt = (prop.get('image_prompt') or '').strip()
        if img_prompt and img_prompt.lower() not in desc.lower():
            desc = f"{desc} — {img_prompt}" if desc else img_prompt
        entry = f"- {name}: {desc}" if desc else f"- {name}"
        entries.append(entry)
    if not entries:
        return ""
    return (
        "STORY PROPS — refer to recurring props by these exact names in each "
        "shot's 'props' list and keep their appearance consistent across shots:\n"
        + "\n".join(entries) + "\n\n"
    )


def _scene_outline_entry(scene, is_target=False, include_dialogue=False):
    """Format one scene concisely for the read-only FULL SCENE OUTLINE."""
    sid = scene.get("scene_id")
    header = f"Scene {sid}"
    scene_name = str(scene.get("scene_name") or "").strip()
    if scene_name:
        header += f" ({scene_name})"
    dur = scene.get("scene_length") or scene.get("scene_duration")
    try:
        dur_val = float(dur) if dur is not None else 0
    except (TypeError, ValueError):
        dur_val = 0
    if dur_val > 0:
        header += f" [~{dur_val:g}s]"
    header += " [TARGET — GENERATE SHOTS FOR THIS SCENE]" if is_target else " [context only]"

    parts = []
    for key, label in (
        ("location", "Location"),
        ("characters", "Characters"),
        ("action", "Action"),
        ("emotion", "Emotion"),
        ("narration", "Narration"),
    ):
        val = scene.get(key)
        if isinstance(val, list):
            val = ", ".join(str(v).strip() for v in val if str(v).strip())
        else:
            val = str(val or "").strip()
        if val:
            parts.append(f"  {label}: {val}")

    if include_dialogue and not is_target:
        lines = scene_dialogue(scene)
        if lines:
            formatted = "; ".join(
                f"{e.get('speaker', 'Speaker')}: \"{e.get('line', '')}\""
                for e in lines
            )
            parts.append(f"  Dialogue (other scene, do NOT speak in target): {formatted}")

    return "\n".join([f"- {header}"] + parts)


def build_story_context_block(story, all_scenes=None, target_scene_ids=None,
                              include_master_script=True):
    """Build a read-only whole-story context block for shot planning prompts.

    Ensures every shot-planning LLM call — batched, single-batch, or single-scene
    replan — sees the overarching story: title, visual style, synopsis, total
    duration, aspect ratio, master script, and (when planning a subset of the
    story's scenes) a complete scene-by-scene outline marking which scene(s)
    belong to the current batch.

    Returns '' when neither story metadata nor a multi-scene subset outline is
    available (e.g. a bare single-scene list with no story wrapper).
    """
    story_dict = story if isinstance(story, dict) else {}
    if all_scenes is not None:
        scenes = [s for s in all_scenes if isinstance(s, dict)]
    elif isinstance(story_dict.get("scenes"), list):
        scenes = [s for s in story_dict["scenes"] if isinstance(s, dict)]
    else:
        scenes = []

    meta_lines = []
    title = str(story_dict.get("title") or "").strip()
    if title:
        meta_lines.append(f"Title: {title}")
    style = str(story_dict.get("style") or "").strip()
    if style:
        meta_lines.append(f"Visual Style: {style}")
    description = str(story_dict.get("description") or "").strip()
    if description:
        meta_lines.append(f"Synopsis: {description}")
    total_duration = story_dict.get("total_duration")
    try:
        total_dur_val = float(total_duration) if total_duration is not None else 0
    except (TypeError, ValueError):
        total_dur_val = 0
    if total_dur_val > 0:
        meta_lines.append(f"Total Video Duration: ~{total_dur_val:g}s")
    aspect_ratio = str(story_dict.get("aspect_ratio") or "").strip()
    if aspect_ratio:
        meta_lines.append(f"Aspect Ratio: {aspect_ratio}")

    master_script = (
        str(story_dict.get("master_script") or "").strip()
        if include_master_script else ""
    )

    target_set = (
        {str(sid) for sid in target_scene_ids}
        if target_scene_ids is not None else None
    )
    # Show the scene outline whenever this call is planning a strict subset of
    # the story's scenes (batched planning or per-scene replan), so the model
    # sees what precedes and follows the target scene(s) without duplicating
    # the full scenes JSON in single-batch mode.
    include_outline = (
        len(scenes) > 1
        and target_set is not None
        and len(target_set) < len(scenes)
    )

    if not meta_lines and not master_script and not include_outline:
        return ""

    sections = [
        "FULL STORY CONTEXT (REFERENCE ONLY — use this for visual, thematic, "
        "and narrative continuity across the entire video; generate shots ONLY "
        "for the TARGET SCENE(S) listed below):"
    ]
    if meta_lines:
        sections.append("\n".join(meta_lines))

    if master_script:
        sections.append(
            "MASTER SCRIPT (read-only full story script for tone and narrative "
            "arc; when scenes carry scripted dialogue, speak ONLY the lines in "
            "the TARGET SCENE(S)'s \"dialogue\" array — never copy lines from "
            "other scenes):\n"
            + master_script
        )

    if include_outline:
        outline_lines = [
            _scene_outline_entry(
                s,
                is_target=(str(s.get("scene_id")) in target_set),
                include_dialogue=(not master_script),
            )
            for s in scenes
        ]
        sections.append(
            f"FULL SCENE OUTLINE ({len(scenes)} scenes total — REFERENCE ONLY; "
            "generate shots ONLY for scene(s) marked [TARGET]):\n"
            + "\n".join(outline_lines)
        )

    return "\n\n".join(sections) + "\n\n"


# Dialogue rules for batches whose scenes carry scripted lines. Without them
# the planner wrote pure action prompts and the screenplay's lines never
# reached the clips.
DIALOGUE_INSTRUCTION = (
    "SCRIPTED DIALOGUE (lip-synced speech, generated by the video model):\n"
    "Scenes below may carry a \"dialogue\" array: the exact lines spoken in that "
    "scene, in playing order ({speaker, line, delivery}).\n"
    "- PLACE EVERY LINE: each scripted line MUST appear VERBATIM inside exactly one "
    "shot of its scene, as <d>[Language] ...</d>, in the scripted order. Never "
    "paraphrase, translate, shorten, merge away or drop a line, and do not invent "
    "extra spoken lines beyond brief interjections. Spread a long conversation "
    "across several shots.\n"
    "- FIT THE CLIP: speech runs at ~2.5 words per second; a line needs its word "
    "count / 2.5 seconds plus ~0.6s of pause. Keep a shot's total speaking time at "
    "or under 75% of its duration so action and reactions have room - lengthen the "
    "shot (up to the cap) or move lines to another shot when they do not fit. The "
    "scene's shots still sum to its duration. If the scripted lines cannot fit even "
    "then, keep every line anyway and let the speaking time exceed it - never drop "
    "or shorten a line to make it fit.\n"
    "- STAGE THE SPEAKERS: frame the speaking character on screen (medium shot or "
    "close-up) while they deliver, so their lips animate; cut to reverse angles for "
    "exchanges and give the listener a silent reaction beat. A line heard while its "
    "speaker is out of frame must be written as off-screen.\n"
    "- VOICE: at every line a character speaks, copy their \"voice\" description from "
    "STORY CHARACTERS VERBATIM - identical wording in every shot. Give each vocal "
    "source a stable (S1)/(S2) ID within the clip.\n"
    "- LANGUAGE: the [Language] tag names the language the line is written in (e.g. "
    "[Urdu], [English]); keep the line's script exactly as scripted. Write everything "
    "else in English.\n"
    "- NARRATION is the narrator's voice-over, never a character's speech: do not "
    "turn it into dialogue and never put it in an on-screen character's mouth.\n"
)


def build_dialogue_instruction(scenes_batch):
    """DIALOGUE rules for a batch ('' when none of its scenes has scripted lines,
    so narrated stories such as documentaries plan exactly as before)."""
    if not any(scene_dialogue(s) for s in scenes_batch or []):
        return ""
    return DIALOGUE_INSTRUCTION


def _speaker_voices(script, characters):
    """'NAME: voice' lines for a scene's speakers, resolved tolerantly against
    the story cast (scene speakers may use a short form of the display name)."""
    voices = {}
    for char in characters or []:
        if isinstance(char, dict) and (char.get('name') or '').strip():
            voices[char['name'].strip()] = character_voice(char)
    if not voices:
        return ""
    lines = []
    for speaker in dict.fromkeys(e.get("speaker") for e in script):
        name = resolve_character_name(speaker, list(voices)) if speaker else None
        if name and voices.get(name):
            lines.append(f"- {name}: {voices[name]}")
    return "\n".join(lines)


def _rewrite_scene_dialogue(scene, scene_shots, shots_director, max_shot_duration,
                            prompt_kind, characters, story_context=""):
    """One LLM rewrite of a scene's shots so they speak every scripted line.

    Returns the rewritten shot list (possibly empty when the rewrite is
    unusable); the caller decides whether it beats the original.
    """
    script = scene_dialogue(scene)
    payload = [
        {
            "position": i + 1,
            "duration": s.get('duration'),
            "characters": s.get('characters'),
            "camera": s.get('camera'),
            "video_prompt": s.get('video_prompt'),
        }
        for i, s in enumerate(scene_shots)
    ]
    voices = _speaker_voices(script, characters)
    prompt = f"""{get_shot_duration_instruction(max_shot_duration)}
{SUB_SHOT_INSTRUCTION}
{VIDEO_PROMPT_TIMING_INSTRUCTION}
{DIALOGUE_INSTRUCTION}
The shots below were planned for one scene of a film, but they do not speak all of the scene's scripted dialogue. Rewrite them so that EVERY scripted line is spoken.
"""
    if story_context:
        prompt += f"\n{story_context.strip()}\n"
    prompt += f"""
SCENE:
location: {scene.get('location')}
characters: {scene.get('characters')}
action: {scene.get('action')}
emotion: {scene.get('emotion')}
narration (the narrator's voice-over, never a character's speech): {scene.get('narration') or '(none)'}
scene_duration: {scene.get('scene_duration')} seconds

SCRIPTED DIALOGUE - speak every line, in this order:
{format_dialogue(script)}
"""
    if voices:
        prompt += f"""
SPEAKING VOICES (copy VERBATIM wherever the character speaks):
{voices}
"""
    prompt += f"""
CURRENT SHOTS (in order):
{json.dumps(payload, ensure_ascii=False, indent=1)}

Return a JSON array with the COMPLETE corrected list of shots for this scene in playing order. Each item is a full shot object with the same fields as the input shots: scene_id, characters, props, duration, camera, continues_from_previous, image_prompt, motion_prompt, video_prompt, soundfx_prompt, music_prompt. Requirements:
- every scripted line appears VERBATIM inside <d>[Language] ...</d> in exactly one shot, in playing order; lines a current shot already speaks keep their wording;
- the scene's shots still sum to about {scene.get('scene_duration')} seconds and no shot exceeds the clip cap;
- each video_prompt keeps the required format and the visual continuity of the scene (same setting, costumes and props).
"""
    try:
        response = get_provider().ask(prompt, response_format="application/json")
        rewritten = extract_and_repair_json(response)
    except Exception as e:
        logger.warning(f"Dialogue rewrite for scene {scene.get('scene_id')} failed: {e}")
        print(f"[WARN] Dialogue rewrite for scene {scene.get('scene_id')} failed: {str(e)[:200]}")
        return []
    if isinstance(rewritten, dict):
        rewritten = [rewritten]
    return [s for s in rewritten or []
            if isinstance(s, dict) and str(s.get('video_prompt') or '').strip()]


def _match_scene_duration(original_shots, rewritten, max_shot_duration):
    """Keep a scene's planned length across a rewrite.

    A dialogue rewrite returns the right lines but not always the right clip
    lengths (one 8s clip for a 15s scene). The returned clips are scaled to
    the scene's original total - each staying above its last sub-shot cut and
    below the clip cap - so the rewrite cannot shorten or stretch the scene.
    """
    if not rewritten:
        return
    try:
        target = sum(float(s.get("duration") or 0) for s in original_shots)
        new = [float(s.get("duration") or 0) for s in rewritten]
    except (TypeError, ValueError):
        return
    current = sum(new)
    if target <= 0 or current <= 0 or abs(current - target) < 0.5:
        return

    cap = normalize_shot_duration_cap(max_shot_duration)
    bounds = []
    for shot in rewritten:
        floor = max(MIN_SILENT_CLIP_SECONDS,
                    _last_cut(shot) + VIDEO_PROMPT_CUT_MARGIN_SECONDS)
        bounds.append((min(floor, cap), cap))
    factor = target / current
    new = [min(hi, max(lo, d * factor)) for d, (lo, hi) in zip(new, bounds)]
    for _ in range(8):  # spread what clamping could not take, clip by clip
        diff = target - sum(new)
        if abs(diff) < 0.05:
            break
        room = [i for i, (lo, hi) in enumerate(bounds)
                if (diff > 0 and new[i] < hi - 1e-6) or (diff < 0 and new[i] > lo + 1e-6)]
        if not room:
            break
        share = diff / len(room)
        for i in room:
            lo, hi = bounds[i]
            new[i] = min(hi, max(lo, new[i] + share))
    for shot, d, (lo, hi) in zip(rewritten, new, bounds):
        shot["duration"] = round(min(hi, max(lo, d)), 1)


def enforce_dialogue_coverage(shots, scenes_batch, shots_director="default",
                              max_shot_duration=None, prompt_kind=None, characters=None,
                              story_context=""):
    """Make sure every scripted dialogue line of a batch's scenes is spoken.

    Scenes carrying a ``dialogue`` list (movie screenplays) must have each
    line inside a shot's ``<d>`` block. The planner is told so, and this is
    the check that it listened: a scene with unplaced lines gets one rewrite
    pass, kept only when it places more lines than the original. A failed or
    worse rewrite leaves the plan untouched. Shots without scripted dialogue
    pass straight through.
    """
    if not isinstance(shots, list):
        return shots
    problems = unplaced_dialogue(scenes_batch, shots)
    if not problems:
        return shots

    for scene in scenes_batch or []:
        if not isinstance(scene, dict):
            continue
        scene_id = scene.get("scene_id")
        lost = problems.get(scene_id)
        if not lost:
            continue
        total = len(scene_dialogue(scene))
        in_scene = [s for s in shots
                    if isinstance(s, dict) and str(s.get("scene_id")) == str(scene_id)]
        logger.info(f"Scene {scene_id}: {total - len(lost)}/{total} scripted dialogue lines "
                    f"placed; rewriting its {len(in_scene)} shot(s) for the missing ones")

        rewritten = _rewrite_scene_dialogue(
            scene, in_scene, shots_director, max_shot_duration, prompt_kind, characters,
            story_context=story_context)
        for shot in rewritten:
            shot['scene_id'] = scene_id
        if rewritten:
            validate_and_repair_shots(rewritten, shots_director,
                                      max_shot_duration=max_shot_duration, prompt_kind=prompt_kind)
            _match_scene_duration(in_scene, rewritten, max_shot_duration)
            still = unplaced_dialogue([scene], rewritten).get(scene_id, [])
        else:
            still = lost

        if len(still) >= len(lost):
            logger.warning(
                f"Scene {scene_id}: dialogue rewrite did not place more lines "
                f"({len(lost) - len(still)} of {len(lost)} missing lines recovered); keeping the original shots")
            print(f"[WARN] Scene {scene_id}: {len(lost)} scripted dialogue lines are not spoken by any shot")
            continue

        logger.info(f"Scene {scene_id}: dialogue rewrite placed {len(lost) - len(still)} more "
                    f"line(s); {total - len(still)}/{total} placed")
        spliced, inserted = [], False
        for shot in shots:
            if isinstance(shot, dict) and str(shot.get("scene_id")) == str(scene_id):
                if not inserted:
                    spliced.extend(rewritten)
                    inserted = True
                continue
            spliced.append(shot)
        shots = spliced

    return shots


# Shortest silent clip the rebalancing leaves in place of a longer one
MIN_SILENT_CLIP_SECONDS = 3.0


def shot_speaking_seconds(shot):
    """Seconds a shot's scripted lines take to speak (words at the spoken-word
    rate plus a breath after each line); 0 for a shot without speech."""
    return speaking_seconds(shot_dialogue(shot))


def _last_cut(shot):
    return max((t for _, t in parse_video_prompt_cut_times(shot.get("video_prompt") or "")),
               default=0.0)


def rebalance_speech_durations(shots, max_shot_duration=None):
    """Give a scene's speaking clips the time their lines need.

    The planner is told to keep a clip's speaking time under ~75% of its
    length but does not reliably do so: it plans long silent clips next to
    short ones crammed with lines, and packs lines unevenly even when the
    scene as a whole fits. Duration is re-allocated inside each scene: a clip
    whose lines need more grows towards that need, and the time comes from
    silent clips and from speaking clips that have room to spare — either way
    never below a clip's last sub-shot cut (cut times are validated against
    the clip length), and a silent clip never below 3s. The scene's total,
    shot count and order stay exactly as planned. Returns the number of clips
    resized.
    """
    if not isinstance(shots, list):
        return 0
    cap = normalize_shot_duration_cap(max_shot_duration)
    by_scene = {}
    for shot in shots:
        if isinstance(shot, dict):
            by_scene.setdefault(str(shot.get("scene_id")), []).append(shot)

    changed = 0
    for scene_shots in by_scene.values():
        needs = [shot_speaking_seconds(s) / SPEECH_FIT_SHARE for s in scene_shots]
        durations = []
        for s in scene_shots:
            try:
                durations.append(float(s.get("duration") or 0))
            except (TypeError, ValueError):
                durations.append(0.0)
        if not any(need > 0 and d < need - 0.05 for need, d in zip(needs, durations)):
            continue

        # A clip gives up only what it does not need: a speaking clip down to
        # what its lines take, a silent one down to 3s - and both keep their
        # last sub-shot cut
        speaking = [bool(shot_dialogue(s)) for s in scene_shots]
        floors = []
        for s, d, need, talks in zip(scene_shots, durations, needs, speaking):
            keep_for_cuts = _last_cut(s) + VIDEO_PROMPT_CUT_MARGIN_SECONDS
            floor = max(need, keep_for_cuts) if talks else max(MIN_SILENT_CLIP_SECONDS, keep_for_cuts)
            floors.append(min(d, cap, floor))

        # Every clip asks for what its lines need; the scene's spare time is
        # shared out in proportion when it cannot cover all of it
        extra = [max(0.0, min(need, cap) - floor) if talks else 0.0
                 for need, floor, talks in zip(needs, floors, speaking)]
        available = max(0.0, sum(durations) - sum(floors))
        wanted = sum(extra)
        scale = min(1.0, available / wanted) if wanted > 0 else 0.0
        new = [floor + ask * scale for floor, ask in zip(floors, extra)]

        # what the speaking clips did not need goes back to the silent clips,
        # in proportion to their length (then to any clip with room) - and
        # never past the clip cap
        silent = [i for i, talks in enumerate(speaking) if not talks]
        leftover = sum(durations) - sum(new)
        while leftover > 1e-6:
            room = [max(0.0, cap - n) for n in new]
            receivers = [i for i in (silent or range(len(new))) if room[i] > 1e-6] or \
                [i for i in range(len(new)) if room[i] > 1e-6]
            if not receivers:
                break
            weight = sum(durations[i] for i in receivers)
            gave = 0.0
            for i in receivers:
                share = min(leftover * durations[i] / weight, room[i]) if weight else 0.0
                new[i] += share
                gave += share
            leftover -= gave
            if gave <= 1e-6:
                break

        resized = [round(n, 1) for n in new]
        residual = round(sum(durations), 1) - sum(resized)
        if abs(residual) >= 0.05:  # keep the scene's total exact after rounding
            order = silent + [i for i, talks in enumerate(speaking) if talks]
            for i in order:
                if floors[i] <= resized[i] + residual <= cap:
                    resized[i] = round(resized[i] + residual, 1)
                    break
        for s, d, n in zip(scene_shots, durations, resized):
            if abs(n - d) >= 0.05:
                s["duration"] = n
                changed += 1

    if changed:
        logger.info(f"Re-balanced {changed} clip(s) so their scripted lines fit their duration")
        print(f"[INFO] Re-balanced {changed} clip(s) so scripted lines fit their duration")
    return changed


def plan_shots_batch(scenes_batch, batch_num, total_batches, max_shots_instruction, shots_director,
                     characters_block="", max_shot_duration=None, base_override=None, characters=None,
                     props_block="", story_context_block="", rewrite_story_context=""):
    """Plan shots for a batch of scenes"""
    duration_instruction = get_shot_duration_instruction(max_shot_duration)
    # Create scene graph for this batch
    batch_graph = json.dumps(scenes_batch, ensure_ascii=False)

    context_prefix = f"{story_context_block}{characters_block}{props_block}"
    target_section = (
        f"TARGET SCENES FOR THIS BATCH (generate shots ONLY for these {len(scenes_batch)} scene(s)):\n"
        f"{batch_graph}\n"
        if context_prefix else batch_graph
    )

    # Build batch-specific instruction
    batch_instruction = f"""
BATCH PROCESSING: This is batch {batch_num} of {total_batches}
{max_shots_instruction}

IMPORTANT: Generate ONLY shots for these {len(scenes_batch)} scenes in this batch (do not generate shots for reference-only scenes in the story context).
{duration_instruction}
{SUB_SHOT_INSTRUCTION}
{VIDEO_PROMPT_TIMING_INSTRUCTION}
{build_dialogue_instruction(scenes_batch)}
"""

    # The batch's prompt format follows the base override, not the director
    # name — named directors (studio_ghibli) with an r2v/t2v base_override
    # emit full-reference prompts even though their name says otherwise
    prompt_kind = None
    if base_override:
        base_lower = base_override.lower()
        if "r2v" in base_lower:
            prompt_kind = "r2v"
        elif "t2v" in base_lower:
            prompt_kind = "t2v"

    # Director prompts only — no legacy fallback. The hard-coded legacy i2v
    # prompt would inject the wrong video-prompt format into r2v/t2v projects
    # (hybrid prompts, missing reference citations). A failed batch raises so
    # it is reported and can be retried, instead of silently polluting the plan.
    last_error: Exception = None
    for attempt in (1, 2):
        try:
            user_input = f"{context_prefix}{target_section}{batch_instruction}"
            image_prompt = load_director_prompt("shots", user_input, shots_director,
                                                base_override=base_override)

            provider = get_provider()
            response = provider.ask(image_prompt, response_format="application/json")
            shots = extract_and_repair_json(response)
            repair_batch_scene_ids(shots, scenes_batch, batch_num, total_batches)

            logger.info(f"Batch {batch_num}/{total_batches}: Generated {len(shots)} shots")
            validate_and_repair_shots(shots, shots_director, max_shot_duration=max_shot_duration,
                                      prompt_kind=prompt_kind)
            shots = enforce_dialogue_coverage(
                shots, scenes_batch, shots_director=shots_director,
                max_shot_duration=max_shot_duration, prompt_kind=prompt_kind,
                characters=characters, story_context=rewrite_story_context)
            rebalance_speech_durations(shots, max_shot_duration)
            return shots
        except (FileNotFoundError, ValueError) as exc:
            # FileNotFoundError: missing director file; ValueError: usually an
            # unparseable LLM response. Retry once with the SAME director, then
            # give up — never fall back to the legacy i2v prompt.
            last_error = exc
            if attempt == 1:
                print(f"[WARN] Shots director '{shots_director}' failed for batch {batch_num} "
                      f"({type(exc).__name__}: {str(exc)[:200]}); retrying once with the same director")
                logger.warning(
                    f"Batch {batch_num}/{total_batches}: director attempt failed "
                    f"({type(exc).__name__}: {str(exc)[:200]}); retrying with the same director")
    raise last_error


# Matches a sub-shot header followed by a cut time, e.g.
# "[Shot 2] At 00:03.500, the camera cuts to..."  (also accepts 3.500 / 0:03.500)
_CUT_TIME_RE = re.compile(
    r"\[Shot\s*(\d+)\][^\[]{0,400}?[Aa]t\s*(?:\d{1,2}:)?(\d{1,2}):(\d{2})\.(\d{1,3})"
)

# Fields every MiniMax H3 video_prompt must contain
_REQUIRED_VIDEO_PROMPT_FIELDS = (
    ("For the target video", "first-frame instruction line"),
    ("<Picture 1>", "<Picture 1> anchor"),
    ("integrated_multimodal_description:", "integrated_multimodal_description"),
    ("overall_soundscape:", "overall_soundscape"),
    ("non_diegetic_music:", "non_diegetic_music"),
)

# Full-reference (r2v) prompts use the six-section structure instead
_REQUIRED_REF_VIDEO_PROMPT_FIELDS = (
    ("subject_definitions:", "subject_definitions"),
    ("summary:", "summary"),
    ("retention_analysis:", "retention_analysis"),
    ("detailed_description:", "detailed_description"),
    ("overall_soundscape:", "overall_soundscape"),
    ("non_diegetic_music:", "non_diegetic_music"),
)

# T2V prompts are the I2VA format minus the first-frame instruction
_REQUIRED_T2V_PROMPT_FIELDS = (
    ("integrated_multimodal_description:", "integrated_multimodal_description"),
    ("overall_soundscape:", "overall_soundscape"),
    ("non_diegetic_music:", "non_diegetic_music"),
)

# R2V prompt character cap (official MiniMax H3 Ref2VA limit)
R2V_PROMPT_CHAR_LIMIT = 7000


def parse_video_prompt_cut_times(video_prompt):
    """Extract (shot_number, cut_time_seconds) pairs from a video_prompt.

    Only later sub-shots carry a timestamp; [Shot 1] starts at 0.00 by
    definition and is not returned unless it repeats one.
    """
    cuts = []
    for match in _CUT_TIME_RE.finditer(video_prompt or ""):
        shot_num = int(match.group(1))
        minutes = int(match.group(2))
        seconds = int(match.group(3))
        millis = int(match.group(4).ljust(3, "0"))
        cuts.append((shot_num, minutes * 60 + seconds + millis / 1000.0))
    return cuts


def validate_video_prompt(video_prompt, clip_duration=None, prompt_kind="i2v"):
    """Validate a MiniMax H3 video_prompt against the required structure.

    Args:
        video_prompt: The prompt text to check.
        clip_duration: The shot's rendered clip length in seconds. When given,
            cut times must fit inside the clip with a safety margin (the H3
            frame snap can extend a clip slightly, and the final sub-shot
            needs room to play out).
        prompt_kind: one of "i2v" (I2VA first-frame format, default), "r2v"
            (six-section full-reference format), or "t2v" (T2VA, no image
            instruction line).

    Returns:
        List of human-readable problems; empty list means the prompt is valid.
    """
    problems = []
    if not video_prompt or not str(video_prompt).strip():
        return ["video_prompt is empty"]

    text = str(video_prompt)
    kind = (prompt_kind or "i2v").lower()
    if kind == "r2v":
        required_fields = _REQUIRED_REF_VIDEO_PROMPT_FIELDS
    elif kind == "t2v":
        required_fields = _REQUIRED_T2V_PROMPT_FIELDS
    else:
        required_fields = _REQUIRED_VIDEO_PROMPT_FIELDS

    for needle, label in required_fields:
        if needle not in text:
            problems.append(f"missing {label}")

    # r2v prompts inherit their subjects from attached reference images —
    # subject_definitions must cite them via <Picture N>. Batches sometimes
    # drop the citations ("in Picture 1" prose instead), which leaves the
    # video model without the inheritance mapping.
    if kind == "r2v" and not re.search(r"<Picture\s*\d+>", text):
        problems.append("no <Picture N> reference citations (r2v prompts must cite the attached reference images)")

    if kind in ("r2v", "t2v") and len(text) > R2V_PROMPT_CHAR_LIMIT:
        problems.append(
            f"prompt exceeds the {R2V_PROMPT_CHAR_LIMIT}-character limit ({len(text)} chars)"
        )

    # Sub-shot numbering must start at 1 and be sequential
    shot_numbers = [int(n) for n in re.findall(r"\[Shot\s*(\d+)\]", text)]
    if shot_numbers:
        expected = list(range(1, max(shot_numbers) + 1))
        if sorted(set(shot_numbers)) != expected:
            problems.append(
                f"sub-shot numbers must be sequential starting at [Shot 1], got {sorted(set(shot_numbers))}"
            )

    # Cut times: strictly increasing and inside the clip duration
    cuts = parse_video_prompt_cut_times(text)
    previous_time = None
    for shot_num, cut_time in cuts:
        if previous_time is not None and cut_time <= previous_time:
            problems.append(
                f"[Shot {shot_num}] cut time {cut_time:.3f}s is not after the previous cut ({previous_time:.3f}s)"
            )
        previous_time = cut_time

    if clip_duration:
        margin = VIDEO_PROMPT_CUT_MARGIN_SECONDS
        for shot_num, cut_time in cuts:
            if cut_time > clip_duration:
                problems.append(
                    f"[Shot {shot_num}] cut time {cut_time:.3f}s is outside the {clip_duration:g}s clip"
                )
            elif cut_time > clip_duration - margin:
                problems.append(
                    f"[Shot {shot_num}] cut time {cut_time:.3f}s must be at or before "
                    f"{clip_duration - margin:.3f}s to leave the final sub-shot room (clip is {clip_duration:g}s)"
                )

    return problems


def ensure_shot_durations(shots, max_duration=None):
    """Normalize each shot's duration: default missing values and clamp to the
    configured range, honoring a project-level cap when given. Returns the
    number of shots whose duration was adjusted."""
    ceiling = normalize_shot_duration_cap(max_duration)
    adjusted = 0
    for shot in shots or []:
        if not isinstance(shot, dict):
            continue
        raw = shot.get('duration')
        try:
            duration = float(raw)
        except (TypeError, ValueError):
            duration = None
        if duration is None:
            duration = min(float(DEFAULT_SHOT_LENGTH), ceiling)
            adjusted += 1
        clamped = max(float(MIN_SHOT_DURATION), min(ceiling, duration))
        if clamped != duration:
            adjusted += 1
        shot['duration'] = clamped
    return adjusted


def validate_and_repair_shots(shots, shots_director, max_shot_duration=None, prompt_kind=None):
    """Validate video_prompts and re-ask the LLM once to fix broken ones.

    Structural problems (missing fields, non-sequential sub-shot numbers, cut
    times outside the clip) are repaired with one follow-up LLM call per
    batch. Clips that stay single-sub-shot are only logged as warnings - the
    planner instructions already push long clips toward 2-3 sub-shots.

    prompt_kind: 'r2v' | 't2v' | 'i2v' — the format the batch prompt actually
    asked for. Derived from the director NAME when omitted, but named
    directors with a base_override emit a different format than their name
    suggests (e.g. studio_ghibli + r2v singularity base), so callers with a
    base_override should pass it explicitly.
    """
    if not isinstance(shots, list):
        return shots

    ensure_shot_durations(shots, max_duration=max_shot_duration)

    # Directors that predate the music field omit it; default it so downstream
    # generation always has a (possibly empty) prompt to read.
    for shot in shots:
        if isinstance(shot, dict) and shot.get('music_prompt') is None:
            shot['music_prompt'] = ''

    # The prompt format follows the shots director: r2v directors emit the
    # six-section full-reference format, t2v directors the T2VA format
    if prompt_kind is None:
        director_name = (shots_director or "").lower()
        if "r2v" in director_name:
            prompt_kind = "r2v"
        elif "t2v" in director_name:
            prompt_kind = "t2v"
        else:
            prompt_kind = "i2v"

    invalid = []
    for pos, shot in enumerate(shots):
        if not isinstance(shot, dict):
            continue
        problems = validate_video_prompt(shot.get('video_prompt'), shot.get('duration'),
                                         prompt_kind=prompt_kind)
        if problems:
            invalid.append((pos, shot, problems))

    if not invalid:
        return shots

    for pos, shot, problems in invalid:
        logger.warning(
            f"Shot {shot.get('index', pos + 1)}: video_prompt validation failed: {'; '.join(problems)}"
        )
        print(f"[WARN] Shot {shot.get('index', pos + 1)}: invalid video_prompt ({'; '.join(problems)})")

    # One repair attempt for the invalid shots. Shots are matched back by their
    # list position because 'index' may not be assigned yet during planning.
    try:
        repair_payload = [
            {
                "position": pos,
                "duration": shot.get('duration'),
                "current_video_prompt": shot.get('video_prompt'),
                "problems": problems,
            }
            for pos, shot, problems in invalid
        ]
        repair_instruction = f"""
{get_shot_duration_instruction(max_shot_duration)}
{SUB_SHOT_INSTRUCTION}
{VIDEO_PROMPT_TIMING_INSTRUCTION}

The following video_prompts failed validation. Fix each one and return a JSON array where
each item is {{"position": <original position>, "video_prompt": "<corrected prompt>"}}.
Fix ONLY the listed problems; keep everything else about each prompt unchanged.

INVALID VIDEO PROMPTS:
{json.dumps(repair_payload, ensure_ascii=False, indent=2)}
"""
        provider = get_provider()
        response = provider.ask(repair_instruction, response_format="application/json")
        repairs = extract_and_repair_json(response)
        if isinstance(repairs, dict):
            repairs = [repairs]

        repaired_count = 0
        for repair in repairs or []:
            if not isinstance(repair, dict):
                continue
            pos = repair.get('position')
            if not isinstance(pos, int) or not (0 <= pos < len(shots)) or not isinstance(shots[pos], dict):
                logger.warning("Repair response referenced an unknown position; skipping that entry")
                continue
            target = shots[pos]
            fixed_prompt = (repair.get('video_prompt') or '').strip()
            if not fixed_prompt:
                continue
            remaining = validate_video_prompt(fixed_prompt, target.get('duration'),
                                              prompt_kind=prompt_kind)
            if remaining:
                logger.warning(f"Shot {target.get('index', '?')}: repair attempt still invalid: {'; '.join(remaining)}")
                continue
            target['video_prompt'] = fixed_prompt
            repaired_count += 1

        logger.info(f"Repaired {repaired_count}/{len(invalid)} invalid video_prompts")
    except Exception as e:
        logger.warning(f"video_prompt repair pass failed (keeping original prompts): {e}")

    return shots


def repair_batch_scene_ids(shots, scenes_batch, batch_num=1, total_batches=1):
    """Pin each shot's scene_id to the scenes this batch actually received.

    The LLM sometimes echoes scene_id 0 (or drops the field) even when the
    input scene carries another index, which silently merges a scene's shots
    into another scene and breaks per-scene grouping downstream (image
    generation is driven per scene). A batch only ever contains its own
    scenes, so scene_id can be repaired deterministically from scenes_batch.

    Single-scene batches (the default: SHOT_GENERATION_BATCH_SIZE=1) are
    pinned exactly. Multi-scene batches keep valid scene_ids and reassign
    only shots whose scene_id is missing or belongs to another batch.
    """
    if not isinstance(shots, list) or not scenes_batch:
        return shots

    scene_ids = [s.get('scene_id') for s in scenes_batch if isinstance(s, dict)]
    if not scene_ids:
        return shots

    if len(scene_ids) == 1:
        expected = scene_ids[0]
        for pos, shot in enumerate(shots):
            if not isinstance(shot, dict) or str(shot.get('scene_id')) == str(expected):
                continue
            logger.warning(
                f"Batch {batch_num}/{total_batches}: shot {shot.get('index', pos + 1)} had scene_id "
                f"{shot.get('scene_id')!r} but this batch only contains scene {expected!r}; repairing"
            )
            shot['scene_id'] = expected
        return shots

    valid_ids = list(dict.fromkeys(scene_ids))
    valid_set = {str(sid) for sid in valid_ids}
    str_to_id = {str(sid): sid for sid in valid_ids}
    invalid_shots = [
        shot for shot in shots
        if isinstance(shot, dict) and str(shot.get('scene_id')) not in valid_set
    ]
    if not invalid_shots:
        return shots

    logger.warning(
        f"Batch {batch_num}/{total_batches}: {len(invalid_shots)} shots had scene_id outside this "
        f"batch's scenes {valid_ids}; reassigning to the scenes with the fewest shots"
    )
    counts = {str(sid): 0 for sid in valid_ids}
    for shot in shots:
        if isinstance(shot, dict) and str(shot.get('scene_id')) in counts:
            counts[str(shot['scene_id'])] += 1
    for shot in invalid_shots:
        target_str = min(counts, key=lambda key: (counts[key], valid_ids.index(str_to_id[key])))
        shot['scene_id'] = str_to_id[target_str]
        counts[target_str] += 1

    return shots


_SHOT_OBJECT_KEYS = ('image_prompt', 'motion_prompt', 'video_prompt', 'camera', 'position')


def _coerce_object_list(parsed):
    """Return a non-empty list of dicts from a parsed JSON value, or None.

    Accepts:
    - a list of dicts (the normal shot/repair array),
    - a wrapper dict like {"shots": [{...}, ...]},
    - a single shot/repair dict (wrapped into [parsed]).

    Rejects lists of strings/primitives (e.g. an inner `"characters": ["A", "B"]`
    array mistakenly matched when an LLM omits outer `[` ... `]` brackets).
    """
    if isinstance(parsed, list):
        if parsed and all(isinstance(item, dict) for item in parsed):
            return parsed
        return None
    if isinstance(parsed, dict):
        for key in ("shots", "repairs", "items", "data"):
            val = parsed.get(key)
            if isinstance(val, list) and val and all(isinstance(item, dict) for item in val):
                return val
        if any(k in parsed for k in _SHOT_OBJECT_KEYS):
            return [parsed]
    return None


def extract_and_repair_json(response):
    """
    Extract JSON from LLM response and repair common issues.

    Args:
        response: Raw LLM response string

    Returns:
        List of parsed shot/repair dicts

    Raises:
        ValueError: If JSON cannot be parsed into a list of objects after repair attempts
    """
    if not response or not isinstance(response, str):
        raise ValueError("Response must be a non-empty string")

    original_response = response
    response = response.strip()

    # Remove markdown code blocks
    if response.startswith("```json"):
        response = response[7:]
    elif response.startswith("```"):
        response = response[3:]
    if response.endswith("```"):
        response = response[:-3]
    response = response.strip()

    # Handle responses that begin with `{` before `[` (or omit `[` altogether):
    # - a wrapper object like `{"shots": [...]}`
    # - a single shot object `{...}`
    # - multiple unbracketed shot objects `{...}\n{...}` (NDJSON / missing outer brackets)
    # Without this check, `response.find('[')` jumps inside the first shot object
    # and extracts an inner list like `"characters": ["Bilal", "Mother"]`.
    arr_idx = response.find('[')
    obj_idx = response.find('{')
    if obj_idx != -1 and (arr_idx == -1 or obj_idx < arr_idx):
        try:
            coerced = _coerce_object_list(json.loads(response))
            if coerced is not None:
                return coerced
        except json.JSONDecodeError:
            pass
        recovered = extract_complete_objects(response)
        if recovered:
            logger.info(f"Extracted {len(recovered)} shot object(s) from unbracketed JSON response")
            return recovered

    # Find JSON array start
    start_idx = arr_idx
    if start_idx == -1:
        raise ValueError("No JSON array found in response")

    # Find matching end bracket
    bracket_count = 0
    in_string = False
    escape_next = False
    end_idx = -1

    for i in range(start_idx, len(response)):
        char = response[i]

        if escape_next:
            escape_next = False
            continue

        if char == '\\':
            escape_next = True
            continue

        if char == '"' and not escape_next:
            in_string = not in_string
            continue

        if not in_string:
            if char == '[':
                bracket_count += 1
            elif char == ']':
                bracket_count -= 1
                if bracket_count == 0:
                    end_idx = i + 1
                    break

    if end_idx == -1:
        # Try to find the last ] and hope for the best
        last_bracket = response.rfind(']')
        if last_bracket > start_idx:
            end_idx = last_bracket + 1
        else:
            raise ValueError("Could not find complete JSON array")

    json_str = response[start_idx:end_idx]

    # Kept outside the except clauses: Python unbinds `as e` names when the
    # clause ends, and the final raise below needs the original error
    last_error = None

    # Strategy 1: Try strict JSON parsing first
    try:
        coerced = _coerce_object_list(json.loads(json_str))
        if coerced is not None:
            return coerced
        last_error = ValueError("Parsed JSON array did not contain shot objects")
    except json.JSONDecodeError as e:
        last_error = e
        logger.warning(f"JSON parsing failed: {e}, attempting repair...")

    # Strategy 2: Try json5 (more lenient parser)
    try:
        import json5
        coerced = _coerce_object_list(json5.loads(json_str))
        if coerced is not None:
            return coerced
    except ImportError:
        logger.debug("json5 not available, skipping...")
    except Exception as e2:
        logger.debug(f"json5 parsing failed: {e2}")

    # Strategy 3: Apply regex-based repairs
    json_repaired = apply_json_repairs(json_str)
    try:
        coerced = _coerce_object_list(json.loads(json_repaired))
        if coerced is not None:
            return coerced
    except json.JSONDecodeError as e:
        logger.debug(f"Regex repair failed: {e}")

    # Strategy 4: Extract individual objects from the full response as last resort
    try:
        valid_objects = extract_complete_objects(response)
        if valid_objects:
            logger.info(f"Extracted {len(valid_objects)} valid shot objects from malformed JSON")
            return valid_objects
    except Exception as e3:
        logger.debug(f"Object extraction failed: {e3}")

    # All strategies failed. Must be a ValueError: plan_shots_batch retries a
    # batch once on (FileNotFoundError, ValueError), and anything else escapes
    # that retry and silently drops the batch's scenes from the plan.
    raise ValueError(f"Failed to parse JSON after multiple repair attempts. Last error: {last_error}\nResponse snippet: {json_str[:500]}...")


def apply_json_repairs(json_str):
    """Apply common JSON repairs using regex patterns"""
    repaired = json_str

    # Fix 1: Remove control characters that break JSON
    repaired = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', repaired)

    # Fix 2: Fix trailing commas before closing brackets/braces
    repaired = re.sub(r',(\s*[}\]])', r'\1', repaired)

    # Fix 3: Fix unquoted property names (common in LLM output)
    # This is tricky, so we'll be conservative
    # repaired = re.sub(r'([{,]\s*)([a-zA-Z_][a-zA-Z0-9_]*)(\s*:)', r'\1"\2"\3', repaired)

    # Fix 4: Add missing commas between objects
    repaired = re.sub(r'}\s*{', '},{', repaired)
    repaired = re.sub(r']\s*\[', '],[', repaired)
    repaired = re.sub(r'"\s*\}', '"}', repaired)  # Before closing brace
    repaired = re.sub(r'"\s*\]', '"]', repaired)  # Before closing bracket

    # Fix 5: Fix escaped quotes issues
    repaired = repaired.replace('\\"', '"')  # Remove double escapes
    repaired = repaired.replace('\\', '\\\\')  # Ensure proper escapes

    # Fix 6: Ensure proper string termination in value fields
    # Look for patterns like "image_prompt": <incomplete string>
    def fix_unterminated_strings(match):
        """Fix unterminated strings in JSON objects"""
        return match.group(0).rstrip() + '",'

    # Pattern: property followed by " but missing closing quote and comma
    repaired = re.sub(r'("[\w_]+"):\s*"[^"}\]]*$', fix_unterminated_strings, repaired, flags=re.MULTILINE)

    return repaired


def extract_complete_objects(json_str):
    """
    Extract complete JSON objects from malformed JSON string.
    Uses a state machine to track brace nesting.
    """
    objects = []
    i = 0
    length = len(json_str)

    while i < length:
        # Find next object start
        while i < length and json_str[i] != '{':
            i += 1
        if i >= length:
            break

        # Track nesting
        start = i
        depth = 0
        in_string = False
        escape_next = False

        while i < length:
            char = json_str[i]

            if escape_next:
                escape_next = False
                i += 1
                continue

            if char == '\\':
                escape_next = True
                i += 1
                continue

            if char == '"' and not escape_next:
                in_string = not in_string
                i += 1
                continue

            if not in_string:
                if char == '{':
                    depth += 1
                elif char == '}':
                    depth -= 1
                    if depth == 0:
                        # Found complete object
                        obj_str = json_str[start:i+1]
                        try:
                            obj = json.loads(obj_str)
                            # Validate it's a shot or repair object
                            if isinstance(obj, dict) and any(k in obj for k in _SHOT_OBJECT_KEYS):
                                objects.append(obj)
                        except:
                            pass
                        break
            i += 1

        i += 1

    return objects


@log_director_call
def plan_shots(scene_graph, max_shots=None, shots_director="default", shots_per_scene=None, max_shot_duration=None,
               video_generation_type=None, r2v_mode=None, target_scene_ids=None):
    """
    Plan cinematic shots for WAN 2.2 video generation.

    Args:
        scene_graph: The scene graph JSON (full story dict or list of scenes)
        max_shots: Maximum number of shots to create (optional)
        shots_director: Name of shots prompt director to use (default: "default")
                    Available: default, artistic
        shots_per_scene: Target number of shots per scene (optional)
        r2v_mode: Prompt mode for r2v projects — "singularity" (enhanced
                  full-reference format) or "standard". Ignored for i2v/t2v.
        target_scene_ids: Optional list/set of scene_ids to plan shots for while
                  keeping the rest of the story as read-only context (used by
                  per-scene replanning).

    Returns:
        List of shot dictionaries with image_prompt, motion_prompt, and camera

    Raises:
        ValueError: If scene_graph is None or empty
        ValueError: If scene_graph is not a valid JSON string or dict
    """
    # Validate inputs
    if scene_graph is None:
        raise ValueError("scene_graph cannot be None")
    if isinstance(scene_graph, str):
        if not scene_graph.strip():
            raise ValueError("scene_graph cannot be empty string")
        try:
            json.loads(scene_graph)
        except json.JSONDecodeError as e:
            raise ValueError(f"scene_graph is not valid JSON: {e}")
    elif not isinstance(scene_graph, list):
        if not scene_graph:
            raise ValueError("scene_graph must be a non-empty list or valid JSON string")

    # Calculate scene count
    parsed_graph = json.loads(scene_graph) if isinstance(scene_graph, str) else scene_graph

    # Story cast & prop descriptions, when the input carries them — injected
    # into every batch so prompts name characters/props consistently
    story_characters = (parsed_graph.get('characters') or []) if isinstance(parsed_graph, dict) else []
    characters_block = build_characters_block(story_characters)
    story_props_list = (parsed_graph.get('props') or []) if isinstance(parsed_graph, dict) else []
    props_block = build_props_block(story_props_list)

    # Extract full scenes list from story wrapper if necessary
    if isinstance(parsed_graph, dict) and "scenes" in parsed_graph:
        all_scenes = parsed_graph["scenes"]
    else:
        all_scenes = parsed_graph

    # Resolve target subset before filling missing scene_ids so subset
    # planning matches by the story's stored labels
    if target_scene_ids is not None:
        wanted = {str(sid) for sid in target_scene_ids}
        target_indices = [
            i for i, scene in enumerate(all_scenes)
            if isinstance(scene, dict) and str(scene.get('scene_id', i)) in wanted
        ]
        if not target_indices:
            raise ValueError(f"Target scene_id(s) {list(target_scene_ids)} not found in story")
    else:
        target_indices = None

    # Ensure every scene carries its scene_id label without renumbering the
    # stored ones — new projects use '1', '2', ...; legacy projects keep
    # their saved numbers. Batches and the LLM echo the label as-is.
    for i, scene in enumerate(all_scenes):
        if isinstance(scene, dict) and scene.get('scene_id') is None:
            scene['scene_id'] = next_scene_id(all_scenes)

    # Scene cast strings carry short names ("Chi She") while the story cast
    # uses display names ("Chi She (Red Snake)") — canonicalize all scenes to
    # the story spelling so the scene text, FULL SCENE OUTLINE and STORY
    # CHARACTERS block agree and shot['characters'] comes back matching the cast
    if isinstance(parsed_graph, dict):
        story_cast = [c.get('name') for c in (parsed_graph.get('characters') or [])
                      if isinstance(c, dict) and (c.get('name') or '').strip()]
        story_props = [p.get('name') for p in story_props_list
                       if isinstance(p, dict) and (p.get('name') or '').strip()]
        for scene in all_scenes:
            if isinstance(scene, dict):
                canonicalize_scene_cast(scene, story_cast, story_props)

    scenes = [all_scenes[i] for i in target_indices] if target_indices is not None else all_scenes

    # Concise story header + props for dialogue-coverage rewrites (omits
    # master_script and other scenes' dialogue so a rewrite never pulls in
    # lines belonging to another scene)
    rewrite_story_context = (
        build_story_context_block(
            parsed_graph, all_scenes=all_scenes, target_scene_ids=None,
            include_master_script=False,
        ) + props_block
    )

    # r2v/t2v projects render from reference sheets — any include of the I2VA
    # base inside the director (named directors compose it themselves) is
    # swapped for the format-correct base during expansion (singularity r2v
    # projects get the enhanced Singularity base)
    base_override = _ref_shots_base(video_generation_type, r2v_mode)

    scene_graph_with_indices = json.dumps(scenes, ensure_ascii=False, indent=2)
    scene_count = len(scenes)

    # Determine shots per scene target
    if shots_per_scene is None:
        shots_per_scene = DEFAULT_SHOTS_PER_SCENE

    # Check if scenes have scene_length field for duration-driven planning
    has_scene_lengths = any("scene_length" in s or "scene_duration" in s for s in scenes)

    # Build enhanced shot instruction based on parameters
    max_shots_instruction = ""
    if has_scene_lengths:
        # Duration-driven planning: scenes carry duration budgets and the LLM
        # decides the shot count per scene (durations-first) instead of being
        # pinned to scene_length ÷ DEFAULT_SHOT_LENGTH exact counts, which
        # forced every clip to ~5s
        cap = normalize_shot_duration_cap(max_shot_duration)
        logger.info("Using duration-driven scene planning (scene_length detected)")
        print(f"[INFO] Using duration-driven scene planning (scene_length detected)")

        scene_durations = extract_scene_durations(scenes)
        max_shots_instruction, scene_plan_cap = build_scene_duration_plan(scene_durations, max_shot_duration)

        for idx, scene_len in scene_durations:
            logger.info(f"Scene {idx}: ~{scene_len:g}s budget (1-{cap:g}s per shot)")
            print(f"[INFO] Scene {idx}: ~{scene_len:g}s budget (1-{cap:g}s per shot)")

        # Update max_shots if calculated from durations
        if max_shots is None:
            max_shots = scene_plan_cap

        total_budget = sum(scene_len for _, scene_len in scene_durations)
        logger.info(f"Total duration budget: ~{total_budget:g}s; safety shot cap {max_shots}")
        print(f"[INFO] Total duration budget: ~{total_budget:g}s (shot cap {max_shots})")

    elif max_shots:
        # Calculate shots per scene from max_shots (even distribution)
        shots_per_scene_target = max(MIN_SHOTS_PER_SCENE or 1, max_shots // scene_count)

        # Log shot distribution planning
        print(f"[INFO] Shot distribution: {max_shots} shots across {scene_count} scenes (~{shots_per_scene_target} shots/scene)")
        logger.info(f"Shot distribution: {max_shots} shots across {scene_count} scenes (~{shots_per_scene_target} shots/scene)")

        max_shots_instruction = f"""
IMPORTANT SHOT DISTRIBUTION:
- Generate exactly {max_shots} shots total ({shots_per_scene_target}-{max_shots // scene_count + 2} shots per scene)
- DISTRIBUTE shots evenly across all {scene_count} scenes
- Each scene MUST have at least {MIN_SHOTS_PER_SCENE or 1} shots (different camera angles)
"""
    else:
        # Use shots_per_scene target
        if shots_per_scene > 0:
            estimated_total = scene_count * shots_per_scene
            max_shots_instruction = f"""
IMPORTANT SHOT DISTRIBUTION:
- Generate approximately {shots_per_scene}-{min(shots_per_scene + 2, MAX_SHOTS_PER_SCENE) if MAX_SHOTS_PER_SCENE > 0 else shots_per_scene + 2} shots for EACH of the {scene_count} scenes
- Estimated total: {estimated_total} shots
- Each scene MUST have at least {MIN_SHOTS_PER_SCENE or 1} shots with different camera angles
"""
            if MAX_SHOTS_PER_SCENE > 0:
                max_shots_instruction += f"- Maximum: {MAX_SHOTS_PER_SCENE} shots per scene (to prevent over-generation)\n"
        else:
            max_shots_instruction = f"""
IMPORTANT SHOT DISTRIBUTION:
- Generate as many shots as necessary for EACH of the {scene_count} scenes to properly and visually tell the story.
- DO NOT artificially limit the number of shots. If a scene is complex or long, generate many shots for it.
- Each scene MUST have at least 1 shot with different camera angles.
"""

    # Use batch processing if there are many scenes to avoid truncation.
    # Batch size and parallelism come from the active provider's tuning.
    tuning = get_llm_tuning(LLM_PROVIDER)
    batch_size = tuning["shot_batch_size"]
    if scene_count > batch_size:
        # Split scenes into batches
        total_batches = (scene_count + batch_size - 1) // batch_size
        batches = []

        for batch_num in range(total_batches):
            start_idx = batch_num * batch_size
            end_idx = min(start_idx + batch_size, scene_count)
            scenes_batch = scenes[start_idx:end_idx]
            batch_scene_ids = [s.get('scene_id') for s in scenes_batch if isinstance(s, dict)]
            batch_scene_id_set = set(batch_scene_ids)
            batch_story_context = build_story_context_block(
                parsed_graph, all_scenes=all_scenes, target_scene_ids=batch_scene_ids
            )

            if has_scene_lengths:
                # Duration budgets for the scenes in this batch only
                batch_budgets = [(idx, scene_len) for idx, scene_len in scene_durations
                                 if idx in batch_scene_id_set]
                batch_plan_text, _ = build_scene_duration_plan(batch_budgets, max_shot_duration)

                batch_instruction = f"""
CRITICAL SHOT REQUIREMENTS FOR THIS BATCH:
- This batch contains {len(scenes_batch)} scene(s)
{batch_plan_text}
"""
            else:
                # Adjust max_shots for this batch
                batch_max_shots = None
                if max_shots:
                    batch_max_shots = max_shots // total_batches

                # Build batch-specific instruction
                batch_max_total = batch_max_shots or len(scenes_batch) * shots_per_scene
                scenes_in_batch = len(scenes_batch)

                if shots_per_scene > 0:
                    shots_per_batch_scene = max(MIN_SHOTS_PER_SCENE or 1, batch_max_total // scenes_in_batch) if batch_max_total else shots_per_scene
                    batch_instruction = f"""
CRITICAL SHOT REQUIREMENTS:
- You MUST generate exactly {batch_max_total} shots for this batch
- This batch contains {scenes_in_batch} scene(s)
- For EACH scene in this batch, generate {shots_per_batch_scene}-{shots_per_batch_scene + 2} unique shots with different camera angles
- Each scene MUST have at least {MIN_SHOTS_PER_SCENE or 1} shots (different angles: wide shot, close-up, detail, etc.)
"""
                else:
                    batch_instruction = f"""
CRITICAL SHOT REQUIREMENTS:
- This batch contains {scenes_in_batch} scene(s)
- Generate as many shots as necessary for each scene to properly tell the story visually.
- Each scene MUST have at least 1 shot.
"""

            batches.append({
                'scenes_batch': scenes_batch,
                'batch_num': batch_num + 1,
                'total_batches': total_batches,
                'max_shots_instruction': batch_instruction,
                'characters_block': characters_block,
                'props_block': props_block,
                'story_context_block': batch_story_context,
                'rewrite_story_context': rewrite_story_context,
                'shots_director': shots_director,
                'start_idx': start_idx,
                'end_idx': end_idx
            })

        # Check if provider is local
        use_parallel = not is_local_provider()

        if use_parallel:
            # Parallel processing for cloud providers
            logger.info(f"Using PARALLEL batch processing: {total_batches} batches concurrently")
            print(f"[INFO] Processing {total_batches} batches in parallel (cloud provider)")

            all_shots = []
            completed = 0
            lock = threading.Lock()

            def process_batch(batch_data):
                """Process a single batch and track progress"""
                result = plan_shots_batch(
                    scenes_batch=batch_data['scenes_batch'],
                    batch_num=batch_data['batch_num'],
                    total_batches=batch_data['total_batches'],
                    max_shots_instruction=batch_data['max_shots_instruction'],
                    shots_director=batch_data['shots_director'],
                    characters_block=batch_data.get('characters_block', ""),
                    max_shot_duration=max_shot_duration,
                    base_override=base_override,
                    characters=story_characters,
                    props_block=batch_data.get('props_block', ""),
                    story_context_block=batch_data.get('story_context_block', ""),
                    rewrite_story_context=batch_data.get('rewrite_story_context', "")
                )

                # Add batch number
                for shot in result:
                    shot['batch_number'] = batch_data['batch_num']

                # Update progress
                nonlocal completed
                with lock:
                    completed += 1
                    logger.info(f"Completed batch {batch_data['batch_num']}/{batch_data['total_batches']} ({completed}/{total_batches} total)")
                    print(f"[INFO] Batch {batch_data['batch_num']}/{batch_data['total_batches']} complete ({completed}/{total_batches})")

                return result, batch_data['batch_num']

            # Process batches in parallel
            max_workers = min(total_batches, tuning["parallel_threads"])
            logger.info(f"Using {max_workers} parallel threads (max configured: {tuning['parallel_threads']})")

            # Store results with batch numbers for later sorting
            batch_results = []

            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = {executor.submit(process_batch, batch): batch['batch_num']
                          for batch in batches}

                for future in as_completed(futures):
                    try:
                        batch_shots, batch_num = future.result()
                        batch_results.append((batch_num, batch_shots))
                    except Exception as e:
                        batch_num = futures[future]
                        logger.error(f"Batch {batch_num} failed: {e}")
                        print(f"[ERROR] Batch {batch_num} failed: {e}")

            # Sort results by batch_num to ensure correct order
            batch_results.sort(key=lambda x: x[0])
            for batch_num, batch_shots in batch_results:
                all_shots.extend(batch_shots)

        else:
            # Sequential processing for local providers
            logger.info(f"Using SEQUENTIAL batch processing: {total_batches} batches (local provider)")
            print(f"[INFO] Processing {scene_count} scenes in {total_batches} batches sequentially (local provider)")

            all_shots = []

            for batch_data in batches:
                print(f"[INFO] Processing batch {batch_data['batch_num']}/{total_batches} (scenes {batch_data['start_idx'] + 1}-{batch_data['end_idx']})")

                # Generate shots for this batch
                batch_shots = plan_shots_batch(
                    scenes_batch=batch_data['scenes_batch'],
                    batch_num=batch_data['batch_num'],
                    total_batches=batch_data['total_batches'],
                    max_shots_instruction=batch_data['max_shots_instruction'],
                    shots_director=batch_data['shots_director'],
                    characters_block=batch_data.get('characters_block', ""),
                    max_shot_duration=max_shot_duration,
                    base_override=base_override,
                    characters=story_characters,
                    props_block=batch_data.get('props_block', ""),
                    story_context_block=batch_data.get('story_context_block', ""),
                    rewrite_story_context=batch_data.get('rewrite_story_context', "")
                )

                # Add batch number and ensure scene_index is present
                for shot in batch_shots:
                    shot['batch_number'] = batch_data['batch_num']

                all_shots.extend(batch_shots)

        logger.info(f"Batch processing complete: {len(all_shots)} total shots generated")

        # Enforce max_shots limit if specified
        if max_shots and len(all_shots) > max_shots:
            print(f"[INFO] Generated {len(all_shots)} shots, limiting to {max_shots}")
            logger.info(f"Generated {len(all_shots)} shots, limiting to {max_shots}")
            all_shots = all_shots[:max_shots]

        # Log results
        if max_shots:
            if len(all_shots) == max_shots:
                print(f"[INFO] Target achieved: {len(all_shots)} shots = ~{len(all_shots) * DEFAULT_SHOT_LENGTH}s video")
            else:
                print(f"[INFO] Final shot count: {len(all_shots)} shots = ~{len(all_shots) * DEFAULT_SHOT_LENGTH}s video")
            logger.info(f"Final shot count: {len(all_shots)} shots, ~{len(all_shots) * DEFAULT_SHOT_LENGTH}s video")

        # Inject stable UUIDs and correct indices
        for i, shot in enumerate(all_shots):
            shot['id'] = uuid.uuid4().hex[:8]
            shot['index'] = i + 1

        return all_shots

    # Single batch processing (also handles per-scene replanning via target_scene_ids)
    single_target_ids = [s.get('scene_id') for s in scenes if isinstance(s, dict)]
    story_context_block = build_story_context_block(
        parsed_graph, all_scenes=all_scenes, target_scene_ids=single_target_ids
    )
    context_prefix = f"{story_context_block}{characters_block}{props_block}"
    target_section = (
        f"TARGET SCENES (generate shots ONLY for these {len(scenes)} scene(s)):\n"
        f"{scene_graph_with_indices}\n"
        if story_context_block else scene_graph_with_indices
    )
    user_input = (
        f"{context_prefix}{target_section}"
        f"{max_shots_instruction}"
        f"{get_shot_duration_instruction(max_shot_duration)}"
        f"{SUB_SHOT_INSTRUCTION}"
        f"{VIDEO_PROMPT_TIMING_INSTRUCTION}"
        f"{build_dialogue_instruction(scenes)}"
    )

    # The batch's prompt format follows the base override, not the director
    # name — named directors (studio_ghibli) with an r2v/t2v base_override
    # emit full-reference prompts even though their name says otherwise
    prompt_kind = None
    if base_override:
        base_lower = base_override.lower()
        if "r2v" in base_lower:
            prompt_kind = "r2v"
        elif "t2v" in base_lower:
            prompt_kind = "t2v"

    # Director prompts only — no legacy fallback. The hard-coded legacy i2v
    # prompt would inject the wrong video-prompt format into r2v/t2v projects
    # (hybrid prompts, missing reference citations). A failure retries once
    # with the SAME director, then raises so it is reported and can be
    # retried, instead of silently polluting the plan.
    last_error: Exception = None
    for attempt in (1, 2):
        try:
            # Load shots director prompt
            image_prompt = load_director_prompt("shots", user_input, shots_director,
                                                base_override=base_override)

            # Get the response
            provider = get_provider()
            response = provider.ask(image_prompt, response_format="application/json")
            shots = extract_and_repair_json(response)

            validate_and_repair_shots(shots, shots_director, max_shot_duration=max_shot_duration,
                                      prompt_kind=prompt_kind)

            # Ensure shots is a list
            if isinstance(shots, dict):
                # Check for common wrappers like {"shots": [...]}
                for val in shots.values():
                    if isinstance(val, list):
                        shots = val
                        break
                else:
                    shots = [shots]  # Wrap single object in list
            elif not isinstance(shots, list):
                shots = []

            # The LLM may echo a wrong scene_id (often 0); repair against the
            # scenes this plan actually received
            repair_batch_scene_ids(shots, scenes, 1, 1)
            shots = enforce_dialogue_coverage(
                shots, scenes, shots_director=shots_director,
                max_shot_duration=max_shot_duration, prompt_kind=prompt_kind,
                characters=story_characters, story_context=rewrite_story_context)
            rebalance_speech_durations(shots, max_shot_duration)

            # Enforce max_shots limit if specified
            if max_shots and len(shots) > max_shots:
                print(f"[INFO] Generated {len(shots)} shots, limiting to {max_shots}")
                logger.info(f"Generated {len(shots)} shots, limiting to {max_shots}")
                shots = shots[:max_shots]

            # Log results
            if max_shots:
                if len(shots) == max_shots:
                    print(f"[INFO] Target achieved: {len(shots)} shots = ~{len(shots) * DEFAULT_SHOT_LENGTH}s video")
                else:
                    print(f"[INFO] Final shot count: {len(shots)} shots = ~{len(shots) * DEFAULT_SHOT_LENGTH}s video")
                logger.info(f"Final shot count: {len(shots)} shots, ~{len(shots) * DEFAULT_SHOT_LENGTH}s video")

            # Inject stable UUIDs and correct indices
            for i, shot in enumerate(shots):
                shot['id'] = uuid.uuid4().hex[:8]
                shot['index'] = i + 1
                # scene_id is repaired against the input scenes by repair_batch_scene_ids

            return shots
        except (FileNotFoundError, ValueError) as exc:
            # FileNotFoundError: missing director file; ValueError: usually an
            # unparseable LLM response. Retry once with the SAME director —
            # never fall back to the legacy i2v prompt.
            last_error = exc
            if attempt == 1:
                print(f"[WARN] Shots director '{shots_director}' failed "
                      f"({type(exc).__name__}: {str(exc)[:200]}); retrying once with the same director")
                logger.warning(
                    f"Shots director '{shots_director}' failed ({type(exc).__name__}: {str(exc)[:200]}); "
                    f"retrying once with the same director")
    raise last_error