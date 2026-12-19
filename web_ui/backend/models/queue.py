"""
Queue data models for AI Video Factory
"""
from enum import Enum
from typing import Optional, List, Dict
from pydantic import BaseModel, Field
from datetime import datetime

from web_ui.backend.models.scene_id import scene_id_validator


class GenerationType(str, Enum):
    """Type of generation task"""
    IMAGE = "image"
    VIDEO = "video"
    THEN_IMAGE = "then_image"
    NOW_IMAGE = "now_image"
    MEETING_VIDEO = "meeting_video"
    DEPARTURE_VIDEO = "departure_video"
    NARRATION = "narration"
    BACKGROUND = "background"
    SOUNDFX = "soundfx"
    MUSIC = "music"
    THUMBNAIL = "thumbnail"
    CHARACTER_IMAGE = "character_image"
    PROP_IMAGE = "prop_image"
    ASSET_IMAGE = "asset_image"
    ASSET_VIDEO = "asset_video"


class QueueItemStatus(str, Enum):
    """Status of a queue item"""
    QUEUED = "queued"
    ACTIVE = "active"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    PAUSED = "paused"
    FAILED = "failed"


class QueueItem(BaseModel):
    """Individual queue item with metadata"""
    item_id: str = Field(..., description="Unique identifier for this queue item")
    project_id: str = Field(..., description="Project identifier")
    shot_index: Optional[int] = Field(None, description="Shot index (1-based)")
    scene_id: Optional[str] = Field(None, description="scene_id label from story.json (text) for narrations/backgrounds")
    character_index: Optional[int] = Field(None, description="Character index for character generations (0-based)")
    generation_type: GenerationType = Field(..., description="Type of generation")
    status: QueueItemStatus = Field(default=QueueItemStatus.QUEUED, description="Current status")
    progress: int = Field(default=0, ge=0, le=100, description="Progress percentage (0-100)")
    priority: int = Field(default=100, description="Priority (lower = higher priority)")
    created_at: datetime = Field(default_factory=datetime.utcnow, description="Creation timestamp")
    started_at: Optional[datetime] = Field(None, description="When generation started")
    completed_at: Optional[datetime] = Field(None, description="When generation completed")
    error_message: Optional[str] = Field(None, description="Error message if failed")

    # FLFI2V flags
    is_flfi2v: bool = Field(default=False, description="Is this a FLFI2V shot?")
    character_name: Optional[str] = Field(None, description="Character name for FLFI2V shots")

    # Override parameters for Single-Shot Queue support
    prompt_override: Optional[str] = Field(None, description="Custom prompt overlay")
    prompt_type: Optional[str] = Field(None, description="Prompt style override for video generation: 'motion' or 'video'")
    seed: Optional[int] = Field(None, description="Execution seed")
    image_mode: Optional[str] = Field(None, description="Image generation mode speed parameter")
    image_workflow: Optional[str] = Field(None, description="Override Image Workflow template")
    video_mode: Optional[str] = Field(None, description="Video generation mode speed parameter")
    video_workflow: Optional[str] = Field(None, description="Override Video Workflow template")
    image_variant: Optional[str] = Field(None, description="Image variant (then/now)")
    variant_name: Optional[str] = Field(None, description="Character sheet variant name (characters[].variants[] entry) this generation targets")
    video_variant: Optional[str] = Field(None, description="Video variant (meeting/departure)")
    append_image_prompt: Optional[str] = Field(None, description="Append image prompt position ('none', 'start', 'end')")
    generate_soundfx: bool = Field(default=False, description="Auto-generate sound FX after video generation")
    no_music: bool = Field(default=False, description="Strip the non_diegetic_music section from the H3 video prompt")
    draft_low_res_video: bool = Field(default=False, description="Generate video at half resolution (divisible by 16)")

    # scene_id arrives as a number from legacy callers — coerce to text
    _coerce_scene = scene_id_validator('scene_id')
    aspect_ratio: Optional[str] = Field(None, description="Aspect ratio for thumbnails/standard shots")
    resolution: Optional[str] = Field(None, description="Resolution string ('480p', '720p', etc.)")
    gemini_mode: Optional[str] = Field(None, description="Gemini model mode (Fast/Thinking/Pro)")
    flow_model: Optional[str] = Field(None, description="Flow image model picker value ('Nano Banana 3', ...)")
    soundfx_workflow: Optional[str] = Field(None, description="Override Sound FX Workflow template")
    soundfx_prompt: Optional[str] = Field(None, description="Prompt override for sound FX generation")
    music_mode: Optional[str] = Field(None, description="Music generation mode: 'comfyui' or 'geminiweb'")
    music_workflow: Optional[str] = Field(None, description="Override Music Workflow template (comfyui mode)")
    music_prompt: Optional[str] = Field(None, description="Prompt override for music generation")
    background_style: Optional[str] = Field(None, description="Named-style text (styles.json) appended to the end of the background prompt")
    template_name: Optional[str] = Field(None, description="System sheet prompt template (templates/ folder) to render this sheet's prompt from")
    template_values: Optional[Dict[str, str]] = Field(None, description="User-filled placeholder values for the sheet template")
    is_poster: bool = Field(default=False, description="Is this a poster-style generation?")

    # Asset-library generations (ASSET_IMAGE / ASSET_VIDEO)
    output_path: Optional[str] = Field(None, description="Absolute target file path for asset generations")
    asset_gen_id: Optional[str] = Field(None, description="AssetGenerationService registry id for status mirroring")
    asset_folder: Optional[str] = Field(None, description="Asset category folder path (e.g. 'Images/Characters') for display")
    source_ref: Optional[str] = Field(None, description="Asset ref of the source media (video: first-frame image; audio: source video)")
    reference_refs: Optional[List[str]] = Field(None, description="Asset refs of extra reference images")
    duration_sec: Optional[float] = Field(None, description="Video clip length in seconds for asset videos")

    # Tracking for deep resume
    comfyui_prompt_id: Optional[str] = Field(None, description="ComfyUI prompt ID for resuming active tasks")
    comfyui_server_id: Optional[str] = Field(None, description="ComfyUI server the item was routed to (routing, deep resume, targeted cancel)")

    # Project metadata for display
    project_title: Optional[str] = Field(None, description="Project title")
    scene_name: Optional[str] = Field(None, description="Scene name")
    shot_id: Optional[str] = Field(None, description="Shot UUID")

    class Config:
        use_enum_values = False


class QueueEtaBreakdown(BaseModel):
    """Per-category ETA breakdown (images, videos, and other generation kinds)"""
    category: str = Field(..., description="ETA category (image, video, narration, soundfx, music)")
    count: int = Field(..., description="Pending items in this category")
    avg_seconds: float = Field(..., description="Estimated seconds per item (median of past durations)")
    estimated_seconds: float = Field(..., description="Total estimated seconds for this category")
    samples: int = Field(..., description="Number of history samples backing the estimate")


class QueueEta(BaseModel):
    """Estimated time to finish the pending queue, learned from past generation durations"""
    estimated_seconds: float = Field(default=0.0, description="Total estimated remaining seconds (concurrency-adjusted)")
    has_history: bool = Field(default=False, description="Whether any duration history has been recorded")
    unestimated: int = Field(default=0, description="Pending items whose category has no recorded durations yet")
    breakdown: List[QueueEtaBreakdown] = Field(default_factory=list, description="Per-category breakdown")


class ComfyuiWaitInfo(BaseModel):
    """Why ComfyUI queue items are not starting (shown as a banner in the Queue UI)"""
    count: int = Field(..., description="Queued ComfyUI items currently without a server")
    reason: str = Field(..., description="Human-readable cause: no server configured, all offline, or all busy")


class QueueStatistics(BaseModel):
    """Aggregated queue statistics"""
    total: int = Field(..., description="Total items in queue")
    queued: int = Field(..., description="Items waiting to be processed")
    active: int = Field(..., description="Items currently being processed")
    completed: int = Field(..., description="Items completed successfully")
    cancelled: int = Field(..., description="Items cancelled by user")
    failed: int = Field(..., description="Items that failed with errors")
    paused: int = Field(default=0, description="Items currently paused")

    # Breakdown by type
    images: int = Field(default=0, description="Image generations (including THEN/NOW)")
    videos: int = Field(default=0, description="Video generations (including meeting/departure)")
    flfi2v: int = Field(default=0, description="FLFI2V items (multi-generation shots)")
    narrations: int = Field(default=0, description="Narration generations")
    backgrounds: int = Field(default=0, description="Background generations")

    # Project counts
    total_projects: int = Field(default=0, description="Number of unique projects in queue")

    # ETA for the pending queue (None when nothing is queued/active)
    eta: Optional[QueueEta] = Field(default=None, description="Estimated time to complete the pending queue")

    # Set by the queue processor when ComfyUI items cannot start
    comfyui_wait: Optional[ComfyuiWaitInfo] = Field(default=None, description="Why ComfyUI items are waiting (None when they flow)")

    class Config:
        use_enum_values = False


class ReorderRequest(BaseModel):
    """Request to reorder queue items"""
    item_ids: List[str] = Field(..., description="Ordered list of item IDs")


class PriorityUpdateRequest(BaseModel):
    """Request to update item priority"""
    priority: int = Field(..., ge=0, le=1000, description="New priority value (lower = higher priority)")


class BulkActionRequest(BaseModel):
    """Request for bulk actions on queue items"""
    item_ids: List[str] = Field(..., description="List of item IDs to act upon")
