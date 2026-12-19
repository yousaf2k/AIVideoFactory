"""
Pydantic models for shot data
"""
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict, Any
import uuid
import config
from web_ui.backend.models.scene_id import scene_id_validator

class Shot(BaseModel):
    """Shot model"""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8], description="Unique stable ID for this shot")
    index: int = Field(..., description="Shot index (1-based)")
    duration: Optional[float] = Field(default=None, description="Rendered clip length in seconds (1-15 for MiniMax H3; None = use DEFAULT_SHOT_LENGTH)")
    image_prompt: str = Field(..., description="Image generation prompt")
    motion_prompt: str = Field(..., description="Motion/video generation prompt")
    video_prompt: Optional[str] = Field(default=None, description="Detailed timestamped MiniMax H3 video prompt (I2VA format)")
    prompt_type: Optional[str] = Field(default=None, description="Prompt override for this shot: 'motion' or 'video' (None = use project prompt_mode)")
    camera: str = Field(..., description="Camera movement type")
    narration: str = Field(default="", description="Shot narration")
    batch_number: int = Field(default=1, description="Batch number for multi-batch generation")
    image_generated: bool = Field(default=False, description="Whether image has been generated")
    image_path: Optional[str] = Field(default=None, description="Path to generated image")
    image_paths: List[str] = Field(default_factory=list, description="All image paths (for variations)")
    video_rendered: bool = Field(default=False, description="Whether video has been rendered")
    video_path: Optional[str] = Field(default=None, description="Path to rendered video")
    video_paths: List[str] = Field(default_factory=list, description="All video paths (for variations)")
    scene_id: Optional[str] = Field(default=None, description="scene_id label of the scene this shot belongs to (text; '1', '2', ... for new projects)")
    character_name: Optional[str] = Field(default=None, description="Human-readable character name")
    scene_name: Optional[str] = Field(default=None, description="Human-readable scene name")
    order_in_scene: Optional[int] = Field(default=0, description="Position within scene (0-based)")
    gemini_mode: Optional[str] = Field(default=config.GEMINIWEB_DEFAULT_MODE, description="Gemini model mode (Fast/Thinking/Pro)")

    # Legacy projects store scene_id as a plain number — coerce to text so
    # joins against story.json compare strings on both sides
    _coerce_scene = scene_id_validator('scene_id')

    # FLFI2V mode fields
    is_flfi2v: bool = Field(default=False, description="Whether this shot uses FLFI2V (first/last frame image to video)")
    character_id: Optional[str] = Field(default=None, description="Character ID for FLFI2V shots")
    then_image_prompt: Optional[str] = Field(default=None, description="Prompt for THEN image (original appearance)")
    then_image_path: Optional[str] = Field(default=None, description="Path to THEN image")
    then_image_generated: bool = Field(default=False, description="Whether THEN image has been generated")
    now_image_prompt: Optional[str] = Field(default=None, description="Prompt for NOW image (current appearance)")
    now_image_path: Optional[str] = Field(default=None, description="Path to NOW image")
    now_image_generated: bool = Field(default=False, description="Whether NOW image has been generated")
    meeting_video_prompt: Optional[str] = Field(default=None, description="Prompt for meeting video")
    meeting_video_path: Optional[str] = Field(default=None, description="Path to meeting video")
    meeting_video_rendered: bool = Field(default=False, description="Whether meeting video has been rendered")
    departure_video_prompt: Optional[str] = Field(default=None, description="Prompt for departure/transitional video")
    departure_video_path: Optional[str] = Field(default=None, description="Path to departure video")
    departure_video_rendered: bool = Field(default=False, description="Whether departure video has been rendered")

    # Sound FX fields
    soundfx_path: Optional[str] = Field(default=None, description="Path to video with generated sound effects")
    soundfx_generated: bool = Field(default=False, description="Whether sound effects have been generated")
    soundfx_prompt: Optional[str] = Field(default=None, description="Prompt for sound effects generation")

    # Music fields
    music_prompt: Optional[str] = Field(default=None, description="Music style/mood prompt for background music generation")
    music_path: Optional[str] = Field(default=None, description="Path to generated music audio")
    music_generated: bool = Field(default=False, description="Whether music has been generated")

    # Asset references (asset library feature)
    reference_asset_ids: Optional[List[str]] = Field(default=None, description="Ordered asset refs attached to this shot: 'i/{id}' library refs, '{library}/i/{id}' for non-default libraries, or 'p/{project_id}/{media_dir}/{filename}' for other projects' media. First = primary reference.")
    synced_character_asset_refs: Optional[List[str]] = Field(default=None, description="Internal bookkeeping: refs attached by ProjectManager.sync_character_asset_refs (character reference images). Replaced on the next sync; never includes user-attached refs.")
    synced_video_ref_asset_refs: Optional[List[str]] = Field(default=None, description="Internal bookkeeping: refs attached by ProjectManager.sync_shot_video_refs (r2v: character sheets + background + props). Replaced on the next sync; never includes user-attached refs.")
    character_variants: Optional[Dict[str, str]] = Field(default=None, description="Manual character-sheet variant override for this shot: {character_display_name: variant_name}. Wins over the variant's scene list; absent/unknown names fall back to the base sheet.")

    # Sticky generation seeds (ComfyUI sampler reproducibility): the first
    # generation rolls a random seed and stores it here; later generations
    # reuse it. A request-level seed overrides both.
    image_seed: Optional[int] = Field(default=None, description="Seed used by the last (or next) ComfyUI image generation")
    video_seed: Optional[int] = Field(default=None, description="Seed used by the last (or next) ComfyUI video generation")
    soundfx_seed: Optional[int] = Field(default=None, description="Seed used by the last (or next) ComfyUI sound FX generation")
    music_seed: Optional[int] = Field(default=None, description="Seed used by the last (or next) ComfyUI music generation")

    class Config:
        json_schema_extra = {
            "example": {
                "index": 1,
                "image_prompt": "A Roman soldier standing guard",
                "motion_prompt": "Camera slowly pans across the scene",
                "camera": "slow pan",
                "narration": "The soldiers stood vigilant",
                "batch_number": 1,
                "image_generated": True,
                "image_path": "output/projects/project_xxx/images/shot_001.png",
                "image_paths": [],
                "video_rendered": False,
                "video_path": None
            }
        }


class UpdateShotsRequest(BaseModel):
    """Request to update shots (reorder, edit)"""
    shots: List[Dict[str, Any]]


class UpdateShotRequest(BaseModel):
    """Request to update a single shot"""
    duration: Optional[float] = Field(default=None, ge=1, le=60, description="Rendered clip length in seconds")
    image_prompt: Optional[str] = None
    motion_prompt: Optional[str] = None
    character_variants: Optional[Dict[str, str]] = Field(default=None, description="Manual character-sheet variant override: {character name: variant name}. Empty dict clears overrides.")
    video_prompt: Optional[str] = None
    prompt_type: Optional[str] = None
    camera: Optional[str] = None
    narration: Optional[str] = None
    scene_id: Optional[str] = None
    gemini_mode: Optional[str] = None
    # FLFI2V fields
    then_image_prompt: Optional[str] = None
    now_image_prompt: Optional[str] = None
    meeting_video_prompt: Optional[str] = None
    departure_video_prompt: Optional[str] = None
    soundfx_prompt: Optional[str] = None
    music_prompt: Optional[str] = None
    # Manual seed edits (None = keep auto/sticky behavior)
    image_seed: Optional[int] = None
    video_seed: Optional[int] = None
    soundfx_seed: Optional[int] = None
    music_seed: Optional[int] = None

    # Legacy callers may send the scene_id as a number — coerce to text
    _coerce_scene = scene_id_validator('scene_id')


class UpdateShotSettingsRequest(BaseModel):
    """Request to update a single shot's user-defined settings.

    Settings are authored by the user (never the LLM) and live in the project's
    shots_settings.json, not in shots.json. Only supplied fields are changed.
    """
    shotbookmark: Optional[bool] = Field(default=None, description="Bookmark flag: marks the shot as a favourite so it can be filtered in the story editor")


class RegenerateImageRequest(BaseModel):
    """Request to regenerate single shot image"""
    force: bool = Field(default=False, description="Force regeneration even if image exists")
    image_mode: Optional[str] = Field(default=None, description="Override image generation mode (gemini/comfyui)")
    image_workflow: Optional[str] = Field(default=None, description="Override image workflow for ComfyUI (e.g. flux2, sdxl)")
    seed: Optional[int] = Field(default=None, description="Optional specific seed for regeneration")
    prompt_override: Optional[str] = Field(default=None, description="Override the image prompt for this generation only")
    image_variant: Optional[str] = Field(default=None, description="Image variant for FLFI2V: 'then', 'now', or 'both'")
    gemini_mode: Optional[str] = Field(default=None, description="Override Gemini model mode")
    gemini_model: Optional[str] = Field(default=None, description="Exact Gemini Web model ('3.5 Flash-Lite', '3.8 Flash', '3.1 Pro')")
    gemini_thinking: Optional[str] = Field(default=None, description="Exact Gemini Web thinking level ('Low', 'Medium', 'High')")
    flow_model: Optional[str] = Field(default=None, description="Exact Flow model picker value ('Nano Banana 2 Lite', 'Nano Banana 2.1', 'Nano Banana 3')")



class RegenerateVideoRequest(BaseModel):
    """Request to regenerate single shot video"""
    force: bool = Field(default=False, description="Force regeneration even if video exists")
    video_mode: Optional[str] = Field(default=None, description="Override video generation mode (geminiweb/comfyui)")
    video_workflow: Optional[str] = Field(default=None, description="Override video workflow")
    video_variant: Optional[str] = Field(default=None, description="Video variant for FLFI2V: 'meeting', 'departure', or 'both'")
    append_image_prompt: Optional[str] = Field(default=None, description="Append image prompt position ('none', 'start', 'end')")
    generate_soundfx: bool = Field(default=False, description="Auto-generate sound FX after video generation")
    draft_low_res_video: bool = Field(default=False, description="Generate video at half resolution (divisible by 16)")
    prompt_override: Optional[str] = Field(default=None, description="Override the motion prompt for this generation only")
    prompt_type: Optional[str] = Field(default=None, description="Prompt to use for this generation: 'motion' or 'video' (None = shot/project default)")
    resolution: Optional[str] = Field(default=None, description="Video resolution: '480p', '720p', etc.")
    gemini_mode: Optional[str] = Field(default=None, description="Override Gemini model mode")
    gemini_model: Optional[str] = Field(default=None, description="Exact Gemini Web model ('3.5 Flash-Lite', '3.8 Flash', '3.1 Pro')")
    gemini_thinking: Optional[str] = Field(default=None, description="Exact Gemini Web thinking level ('Low', 'Medium', 'High')")
    soundfx_workflow: Optional[str] = Field(default=None, description="Override sound FX workflow")
    soundfx_prompt: Optional[str] = Field(default=None, description="Prompt override for sound FX generation")
    no_music: bool = Field(default=False, description="Strip the non_diegetic_music section from the H3 video prompt before generation")
    seed: Optional[int] = Field(default=None, description="Specific ComfyUI seed (None = sticky shot seed, rolling a random one on first generation)")


class BatchRegenerateRequest(BaseModel):
    """Request to batch regenerate shots"""
    shot_indices: Optional[List[int]] = Field(default=None, description="List of shot indices to regenerate (legacy)")
    shot_ids: Optional[List[str]] = Field(default=None, description="List of shot stable IDs to regenerate (preferred)")
    regenerate_images: bool = Field(default=True, description="Regenerate images")
    regenerate_videos: bool = Field(default=True, description="Regenerate videos")
    force: bool = Field(default=False, description="Force regeneration (legacy, use granular flags)")
    force_images: Optional[bool] = Field(default=None, description="Force image regeneration")
    force_videos: Optional[bool] = Field(default=None, description="Force video regeneration")
    image_mode: Optional[str] = Field(default=None, description="Override image generation mode")
    image_workflow: Optional[str] = Field(default=None, description="Override image workflow")
    video_mode: Optional[str] = Field(default=None, description="Override video generation mode")
    video_workflow: Optional[str] = Field(default=None, description="Override video workflow")
    queue_setting: Optional[str] = Field(default="all_images_then_videos", description="Queue order: 'image_then_video' or 'all_images_then_videos'")
    append_image_prompt: Optional[str] = Field(default=None, description="Append image prompt position ('none', 'start', 'end')")
    generate_soundfx: bool = Field(default=False, description="Auto-generate sound FX after video generation")
    draft_low_res_video: bool = Field(default=False, description="Generate video at half resolution (divisible by 16)")
    departure_prompt_override: Optional[str] = Field(default=None, description="Override standard departure prompt for batch generation")
    then_prompt_override: Optional[str] = Field(default=None, description="Override standard then prompt for batch generation")
    resolution: Optional[str] = Field(default=None, description="Video resolution: '480p', '720p', etc.")
    gemini_mode: Optional[str] = Field(default=None, description="Override Gemini model mode")
    gemini_model: Optional[str] = Field(default=None, description="Exact Gemini Web model ('3.5 Flash-Lite', '3.8 Flash', '3.1 Pro')")
    gemini_thinking: Optional[str] = Field(default=None, description="Exact Gemini Web thinking level ('Low', 'Medium', 'High')")
    flow_model: Optional[str] = Field(default=None, description="Exact Flow model picker value for image generations ('Nano Banana 2 Lite', 'Nano Banana 2.1', 'Nano Banana 3')")
    soundfx_workflow: Optional[str] = Field(default=None, description="Override sound FX workflow")
    soundfx_prompt: Optional[str] = Field(default=None, description="Prompt override for sound FX generation")
    generate_music: bool = Field(default=False, description="Also generate music for the selected shots")
    no_music: bool = Field(default=False, description="Strip the non_diegetic_music section from the H3 video prompts before generation")
    music_mode: Optional[str] = Field(default=None, description="Music generation mode: 'comfyui' or 'geminiweb'")
    music_workflow: Optional[str] = Field(default=None, description="Override music workflow (comfyui mode)")
    music_prompt: Optional[str] = Field(default=None, description="Prompt override for music generation")
    seed: Optional[int] = Field(default=None, description="Specific ComfyUI seed applied to every queued generation (None = per-item sticky seeds)")
    background_style: Optional[str] = Field(default=None, description="Named-style text (styles.json) appended to queued background-sheet prompts (r2v)")
    character_template: Optional[str] = Field(default=None, description="System sheet template name (templates/Character Sheets) for batched character sheets")
    prop_template: Optional[str] = Field(default=None, description="System sheet template name (templates/Props) for batched prop sheets")
    background_template: Optional[str] = Field(default=None, description="System sheet template name (templates/Backgrounds) for batched background sheets")
    template_values: Optional[Dict[str, str]] = Field(default=None, description="User-filled template placeholder values (e.g. the chosen Style)")


class ReplanShotsRequest(BaseModel):
    """Request to re-plan shots from story"""
    max_shots: Optional[int] = Field(default=None, description="Maximum shots to generate")
    shots_director: str = Field(default="default", description="Shots director to use")
    max_shot_duration: Optional[float] = Field(default=None, description="Max duration of a single shot in seconds (1-15); falls back to the project's setting when omitted")
    scene_id: Optional[str] = Field(default=None, description="Re-plan only this scene's shots (scene_id label from story.json); omitted re-plans the whole story")

    @field_validator("max_shot_duration")
    @classmethod
    def validate_max_shot_duration(cls, v):
        if v is None:
            return v
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError("max_shot_duration must be a number")
        if not (1 <= v <= 15):
            raise ValueError("max_shot_duration must be between 1 and 15 seconds")
        return v

    # Legacy callers may send the scene_id as a number — coerce to text
    _coerce_scene = scene_id_validator('scene_id')


class SelectImageRequest(BaseModel):
    """Request to select a specific image as the active one for a shot"""
    image_path: str = Field(..., description="Path of the image to set as active")
    variant: Optional[str] = Field(default=None, description="Image variant for FLFI2V: 'then' or 'now'")


class SelectVideoRequest(BaseModel):
    """Request to select a specific video as the active one for a shot"""
    video_path: str = Field(..., description="Path of the video to set as active")
    variant: Optional[str] = Field(default=None, description="Video variant for FLFI2V: 'meeting' or 'departure'")


class RemoveWatermarkRequest(BaseModel):
    """Request to remove watermark from a shot image or video"""
    variant: Optional[str] = Field(default=None, description="Image variant for FLFI2V: 'then' or 'now'")
    type: str = Field(default="image", description="Media type: 'image' or 'video'")


class RegenerateSoundFXRequest(BaseModel):
    """Request to generate sound effects for a shot video"""
    force: bool = Field(default=False, description="Force regeneration even if sound FX exists")
    workflow: Optional[str] = Field(default=None, description="Specific sound FX workflow to use")
    prompt_override: Optional[str] = Field(default=None, description="Override the sound FX prompt")
    seed: Optional[int] = Field(default=None, description="Specific ComfyUI seed (None = sticky shot seed, rolling a random one on first generation)")


class RegenerateMusicRequest(BaseModel):
    """Request to generate music for a shot"""
    force: bool = Field(default=False, description="Force regeneration even if music exists")
    mode: Optional[str] = Field(default=None, description="Music generation mode: 'comfyui' or 'geminiweb' (None = config default)")
    workflow: Optional[str] = Field(default=None, description="Specific music workflow to use (comfyui mode)")
    prompt_override: Optional[str] = Field(default=None, description="Override the music prompt")
    seed: Optional[int] = Field(default=None, description="Specific ComfyUI seed (None = sticky shot seed, rolling a random one on first generation)")

