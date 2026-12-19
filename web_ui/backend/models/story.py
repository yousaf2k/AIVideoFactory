"""
Pydantic models for story data
"""
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict, Any
from enum import IntEnum

from web_ui.backend.models.scene_id import scene_id_validator, coerce_scene_id_list


class ProjectType(IntEnum):
    """Project type enumeration"""
    DOCUMENTARY = 1
    THEN_VS_NOW = 2
    MOVIE = 3
    ASMR_GLASS_CUTTING = 4


class MovieMetadata(BaseModel):
    """Movie metadata for ThenVsNow projects"""
    year: Optional[int] = Field(default=None, description="Movie release year")
    cast: List[str] = Field(default_factory=list, description="List of cast members with their roles")
    director: Optional[str] = Field(default=None, description="Movie director")
    genre: Optional[str] = Field(default=None, description="Movie genre")


class YouTubeMetadata(BaseModel):
    """YouTube metadata for video publishing"""
    title_options: List[str] = Field(default_factory=list, description="SEO-optimized title options")
    seo_keywords: List[str] = Field(default_factory=list, description="SEO keywords for discoverability")
    chapters: List[Dict[str, Any]] = Field(default_factory=list, description="Video chapters with timestamps")
    description_preview: Optional[str] = Field(default=None, description="First 200 characters of description")


class CharacterVariant(BaseModel):
    """An alternate reference sheet for a character — a different outfit,
    weapon state or appearance mode (e.g. 'battle-worn', 'with-ember').

    A variant REPLACES the base sheet in the character's <Picture> slot on
    shots (never adds one): sync_shot_video_refs picks the variant whose
    `scenes` list contains the shot's scene (auto assignment), while
    shot['character_variants'] overrides that per shot (manual assignment).
    """
    name: str = Field(..., description="Variant name, unique per character (e.g. 'battle-worn')")
    image_prompt: Optional[str] = Field(default=None, description="Full sheet prompt for this look")
    reference_image_path: Optional[str] = Field(default=None, description="Path to this variant's reference sheet image")
    scenes: List[str] = Field(default_factory=list, description="scene_id labels (text) where this variant auto-applies (empty = manual only)")

    # Legacy variant lists hold plain numbers — coerce to text labels
    _coerce_scenes = field_validator('scenes', mode='before')(coerce_scene_id_list)


class Character(BaseModel):
    """Character model for ThenVsNow projects"""
    name: str = Field(..., description="Character/Actor name")
    scene_id: Optional[str] = Field(default=None, description="scene_id label of the scene this character belongs to (text)")
    then_prompt: Optional[str] = Field(default=None, description="Prompt for THEN image (original appearance)")
    now_prompt: Optional[str] = Field(default=None, description="Prompt for NOW image (current appearance)")
    meeting_prompt: Optional[str] = Field(default=None, description="Prompt for meeting video")
    departure_prompt: Optional[str] = Field(default=None, description="Prompt for departure/transitional video")
    then_reference_image_path: Optional[str] = Field(default=None, description="Path to THEN reference photo for facial consistency")
    now_reference_image_path: Optional[str] = Field(default=None, description="Path to NOW reference photo for facial consistency")
    then_age: Optional[int] = Field(default=None, description="Age of character/actor during the 'Then' period")
    now_age: Optional[int] = Field(default=None, description="Current age of character/actor")

    # Non ThenVsNow Fields
    image_prompt: Optional[str] = Field(default=None, description="Combined character prompt (face and body)")
    character_reference_image_path: Optional[str] = Field(default=None, description="Path to character reference image")
    voice_type: Optional[str] = Field(default=None, description="Character voice type")
    personality: Optional[str] = Field(default=None, description="Character personality")
    attire: Optional[str] = Field(default=None, description="Character attire")
    variants: Optional[List[CharacterVariant]] = Field(default=None, description="Alternate reference sheets (outfits, weapon states); a variant whose 'scenes' list contains a shot's scene replaces the base sheet there")

    # Legacy stories store the character's scene_id as a number — coerce to text
    _coerce_scene = scene_id_validator('scene_id')


class Prop(BaseModel):
    """Story prop model — a recurring object that gets a product reference
    sheet (r2v projects). Sheets attach to shots via shot['props'] name
    matching in ProjectManager.sync_shot_video_refs."""
    name: str = Field(..., description="Prop display name (e.g. 'Excalibur')")
    description: Optional[str] = Field(default=None, description="Short prop description")
    image_prompt: Optional[str] = Field(default=None, description="Prompt used to generate the prop reference sheet")
    reference_image_path: Optional[str] = Field(default=None, description="Path to the prop reference sheet image")


class DialogueLine(BaseModel):
    """One scripted line of a scene's dialogue, in playing order.

    Movie screenplays carry these per scene; shot planning places every line
    into a shot's video prompt as lip-synced speech.
    """
    speaker: str = Field(..., description="Character name of the speaker (must match a story character)")
    line: str = Field(..., description="The exact words the character says")
    delivery: Optional[str] = Field(default=None, description="Short acting note (whispered, defiant, ...)")


class Scene(BaseModel):
    """Story scene model"""
    scene_name: Optional[str] = Field(default=None, description="Human-readable scene name (e.g., 'Main Cast', 'Supporting Cast')")
    location: str = Field(..., description="Scene location")
    characters: str = Field(..., description="Characters in scene")
    action: str = Field(..., description="Action happening")
    emotion: str = Field(..., description="Emotional tone")
    narration: str = Field(..., description="Narrator voice-over text")
    dialogue: List[DialogueLine] = Field(default_factory=list, description="Scripted lines spoken on screen, in playing order")
    scene_duration: Optional[int] = Field(default=None, description="Scene duration in seconds")
    narration_path: Optional[str] = Field(default=None, description="Active narration audio path")
    narration_paths: List[str] = Field(default_factory=list, description="All narration audio variations")
    music_prompt: Optional[str] = Field(default=None, description="Music style/mood prompt for scene background music")
    music_path: Optional[str] = Field(default=None, description="Active music audio path")
    music_paths: List[str] = Field(default_factory=list, description="All music audio variations")
    music_generated: bool = Field(default=False, description="Whether music has been generated")
    # Sticky generation seeds (ComfyUI reproducibility): rolled randomly on
    # first generation, then reused; a request-level seed overrides both.
    narration_seed: Optional[int] = Field(default=None, description="Seed used by the last (or next) ComfyUI TTS narration generation")
    music_seed: Optional[int] = Field(default=None, description="Seed used by the last (or next) ComfyUI scene music generation")
    set_prompt: Optional[str] = Field(default=None, description="Movie set background prompt (for ThenVsNow)")
    scene_image_path: Optional[str] = Field(default=None, description="Path to generated scene/set image (for departure video last frame)")
    background_image_path: Optional[str] = Field(default=None, description="Path to scene background image (uploaded or AI-generated)")
    background_generated: bool = Field(default=False, description="Whether background has been generated/uploaded")
    background_is_generated: bool = Field(default=False, description="True if AI-generated, False if uploaded")


class Story(BaseModel):
    """Story model"""
    title: str
    description: Optional[str] = None
    tags: Optional[List[str]] = Field(default_factory=list)
    thumbnail_prompt_16_9: Optional[str] = None
    thumbnail_prompt_9_16: Optional[str] = None
    style: str
    total_duration: Optional[int] = None
    scenes: List[Scene]
    project_type: ProjectType = Field(default=ProjectType.DOCUMENTARY, description="Project type (documentary or then_vs_now)")
    characters: Optional[List[Character]] = Field(default=None, description="Characters for ThenVsNow projects")
    props: Optional[List[Prop]] = Field(default=None, description="Recurring props for r2v reference-to-video projects")
    youtube_metadata: Optional[YouTubeMetadata] = Field(default=None, description="YouTube publishing metadata")
    movie_metadata: Optional[MovieMetadata] = Field(default=None, description="Movie metadata for ThenVsNow projects")

    class Config:
        json_schema_extra = {
            "example": {
                "title": "The Last Roman Kingdom",
                "style": "Ultra cinematic documentary",
                "scenes": [
                    {
                        "location": "Roman Colosseum",
                        "characters": "Gladiators",
                        "action": "Fighting",
                        "emotion": "Tense",
                        "narration": "The crowd roars...",
                        "scene_duration": 60
                    }
                ]
            }
        }


class UpdateStoryRequest(BaseModel):
    """Request to update story"""
    story: Dict[str, Any]


class RegenerateStoryRequest(BaseModel):
    """Request to regenerate story"""
    director: str = Field(default="default", description="New director to use")


class GenerateSceneNarrationRequest(BaseModel):
    """Request to generate narration for a scene"""
    tts_method: Optional[str] = Field(default=None, description="TTS method override")
    tts_workflow: Optional[str] = Field(default=None, description="TTS workflow key")
    voice: Optional[str] = Field(default=None, description="Voice override")
    seed: Optional[int] = Field(default=None, description="Specific ComfyUI TTS seed (None = sticky scene seed, rolling a random one on first generation)")


class GenerateSceneMusicRequest(BaseModel):
    """Request to generate music for a scene"""
    force: bool = Field(default=False, description="Force regeneration even if music exists")
    mode: Optional[str] = Field(default=None, description="Music generation mode: 'comfyui' or 'geminiweb' (None = config default)")
    workflow: Optional[str] = Field(default=None, description="Specific music workflow to use (comfyui mode)")
    prompt_override: Optional[str] = Field(default=None, description="Override the scene music prompt")
    seed: Optional[int] = Field(default=None, description="Specific ComfyUI seed (None = sticky scene seed, rolling a random one on first generation)")


class BatchGenerateNarrationRequest(BaseModel):
    """Request to batch generate narration for multiple scenes"""
    scene_indices: List[str] = Field(..., description="List of scene_id labels from story.json (text; e.g. '1', '2', ...)")
    tts_method: Optional[str] = None
    tts_workflow: Optional[str] = None
    voice: Optional[str] = None
    seed: Optional[int] = Field(default=None, description="Specific ComfyUI TTS seed applied to every scene (None = per-scene sticky seeds)")

    # Legacy callers send plain numbers — coerce to text labels
    _coerce_indices = field_validator('scene_indices', mode='before')(coerce_scene_id_list)


class SelectSceneNarrationRequest(BaseModel):
    """Request to select active narration for a scene"""
    narration_path: str = Field(..., description="Relative path of the narration variation to set as active")


class BackgroundGenerationRequest(BaseModel):
    """Request to generate scene background"""
    prompt: Optional[str] = Field(default=None, description="Prompt override")
    negative_prompt: Optional[str] = Field(default=None, description="Negative prompt")
    seed: Optional[int] = Field(default=None, description="Generation seed")
    width: Optional[int] = Field(default=None, description="Image width")
    height: Optional[int] = Field(default=None, description="Image height")
    workflow: Optional[str] = Field(default=None, description="ComfyUI workflow override")
    image_model: Optional[str] = Field(default=None, description="Image model selection")
    background_style: Optional[str] = Field(default=None, description="Named-style text (styles.json) appended to the end of the background prompt")
    flow_model: Optional[str] = Field(default=None, description="Exact Flow model picker value (mode 'flow' image generations)")
    template: Optional[str] = Field(default=None, description="System sheet prompt template name (templates/ folder, Backgrounds kind) — rendered with {description}/{Style} filled, replaces the built-in grid")
    template_values: Optional[Dict[str, str]] = Field(default=None, description="User-filled template placeholder values (e.g. the chosen Style)")
