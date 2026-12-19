"""
Configuration API endpoints
"""
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, BeforeValidator, Field
from typing import Annotated, Optional, Any
import sys
import os
import re
import logging
from typing import Optional, Dict, Tuple

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../.."))

from core.director_loader import list_directors, get_director_loader
from core.workflow_loader import get_workflow_loader
from core.config_utils import update_env_config
import asyncio
import threading
import subprocess
import time

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/config", tags=["config"])

# --------------------------------------------------------------------------
# Declarative registry of environment-backed settings editable from the Web UI
# Configuration page. field name (lowercase env key) -> (ENV_KEY, config
# attribute, python type). "attr" differs from ENV_KEY only where config.py
# names the constant differently (e.g. GEMINI_MODEL -> GEMINI_TEXT_MODEL).
# The GET endpoint returns every field; POST writes to .env, the config
# module and os.environ so changes apply live and persist across restarts.
# --------------------------------------------------------------------------
_CONFIG_FIELDS: Dict[str, Tuple[str, str, str]] = {
    # LLM providers
    "llm_provider":                 ("LLM_PROVIDER", "LLM_PROVIDER", "str"),
    "gemini_model":                 ("GEMINI_MODEL", "GEMINI_TEXT_MODEL", "str"),
    "gemini_base_url":              ("GEMINI_BASE_URL", "GEMINI_BASE_URL", "str"),
    "openai_model":                 ("OPENAI_MODEL", "OPENAI_MODEL", "str"),
    "openai_base_url":              ("OPENAI_BASE_URL", "OPENAI_BASE_URL", "str"),
    "anthropic_model":              ("ANTHROPIC_MODEL", "ANTHROPIC_MODEL", "str"),
    "anthropic_base_url":           ("ANTHROPIC_BASE_URL", "ANTHROPIC_BASE_URL", "str"),
    "zhipu_base_url":               ("ZHIPU_BASE_URL", "ZHIPU_BASE_URL", "str"),
    "qwen_model":                   ("QWEN_MODEL", "QWEN_MODEL", "str"),
    "qwen_base_url":                ("QWEN_BASE_URL", "QWEN_BASE_URL", "str"),
    "kimi_model":                   ("KIMI_MODEL", "KIMI_MODEL", "str"),
    "kimi_base_url":                ("KIMI_BASE_URL", "KIMI_BASE_URL", "str"),
    "zhipu_model":                  ("ZHIPU_MODEL", "ZHIPU_MODEL", "str"),
    "deepseek_model":               ("DEEPSEEK_MODEL", "DEEPSEEK_MODEL", "str"),
    "deepseek_base_url":            ("DEEPSEEK_BASE_URL", "DEEPSEEK_BASE_URL", "str"),
    "ollama_base_url":              ("OLLAMA_BASE_URL", "OLLAMA_BASE_URL", "str"),
    "ollama_model":                 ("OLLAMA_MODEL", "OLLAMA_MODEL", "str"),
    "lmstudio_base_url":            ("LMSTUDIO_BASE_URL", "LMSTUDIO_BASE_URL", "str"),
    "lmstudio_model":               ("LMSTUDIO_MODEL", "LMSTUDIO_MODEL", "str"),
    "strata_base_url":              ("STRATA_BASE_URL", "STRATA_BASE_URL", "str"),
    "strata_model":                 ("STRATA_MODEL", "STRATA_MODEL", "str"),
    "chatjimmy_base_url":           ("CHATJIMMY_BASE_URL", "CHATJIMMY_BASE_URL", "str"),
    "chatjimmy_model":              ("CHATJIMMY_MODEL", "CHATJIMMY_MODEL", "str"),
    "chatjimmy_system_prompt":      ("CHATJIMMY_SYSTEM_PROMPT", "CHATJIMMY_SYSTEM_PROMPT", "str"),
    "chatjimmy_top_k":              ("CHATJIMMY_TOP_K", "CHATJIMMY_TOP_K", "int"),
    "llm_max_tokens":               ("LLM_MAX_TOKENS", "LLM_MAX_TOKENS", "int"),
    # AI Agent Assistant (Web UI left-panel agent)
    "agent_llm_provider":           ("AGENT_LLM_PROVIDER", "AGENT_LLM_PROVIDER", "str"),
    "agent_llm_model":              ("AGENT_LLM_MODEL", "AGENT_LLM_MODEL", "str"),
    "agent_max_iterations":         ("AGENT_MAX_ITERATIONS", "AGENT_MAX_ITERATIONS", "int"),
    "agent_allow_dangerous_tools":  ("AGENT_ALLOW_DANGEROUS_TOOLS", "AGENT_ALLOW_DANGEROUS_TOOLS", "bool"),
    "agent_file_search_use_shell":  ("AGENT_FILE_SEARCH_USE_SHELL", "AGENT_FILE_SEARCH_USE_SHELL", "bool"),
    "agent_max_tool_result_chars":  ("AGENT_MAX_TOOL_RESULT_CHARS", "AGENT_MAX_TOOL_RESULT_CHARS", "int"),
    "shot_generation_batch_size":   ("SHOT_GENERATION_BATCH_SIZE", "SHOT_GENERATION_BATCH_SIZE", "int"),
    "max_parallel_batch_threads":   ("MAX_PARALLEL_BATCH_THREADS", "MAX_PARALLEL_BATCH_THREADS", "int"),
    # Per-provider tuning overrides (empty string = inherit the global value)
    "gemini_max_tokens":            ("GEMINI_MAX_TOKENS", "GEMINI_MAX_TOKENS", "str"),
    "gemini_shot_batch_size":       ("GEMINI_SHOT_BATCH_SIZE", "GEMINI_SHOT_BATCH_SIZE", "str"),
    "gemini_parallel_batch_threads": ("GEMINI_PARALLEL_BATCH_THREADS", "GEMINI_PARALLEL_BATCH_THREADS", "str"),
    "openai_max_tokens":            ("OPENAI_MAX_TOKENS", "OPENAI_MAX_TOKENS", "str"),
    "openai_shot_batch_size":       ("OPENAI_SHOT_BATCH_SIZE", "OPENAI_SHOT_BATCH_SIZE", "str"),
    "openai_parallel_batch_threads": ("OPENAI_PARALLEL_BATCH_THREADS", "OPENAI_PARALLEL_BATCH_THREADS", "str"),
    "anthropic_max_tokens":         ("ANTHROPIC_MAX_TOKENS", "ANTHROPIC_MAX_TOKENS", "str"),
    "anthropic_shot_batch_size":    ("ANTHROPIC_SHOT_BATCH_SIZE", "ANTHROPIC_SHOT_BATCH_SIZE", "str"),
    "anthropic_parallel_batch_threads": ("ANTHROPIC_PARALLEL_BATCH_THREADS", "ANTHROPIC_PARALLEL_BATCH_THREADS", "str"),
    "zhipu_max_tokens":             ("ZHIPU_MAX_TOKENS", "ZHIPU_MAX_TOKENS", "str"),
    "zhipu_shot_batch_size":        ("ZHIPU_SHOT_BATCH_SIZE", "ZHIPU_SHOT_BATCH_SIZE", "str"),
    "zhipu_parallel_batch_threads": ("ZHIPU_PARALLEL_BATCH_THREADS", "ZHIPU_PARALLEL_BATCH_THREADS", "str"),
    "qwen_max_tokens":              ("QWEN_MAX_TOKENS", "QWEN_MAX_TOKENS", "str"),
    "qwen_shot_batch_size":         ("QWEN_SHOT_BATCH_SIZE", "QWEN_SHOT_BATCH_SIZE", "str"),
    "qwen_parallel_batch_threads":  ("QWEN_PARALLEL_BATCH_THREADS", "QWEN_PARALLEL_BATCH_THREADS", "str"),
    "kimi_max_tokens":              ("KIMI_MAX_TOKENS", "KIMI_MAX_TOKENS", "str"),
    "kimi_shot_batch_size":         ("KIMI_SHOT_BATCH_SIZE", "KIMI_SHOT_BATCH_SIZE", "str"),
    "kimi_parallel_batch_threads":  ("KIMI_PARALLEL_BATCH_THREADS", "KIMI_PARALLEL_BATCH_THREADS", "str"),
    "deepseek_max_tokens":          ("DEEPSEEK_MAX_TOKENS", "DEEPSEEK_MAX_TOKENS", "str"),
    "deepseek_shot_batch_size":     ("DEEPSEEK_SHOT_BATCH_SIZE", "DEEPSEEK_SHOT_BATCH_SIZE", "str"),
    "deepseek_parallel_batch_threads": ("DEEPSEEK_PARALLEL_BATCH_THREADS", "DEEPSEEK_PARALLEL_BATCH_THREADS", "str"),
    "ollama_max_tokens":            ("OLLAMA_MAX_TOKENS", "OLLAMA_MAX_TOKENS", "str"),
    "ollama_shot_batch_size":       ("OLLAMA_SHOT_BATCH_SIZE", "OLLAMA_SHOT_BATCH_SIZE", "str"),
    "ollama_parallel_batch_threads": ("OLLAMA_PARALLEL_BATCH_THREADS", "OLLAMA_PARALLEL_BATCH_THREADS", "str"),
    "lmstudio_max_tokens":          ("LMSTUDIO_MAX_TOKENS", "LMSTUDIO_MAX_TOKENS", "str"),
    "lmstudio_shot_batch_size":     ("LMSTUDIO_SHOT_BATCH_SIZE", "LMSTUDIO_SHOT_BATCH_SIZE", "str"),
    "lmstudio_parallel_batch_threads": ("LMSTUDIO_PARALLEL_BATCH_THREADS", "LMSTUDIO_PARALLEL_BATCH_THREADS", "str"),
    "strata_max_tokens":            ("STRATA_MAX_TOKENS", "STRATA_MAX_TOKENS", "str"),
    "strata_shot_batch_size":       ("STRATA_SHOT_BATCH_SIZE", "STRATA_SHOT_BATCH_SIZE", "str"),
    "strata_parallel_batch_threads": ("STRATA_PARALLEL_BATCH_THREADS", "STRATA_PARALLEL_BATCH_THREADS", "str"),
    "chatjimmy_max_tokens":         ("CHATJIMMY_MAX_TOKENS", "CHATJIMMY_MAX_TOKENS", "str"),
    "chatjimmy_shot_batch_size":    ("CHATJIMMY_SHOT_BATCH_SIZE", "CHATJIMMY_SHOT_BATCH_SIZE", "str"),
    "chatjimmy_parallel_batch_threads": ("CHATJIMMY_PARALLEL_BATCH_THREADS", "CHATJIMMY_PARALLEL_BATCH_THREADS", "str"),
    # Thinking / reasoning effort per provider (custom values pass through)
    "zhipu_reasoning_effort":       ("ZHIPU_REASONING_EFFORT", "ZHIPU_REASONING_EFFORT", "str"),
    "openai_reasoning_effort":      ("OPENAI_REASONING_EFFORT", "OPENAI_REASONING_EFFORT", "str"),
    "anthropic_thinking_level":     ("ANTHROPIC_THINKING_LEVEL", "ANTHROPIC_THINKING_LEVEL", "str"),
    "gemini_thinking_level":        ("GEMINI_THINKING_LEVEL", "GEMINI_THINKING_LEVEL", "str"),
    "deepseek_thinking_level":      ("DEEPSEEK_THINKING_LEVEL", "DEEPSEEK_THINKING_LEVEL", "str"),
    "qwen_thinking_level":          ("QWEN_THINKING_LEVEL", "QWEN_THINKING_LEVEL", "str"),
    "kimi_thinking_level":          ("KIMI_THINKING_LEVEL", "KIMI_THINKING_LEVEL", "str"),
    "ollama_thinking_level":        ("OLLAMA_THINKING_LEVEL", "OLLAMA_THINKING_LEVEL", "str"),
    "lmstudio_thinking_level":      ("LMSTUDIO_THINKING_LEVEL", "LMSTUDIO_THINKING_LEVEL", "str"),
    "strata_thinking_level":        ("STRATA_THINKING_LEVEL", "STRATA_THINKING_LEVEL", "str"),
    "chatjimmy_thinking_level":     ("CHATJIMMY_THINKING_LEVEL", "CHATJIMMY_THINKING_LEVEL", "str"),
    # Generation engines
    "image_generation_mode":        ("IMAGE_GENERATION_MODE", "IMAGE_GENERATION_MODE", "str"),
    "image_workflow":               ("IMAGE_WORKFLOW", "IMAGE_WORKFLOW", "str"),
    "video_generation_mode":        ("VIDEO_GENERATION_MODE", "VIDEO_GENERATION_MODE", "str"),
    "video_workflow":               ("VIDEO_WORKFLOW", "VIDEO_WORKFLOW", "str"),
    "soundfx_workflow":             ("SOUNDFX_WORKFLOW", "SOUNDFX_WORKFLOW", "str"),
    "music_generation_mode":        ("MUSIC_GENERATION_MODE", "MUSIC_GENERATION_MODE", "str"),
    "music_workflow":               ("MUSIC_WORKFLOW", "MUSIC_WORKFLOW", "str"),
    "prompt_mode":                  ("PROMPT_MODE", "DEFAULT_PROMPT_MODE", "str"),
    # ComfyUI
    "comfy_url":                    ("COMFY_URL", "COMFY_URL", "str"),
    "comfy_output_dir":             ("COMFY_OUTPUT_DIR", "COMFY_OUTPUT_DIR", "str"),
    "comfy_input_dir":              ("COMFY_INPUT_DIR", "COMFY_INPUT_DIR", "str"),
    # Image & video defaults
    "image_aspect_ratio":           ("IMAGE_ASPECT_RATIO", "IMAGE_ASPECT_RATIO", "str"),
    "image_resolution":             ("IMAGE_RESOLUTION", "IMAGE_RESOLUTION", "str"),
    "video_aspect_ratio":           ("VIDEO_ASPECT_RATIO", "VIDEO_ASPECT_RATIO", "str"),
    "video_resolution":             ("VIDEO_RESOLUTION", "VIDEO_RESOLUTION", "str"),
    "target_video_length":          ("TARGET_VIDEO_LENGTH", "TARGET_VIDEO_LENGTH", "int"),
    "default_shot_length":          ("DEFAULT_SHOT_LENGTH", "DEFAULT_SHOT_LENGTH", "float"),
    # Narration / TTS
    "generate_narration":           ("GENERATE_NARRATION", "GENERATE_NARRATION", "bool"),
    "tts_method":                   ("TTS_METHOD", "TTS_METHOD", "str"),
    "tts_workflow":                 ("TTS_WORKFLOW", "TTS_WORKFLOW", "str"),
    "tts_voice":                    ("TTS_VOICE", "TTS_VOICE", "str"),
    "elevenlabs_model":             ("ELEVENLABS_MODEL", "ELEVENLABS_MODEL", "str"),
    "elevenlabs_stability":         ("ELEVENLABS_STABILITY", "ELEVENLABS_STABILITY", "float"),
    "elevenlabs_similarity":        ("ELEVENLABS_SIMILARITY", "ELEVENLABS_SIMILARITY", "float"),
    # Performance & reliability
    "concurrent_comfyui_limit":     ("CONCURRENT_COMFYUI_LIMIT", "CONCURRENT_COMFYUI_LIMIT", "int"),
    "concurrent_gemini_limit":      ("CONCURRENT_GEMINI_LIMIT", "CONCURRENT_GEMINI_LIMIT", "int"),
    "concurrent_geminiweb_limit":   ("CONCURRENT_GEMINIWEB_LIMIT", "CONCURRENT_GEMINIWEB_LIMIT", "int"),
    "concurrent_default_limit":     ("CONCURRENT_DEFAULT_LIMIT", "CONCURRENT_DEFAULT_LIMIT", "int"),
    "concurrent_generation_limit":  ("CONCURRENT_GENERATION_LIMIT", "CONCURRENT_GENERATION_LIMIT", "int"),
    "flow_project_concurrency":     ("FLOW_PROJECT_CONCURRENCY", "FLOW_PROJECT_CONCURRENCY", "int"),
    "video_render_timeout":         ("VIDEO_RENDER_TIMEOUT", "VIDEO_RENDER_TIMEOUT", "int"),
    "image_generation_max_retries": ("IMAGE_GENERATION_MAX_RETRIES", "IMAGE_GENERATION_MAX_RETRIES", "int"),
    "image_generation_retry_delay": ("IMAGE_GENERATION_RETRY_DELAY", "IMAGE_GENERATION_RETRY_DELAY", "int"),
    "continue_on_partial_image_failure": ("CONTINUE_ON_PARTIAL_IMAGE_FAILURE", "CONTINUE_ON_PARTIAL_IMAGE_FAILURE", "bool"),
    # Browser automation (GeminiWeb / Flow)
    "geminiweb_model":              ("GEMINIWEB_MODEL", "GEMINIWEB_MODEL", "str"),
    "geminiweb_thinking":           ("GEMINIWEB_THINKING", "GEMINIWEB_THINKING", "str"),
    "geminiweb_default_mode":       ("GEMINIWEB_DEFAULT_MODE", "GEMINIWEB_DEFAULT_MODE", "str"),
    "geminiweb_timeout":            ("GEMINIWEB_TIMEOUT", "GEMINIWEB_TIMEOUT", "int"),
    "geminiweb_chat_lock_timeout":  ("GEMINIWEB_CHAT_LOCK_TIMEOUT", "GEMINIWEB_CHAT_LOCK_TIMEOUT", "int"),
    "geminiweb_chrome_profile":     ("GEMINIWEB_CHROME_PROFILE", "GEMINIWEB_CHROME_PROFILE", "str"),
    "flowweb_url":                  ("FLOWWEB_URL", "FLOWWEB_URL", "str"),
    "flowweb_timeout":              ("FLOWWEB_TIMEOUT", "FLOWWEB_TIMEOUT", "int"),
    "flow_image_model":             ("FLOW_IMAGE_MODEL", "FLOW_IMAGE_MODEL", "str"),
    "flow_image_outputs":           ("FLOW_IMAGE_OUTPUTS", "FLOW_IMAGE_OUTPUTS", "str"),
    # Watermark removal
    "watermark_removal_method":     ("WATERMARK_REMOVAL_METHOD", "WATERMARK_REMOVAL_METHOD", "str"),
    "gemini_watermark_tool_image":  ("GEMINI_WATERMARK_TOOL_IMAGE", "GEMINI_WATERMARK_TOOL_IMAGE", "str"),
    "gemini_watermark_tool_video":  ("GEMINI_WATERMARK_TOOL_VIDEO", "GEMINI_WATERMARK_TOOL_VIDEO", "str"),
    # Paths & storage
    "output_dir":                   ("OUTPUT_DIR", "OUTPUT_DIR", "str"),
    "asset_library_dirs":           ("ASSET_LIBRARY_DIRS", "ASSET_LIBRARY_DIRS", "str"),
    # Web UI server
    "web_ui_enabled":               ("WEB_UI_ENABLED", "WEB_UI_ENABLED", "bool"),
    "backend_host":                 ("BACKEND_HOST", "BACKEND_HOST", "str"),
    "backend_port":                 ("BACKEND_PORT", "BACKEND_PORT", "int"),
    "backend_bind_host":            ("BACKEND_BIND_HOST", "BACKEND_BIND_HOST", "str"),
    "frontend_host":                ("FRONTEND_HOST", "FRONTEND_HOST", "str"),
    "frontend_port":                ("FRONTEND_PORT", "FRONTEND_PORT", "int"),
    "frontend_bind_host":           ("FRONTEND_BIND_HOST", "FRONTEND_BIND_HOST", "str"),
    "web_ui_cors_origins":          ("WEB_UI_CORS_ORIGINS", "WEB_UI_CORS_ORIGINS", "str"),
}

# Write-only secret fields (API keys). GET never returns their values, only
# "<field>_set": true/false flags. POST only applies non-empty values.
_SECRET_FIELDS: Dict[str, str] = {
    "gemini_api_key":     "GEMINI_API_KEY",
    "openai_api_key":     "OPENAI_API_KEY",
    "anthropic_api_key":  "ANTHROPIC_API_KEY",
    "zhipu_api_key":      "ZHIPU_API_KEY",
    "qwen_api_key":       "QWEN_API_KEY",
    "kimi_api_key":       "KIMI_API_KEY",
    "deepseek_api_key":   "DEEPSEEK_API_KEY",
    "elevenlabs_api_key": "ELEVENLABS_API_KEY",
}

def _stringify(v):
    """Coerce JSON numbers/bools to string before str validation (Pydantic v2
    refuses int->str). Number inputs for override fields send numbers."""
    return v if v is None or isinstance(v, str) else str(v)


_FIELD_TYPE_MAP = {"str": (str, Optional[Annotated[str, BeforeValidator(_stringify)]]),
                   "int": (int, Optional[int]),
                   "float": (float, Optional[float]), "bool": (bool, Optional[bool])}


def _build_update_model():
    """Generate UpdateConfigRequest from the registry so the request model
    always matches the editable fields (plus the special playwright_browser)."""
    import pydantic
    fields = {}
    for name, (_, _, ftype) in _CONFIG_FIELDS.items():
        fields[name] = (_FIELD_TYPE_MAP[ftype][1], None)
    for name in _SECRET_FIELDS:
        fields[name] = (Optional[str], None)
    fields["playwright_browser"] = (Optional[str], None)
    return pydantic.create_model("UpdateConfigRequest", **fields)


UpdateConfigRequest = _build_update_model()


def _coerce_value(value, ftype: str):
    """Coerce an incoming value to the field's python type."""
    if ftype == "int":
        return int(float(value))
    if ftype == "float":
        return float(value)
    if ftype == "bool":
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("1", "true", "yes", "on")
    return str(value)


class UpdateDirectorRequest(BaseModel):
    """Request to update an director prompt file"""
    content: str


class CreateDirectorRequest(BaseModel):
    """Request to create a new director prompt file"""
    director_type: str
    director_id: str
    content: str = ""


class UpdateWorkflowRequest(BaseModel):
    """Request to update a workflow JSON file"""
    content: str


class WorkflowStepsRequest(BaseModel):
    """Save (or, with null steps, clear) a workflow's per-workflow Steps override"""
    category: str = Field(..., description="Workflow registry category: video, image, music, soundfx, or tts")
    workflow: str = Field(..., description="Workflow key from the registry (e.g. wan22_workflow)")
    steps: Optional[int] = Field(default=None, ge=1, le=200, description="Steps value; null resets to the workflow default")


@router.get("/styles")
async def get_styles():
    """Named generation styles (styles.json) for the UI dropdowns. The file is
    re-read on every call, so edits apply without a backend restart."""
    import config
    return {"background_styles": config.load_background_styles()}


class SheetTemplateRequest(BaseModel):
    """Create/save a system sheet prompt template"""
    kind: str = Field(..., description="Template kind: 'character', 'prop', 'background', or 'shared'")
    name: str = Field(..., description="Template name (becomes the .md filename)")
    content: str = Field(default="", description="Template text with {placeholder} fields")


@router.get("/sheet-templates")
async def get_sheet_templates(kind: str):
    """System sheet prompt templates of one kind (committed templates/ folder).
    Re-read on every call, so edits from the Assets page apply immediately."""
    from core.sheet_templates import list_sheet_templates
    try:
        return {"templates": list_sheet_templates(kind)}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/sheet-template")
async def get_sheet_template(kind: str, name: str):
    """Content of one system sheet template ({@...} references inlined)."""
    from core.sheet_templates import read_sheet_template
    try:
        return {"kind": kind, "name": name, "content": read_sheet_template(kind, name)}
    except FileNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/sheet-template")
async def create_sheet_template(kind: str, name: str, request: SheetTemplateRequest):
    """Create a new system sheet template (refuses to overwrite)."""
    from core.sheet_templates import create_sheet_template as _create
    try:
        _create(kind, name, request.content)
        return {"status": "created", "kind": kind, "name": name}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.put("/sheet-template")
async def save_sheet_template(kind: str, name: str, request: SheetTemplateRequest):
    """Save (overwrite) an existing system sheet template."""
    from core.sheet_templates import save_sheet_template as _save
    try:
        _save(kind, name, request.content)
        return {"status": "saved", "kind": kind, "name": name}
    except FileNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.delete("/sheet-template")
async def delete_sheet_template(kind: str, name: str):
    """Delete a system sheet template (the repo keeps history in source control)."""
    from core.sheet_templates import delete_sheet_template as _delete
    try:
        _delete(kind, name)
        return {"status": "deleted", "kind": kind, "name": name}
    except FileNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/directors")
async def get_directors():
    """Get list of available directors for each stage"""
    try:
        # List all directors
        all_directors = list_directors()

        # Group by type
        directors_by_type = {
            "story": [],
            "shots": [],
        }

        for director_info in all_directors:
            director_type = director_info.get("type", "unknown")
            director_id = director_info.get("id", "unknown")
            director_name = director_info.get("name", director_id)

            category = None
            if "/" in director_id:
                category, name = director_id.split("/", 1)
                director_name = name.replace('_', ' ').title()

            if director_type in directors_by_type:
                item = {
                    "id": director_id,
                    "name": director_name,
                    "type": director_type
                }
                if category:
                    item["category"] = category
                directors_by_type[director_type].append(item)

        # Sort alphabetically by name
        for director_type in directors_by_type:
            directors_by_type[director_type].sort(key=lambda x: x["name"])

        return directors_by_type

    except Exception as e:
        logger.error(f"Error listing directors: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to list directors: {str(e)}"
        )


def _models_registry() -> dict:
    """{provider: [model ids]} from models.json (empty dict on any error)."""
    try:
        from core import model_registry
        return {p: model_registry.get_model_ids(p)
                for p in model_registry.load_models_config().get("providers", {})}
    except Exception as e:
        logger.warning(f"Could not load models registry: {e}")
        return {}


def _supported_thinking_levels(provider: str) -> list:
    """Standard thinking levels the provider's configured model supports.

    Levels mapped to null in the model's thinkingLevelMap (unsupported) are
    excluded so they never appear in the Settings dropdown.
    """
    import config
    try:
        from core import model_registry
        model_attr = "GEMINI_TEXT_MODEL" if provider == "gemini" else f"{provider.upper()}_MODEL"
        model = getattr(config, model_attr, "") or ""
        return model_registry.supported_thinking_levels(provider, model)
    except Exception as e:
        logger.warning(f"Could not resolve supported thinking levels for {provider}: {e}")
        return list(getattr(config, 'THINKING_LEVELS', []))


def _thinking_level_maps() -> dict:
    """{provider: {model_id: thinkingLevelMap}} for live UI filtering."""
    try:
        from core import model_registry
        return model_registry.get_thinking_level_maps()
    except Exception as e:
        logger.warning(f"Could not load thinking level maps: {e}")
        return {}


@router.get("")
async def get_config():
    """Get all configuration values (secrets excluded, only *_set flags)"""
    try:
        import config

        safe_config = {}
        for name, (_, attr, ftype) in _CONFIG_FIELDS.items():
            value = getattr(config, attr, None)
            if value is None:
                value = os.environ.get(_CONFIG_FIELDS[name][0], "")
            safe_config[name] = value

        # Extra read-only context for the UI dropdowns and defaults
        safe_config.update({
            "default_story_director": getattr(config, 'DEFAULT_STORY_DIRECTOR', 'default'),
            "default_shots_director": getattr(config, 'DEFAULT_SHOTS_DIRECTOR', 'default'),
            "default_max_shots": getattr(config, 'DEFAULT_MAX_SHOTS', 0),
            "available_video_workflows": list(getattr(config, 'VIDEO_WORKFLOWS', {}).keys()),
            "available_image_workflows": list(getattr(config, 'IMAGE_WORKFLOWS', {}).keys()),
            "available_soundfx_workflows": list(getattr(config, 'SOUNDFX_WORKFLOWS', {}).keys()),
            "available_music_workflows": list(getattr(config, 'MUSIC_WORKFLOWS', {}).keys()),
            "available_tts_workflows": list(getattr(config, 'TTS_WORKFLOWS', {}).keys()),
            "music_generation_mode": getattr(config, 'MUSIC_GENERATION_MODE', 'comfyui'),
            # Thinking/reasoning levels per provider (drives the Settings dropdown
            # + custom level input; THINKING_CONFIG_FIELDS maps provider -> field).
            # Options are filtered to the levels each provider's configured model
            # supports (null in its thinkingLevelMap = hidden); the full maps are
            # served so the UI re-filters live when the selected model changes.
            "thinking_options": {
                p: _supported_thinking_levels(p)
                for p in getattr(config, 'THINKING_CONFIG_FIELDS', {})
            },
            "thinking_level_maps": _thinking_level_maps(),
            "thinking_config_fields": dict(getattr(config, 'THINKING_CONFIG_FIELDS', {})),
            # Available models per provider from models.json (PI format registry)
            "models_registry": {p: ms for p, ms in
                                _models_registry().items() if ms},
            # playwright_browser combines PLAYWRIGHT_BROWSER + PLAYWRIGHT_CHANNEL
            "playwright_browser": (
                getattr(config, 'PLAYWRIGHT_CHANNEL', '') if getattr(config, 'PLAYWRIGHT_CHANNEL', '') in ['chrome', 'msedge']
                else getattr(config, 'PLAYWRIGHT_BROWSER', 'chromium')
            ),
        })

        # WEB_UI_CORS_ORIGINS is a list in config; expose it comma-separated
        if isinstance(safe_config.get("web_ui_cors_origins"), (list, tuple)):
            safe_config["web_ui_cors_origins"] = ",".join(safe_config["web_ui_cors_origins"])

        # Secret fields: only expose whether a value is configured
        for name, env_key in _SECRET_FIELDS.items():
            safe_config[f"{name}_set"] = bool(getattr(config, env_key, "") or os.environ.get(env_key, ""))

        return safe_config

    except Exception as e:
        logger.error(f"Error getting config: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get config: {str(e)}"
        )


@router.post("")
async def update_config(request: UpdateConfigRequest):
    """Update global configuration (writes .env and applies live)"""
    try:
        import config

        updates = request.model_dump(exclude_unset=True)
        env_updates = {}   # ENV_KEY -> string value written to .env / os.environ
        attr_updates = {}  # config attribute -> coerced python value

        for name, value in updates.items():
            if value is None:
                continue

            if name in _SECRET_FIELDS:
                if str(value).strip() == "":
                    continue  # empty means "keep existing key"
                env_key = _SECRET_FIELDS[name]
                env_updates[env_key] = str(value)
                attr_updates[env_key] = str(value)
                continue

            if name == "playwright_browser":
                # Browser + channel are set together: chrome/msedge select the
                # chromium engine with a channel, everything else stands alone
                browser = str(value)
                if browser in ["chrome", "msedge"]:
                    env_updates["PLAYWRIGHT_BROWSER"] = "chromium"
                    env_updates["PLAYWRIGHT_CHANNEL"] = browser
                    attr_updates["PLAYWRIGHT_BROWSER"] = "chromium"
                    attr_updates["PLAYWRIGHT_CHANNEL"] = browser
                else:
                    env_updates["PLAYWRIGHT_BROWSER"] = browser
                    env_updates["PLAYWRIGHT_CHANNEL"] = ""
                    attr_updates["PLAYWRIGHT_BROWSER"] = browser
                    attr_updates["PLAYWRIGHT_CHANNEL"] = ""
                continue

            env_key, attr, ftype = _CONFIG_FIELDS[name]
            coerced = _coerce_value(value, ftype)
            if name == "web_ui_cors_origins":
                # config stores CORS origins as a list
                coerced = [c.strip() for c in str(coerced).split(",") if c.strip()]
            if ftype == "bool":
                env_updates[env_key] = "true" if coerced else "false"
            else:
                env_updates[env_key] = str(coerced)
            attr_updates[attr] = coerced

        if env_updates:
            apply_env_updates(env_updates, attr_updates)

        return {"status": "success", "message": "Configuration updated. Restart may be required for some changes."}

    except Exception as e:
        logger.error(f"Error updating config: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to update config: {str(e)}"
        )


# Engine concurrency limits live inside the CONCURRENT_GENERATION_LIMITS dict
# rather than as module attributes: which engines each env key drives, so a
# change applies live.
_ENGINE_LIMIT_KEYS: Dict[str, Tuple[str, ...]] = {
    "CONCURRENT_COMFYUI_LIMIT": ("comfyui",),
    "CONCURRENT_GEMINI_LIMIT": ("gemini",),
    "CONCURRENT_GEMINIWEB_LIMIT": ("geminiweb", "flow"),
    "CONCURRENT_DEFAULT_LIMIT": ("default",),
}


def apply_env_updates(env_updates: Dict[str, str], attr_updates: Dict[str, Any]) -> None:
    """Persist env-backed settings to .env and apply them live: the config
    module and os.environ (so subprocesses see them too). Only attributes the
    config module actually exposes are set; the engine concurrency limits are
    updated inside their dict. Used by the Configuration page and by the
    ComfyUI servers API (the default server's URL / directories / concurrency
    are .env settings)."""
    if not env_updates:
        return

    import config

    env_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../.env"))
    update_env_config(env_updates, env_path=env_path)

    for attr, value in attr_updates.items():
        if hasattr(config, attr):
            setattr(config, attr, value)
    for env_key, env_value in env_updates.items():
        os.environ[env_key] = env_value
        limits = getattr(config, "CONCURRENT_GENERATION_LIMITS", None)
        for engine in _ENGINE_LIMIT_KEYS.get(env_key, ()):
            if isinstance(limits, dict):
                try:
                    limits[engine] = int(float(env_value))
                except (TypeError, ValueError):
                    pass


# provider -> (model attr, api-key attr or None for local, base-url attr).
# Used to overlay unsaved form values onto the saved config for live tests.
_PROVIDER_ATTRS: Dict[str, Tuple[str, Optional[str], Optional[str]]] = {
    "gemini":   ("GEMINI_TEXT_MODEL", "GEMINI_API_KEY", "GEMINI_BASE_URL"),
    "openai":   ("OPENAI_MODEL", "OPENAI_API_KEY", "OPENAI_BASE_URL"),
    "anthropic": ("ANTHROPIC_MODEL", "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"),
    "zhipu":    ("ZHIPU_MODEL", "ZHIPU_API_KEY", "ZHIPU_BASE_URL"),
    "qwen":     ("QWEN_MODEL", "QWEN_API_KEY", "QWEN_BASE_URL"),
    "kimi":     ("KIMI_MODEL", "KIMI_API_KEY", "KIMI_BASE_URL"),
    "deepseek": ("DEEPSEEK_MODEL", "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL"),
    "ollama":   ("OLLAMA_MODEL", None, "OLLAMA_BASE_URL"),
    "lmstudio": ("LMSTUDIO_MODEL", None, "LMSTUDIO_BASE_URL"),
    "strata":   ("STRATA_MODEL", None, "STRATA_BASE_URL"),
    "chatjimmy": ("CHATJIMMY_MODEL", None, "CHATJIMMY_BASE_URL"),
}


class TestLLMRequest(BaseModel):
    provider: str
    model: Optional[str] = None      # blank = use saved value
    api_key: Optional[str] = None    # blank = use saved key
    base_url: Optional[str] = None   # blank = saved/default endpoint


@router.post("/test-llm")
async def test_llm(request: TestLLMRequest):
    """Send a tiny prompt through a provider to verify its configuration.

    Uses the saved .env values overlaid with any unsaved form values, so the
    user can test a key/endpoint before saving it.
    """
    try:
        import types as _types
        import config
        from core.llm_engine import get_provider

        attrs = _PROVIDER_ATTRS.get(request.provider)
        if attrs is None:
            raise HTTPException(status_code=400, detail=f"Unknown provider: {request.provider}")

        # Config shim: every saved constant plus the unsaved form overrides
        shim = _types.SimpleNamespace()
        for attr in dir(config):
            if attr.isupper():
                setattr(shim, attr, getattr(config, attr))

        model_attr, key_attr, base_attr = attrs
        if request.model:
            setattr(shim, model_attr, request.model)
        if key_attr and request.api_key:
            setattr(shim, key_attr, request.api_key)
        if base_attr and request.base_url:
            setattr(shim, base_attr, request.base_url)

        provider = get_provider(request.provider, config_module=shim)
        # Local models may cold-load on first request - honor the provider's
        # configured timeout with a small buffer instead of a fixed short cap.
        test_timeout = int(provider.timeout) + 30

        def _ask():
            return provider.ask("Reply with exactly one word: PONG")

        start = time.time()
        try:
            reply = await asyncio.wait_for(asyncio.to_thread(_ask), timeout=test_timeout)
        except asyncio.TimeoutError:
            return {"status": "error",
                    "error": f"Timed out after {test_timeout} seconds",
                    "elapsed_ms": test_timeout * 1000}
        elapsed_ms = int((time.time() - start) * 1000)
        reply_text = (reply or "").strip()

        if "pong" in reply_text.lower():
            return {
                "status": "success",
                "provider": request.provider,
                "model": provider.model,
                "reply": reply_text[:200],
                "elapsed_ms": elapsed_ms,
            }
        return {
            "status": "unexpected_reply",
            "provider": request.provider,
            "model": provider.model,
            "reply": reply_text[:200] or "(empty reply)",
            "elapsed_ms": elapsed_ms,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"LLM connection test failed: {e}")
        return {"status": "error", "error": str(e)}


@router.get("/directors/tree")
async def get_directors_tree():
    """Get full director file tree grouped by type and category, including base/component files"""
    try:
        loader = get_director_loader()
        return loader.list_director_tree()
    except Exception as e:
        logger.error(f"Error listing director tree: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to list director tree: {str(e)}"
        )


@router.get("/directors/{director_type}/{director_id:path}")
async def get_director_content(director_type: str, director_id: str, raw: bool = False, view: Optional[str] = None):
    """Get content of an director prompt file.

    raw=true returns the file content as-is (keeps {{include:...}} directives),
    along with the list of included files. Default returns the include-expanded
    prompt used at generation time.
    view=preview returns the raw content split into text/include segments,
    with every include resolved and nested, plus the fully expanded prompt —
    used by the Web UI preview mode to render each included file as its own
    collapsible section.
    """
    try:
        loader = get_director_loader()
        if view == "preview":
            return loader.load_prompt_segments(director_type, director_id)
        if raw:
            content = loader.load_prompt_raw(director_type, director_id)
            includes = re.findall(r'\{\{include:(.+?)\}\}', content)
            return {"content": content, "raw": True, "includes": [i.strip() for i in includes]}
        content = loader.load_prompt(director_type, director_id)
        return {"content": content}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Director not found")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error loading director content: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/directors/{director_type}/{director_id:path}")
async def update_director_content(director_type: str, director_id: str, request: UpdateDirectorRequest):
    """Update content of an director prompt file"""
    try:
        loader = get_director_loader()
        loader.save_prompt(director_type, director_id, request.content)
        return {"status": "success", "message": f"Director {director_id} updated"}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error updating director content: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/directors")
async def create_director(request: CreateDirectorRequest):
    """Create a new director prompt file (refuses to overwrite an existing one)"""
    try:
        loader = get_director_loader()
        loader.create_prompt(request.director_type, request.director_id, request.content)
        return {"status": "success", "message": f"Director {request.director_id} created"}
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error creating director: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Workflow registries that carry steps targets for the per-workflow Steps override
_WORKFLOW_STEPS_REGISTRIES: Dict[str, str] = {
    "video": "VIDEO_WORKFLOWS",
    "image": "IMAGE_WORKFLOWS",
    "music": "MUSIC_WORKFLOWS",
    "soundfx": "SOUNDFX_WORKFLOWS",
    "tts": "TTS_WORKFLOWS",
}


def _workflow_registry(category: str) -> Dict[str, Any]:
    """Resolve a steps-capable workflow registry by category name."""
    import config
    attr = _WORKFLOW_STEPS_REGISTRIES.get(category)
    if not attr:
        return {}
    return getattr(config, attr, {}) or {}


def _workflow_steps_entry(category: str, workflow_key: str) -> Optional[Dict[str, Any]]:
    """{"default": int, "saved": int|null} for one workflow, or None when the
    workflow exposes no steps nodes (UI-format conversions drop widget values)."""
    registry = _workflow_registry(category)
    workflow_config = registry.get(workflow_key) or {}
    if not workflow_config.get("steps_targets"):
        return None
    from core.workflow_steps import get_saved_steps
    return {
        "default": int(workflow_config["steps_default"]),
        "saved": get_saved_steps(category, workflow_key),
    }


@router.get("/workflow-steps")
async def get_workflow_steps():
    """Per-workflow Steps defaults and saved overrides for every category."""
    try:
        result = {}
        for category in _WORKFLOW_STEPS_REGISTRIES:
            entries = {}
            for workflow_key in sorted(_workflow_registry(category).keys()):
                entry = _workflow_steps_entry(category, workflow_key)
                if entry is not None:
                    entries[workflow_key] = entry
            if entries:
                result[category] = entries
        return result
    except Exception as e:
        logger.error(f"Error reading workflow steps: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/workflow-steps")
async def update_workflow_steps(request: WorkflowStepsRequest):
    """Save or clear one workflow's Steps override (null = reset to default)."""
    try:
        if request.category not in _WORKFLOW_STEPS_REGISTRIES:
            raise HTTPException(status_code=400, detail=f"Unknown workflow category '{request.category}'")
        registry = _workflow_registry(request.category)
        if request.workflow not in registry:
            raise HTTPException(status_code=404, detail=f"Unknown workflow '{request.workflow}' in {request.category}")
        if not (registry.get(request.workflow) or {}).get("steps_targets"):
            raise HTTPException(status_code=404, detail=f"Workflow '{request.workflow}' has no steps node")
        from core.workflow_steps import set_saved_steps
        saved = set_saved_steps(request.category, request.workflow, request.steps)
        entry = _workflow_steps_entry(request.category, request.workflow)
        if entry is not None:
            entry["saved"] = saved
        return {"status": "success", "category": request.category,
                "workflow": request.workflow, "steps": entry}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error saving workflow steps: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/workflows")
async def get_workflows():
    """Get list of available workflows by category"""
    try:
        loader = get_workflow_loader()
        all_workflows = loader.get_all_workflows()

        # Group by category
        workflows_by_category = {}
        for workflow in all_workflows:
            category = workflow.get("category", "unknown")
            if category not in workflows_by_category:
                workflows_by_category[category] = []
            workflows_by_category[category].append(workflow)

        return workflows_by_category
    except Exception as e:
        logger.error(f"Error listing workflows: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/workflows/{category}/{filename}")
async def get_workflow_content(category: str, filename: str):
    """Get content of a workflow JSON file"""
    try:
        loader = get_workflow_loader()
        content = loader.load_workflow(category, filename)
        return {"content": content}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Workflow not found")
    except Exception as e:
        logger.error(f"Error loading workflow content: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/workflows/{category}/{filename}")
async def update_workflow_content(category: str, filename: str, request: UpdateWorkflowRequest):
    """Update content of a workflow JSON file"""
    try:
        loader = get_workflow_loader()
        loader.save_workflow(category, filename, request.content)
        return {"status": "success", "message": f"Workflow {filename} updated"}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error updating workflow content: {e}")
        raise HTTPException(status_code=500, detail=str(e))
@router.post("/launch-browser")
async def launch_browser():
    """Launch a Playwright browser with persistent context and stealth"""
    try:
        def run_playwright():
            try:
                # Use a separate thread to run Playwright since it's interactive
                from playwright.sync_api import sync_playwright
                from playwright_stealth import stealth
                import config
                
                with sync_playwright() as p:
                    # Apply global hook if using version 2.0.x
                    try:
                        from playwright_stealth import Stealth
                        Stealth().hook_playwright_context(p)
                    except (ImportError, AttributeError):
                        pass
                        
                    # Determine profile path dynamically to avoid cached GEMINIWEB_CHROME_PROFILE
                    browser_type_name = getattr(config, 'PLAYWRIGHT_BROWSER', 'chromium').lower()
                    profile_name = "chrome_profile"
                    if browser_type_name == "firefox":
                        profile_name = "firefox_profile"
                    elif browser_type_name == "webkit":
                        profile_name = "webkit_profile"
                    else:
                        channel = getattr(config, 'PLAYWRIGHT_CHANNEL', 'chrome')
                        if "msedge" in channel:
                            profile_name = "edge_profile"
                            
                    output_dir = getattr(config, 'OUTPUT_DIR', 'output')
                    profile_path = os.path.abspath(os.path.join(output_dir, profile_name))
                    os.makedirs(profile_path, exist_ok=True)
                        
                    logger.info(f"Launching browser with profile: {profile_path}")
                    
                    # Launch persistent context with same settings as image generation
                    browser_type = getattr(p, browser_type_name, p.chromium)
                    
                    # Channel and args depend on browser type
                    channel = None
                    launch_args = []
                    
                    if browser_type_name == "chromium":
                        channel = getattr(config, 'PLAYWRIGHT_CHANNEL', 'chrome')
                        # Map to avoid "channel 'xxx' is not supported"
                        valid_chromium_channels = ["chrome", "chrome-beta", "chrome-dev", "chrome-canary", "msedge", "msedge-beta", "msedge-dev", "msedge-canary"]
                        if channel not in valid_chromium_channels:
                            channel = None
                            
                        launch_args = [
                            "--start-maximized", 
                            "--disable-blink-features=AutomationControlled",
                            "--no-first-run",
                            "--no-default-browser-check",
                        ]
                        user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                    elif browser_type_name == "firefox":
                        launch_args = ["-start-maximized"]
                        user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0"
                    else:
                        user_agent = None # Let Playwright decide

                    browser_context = browser_type.launch_persistent_context(
                        user_data_dir=profile_path,
                        headless=False,
                        channel=channel,
                        args=launch_args,
                        viewport={'width': 1280, 'height': 900},
                        user_agent=user_agent,
                        locale='en-US',
                        timezone_id='America/New_York',
                        ignore_default_args=['--enable-automation'],
                        no_viewport=False
                    )
                    
                    # Apply stealth to context
                    try:
                        from playwright_stealth import stealth_sync
                        stealth_sync(browser_context)
                    except Exception as e:
                        logger.warning(f"Failed to apply stealth: {e}")
                    
                    page = browser_context.new_page()
                    page.goto("https://accounts.google.com/signin/v2/identifier?service=lso&passive=1209600&continue=https%3A%2F%2Fgemini.google.com%2Fapp&followup=https%3A%2F%2Fgemini.google.com%2Fapp&ec=asw-gemini-v1")
                    
                    # Keep the browser open until the user closes it manually
                    # This is tricky in a backend process, but launch_persistent_context 
                    # will wait if we don't close it immediately. 
                    # However, to avoid blocking the whole thread forever, 
                    # we just let it run. In sync mode, it might block the thread.
                    
                    # We can use a simple loop or just page.pause() if we want it to stay
                    # but since it's a separate thread, blocking is fine.
                    # A better way is to wait for the page to be closed.
                    page.wait_for_event("close", timeout=0)
                    browser_context.close()
            except Exception as e:
                logger.error(f"Error in playwright thread: {e}")

        # Start browser in a background thread to not block the API response
        thread = threading.Thread(target=run_playwright, daemon=True)
        thread.start()
        
        return {"status": "success", "message": "Browser launched. Please check your desktop."}
    except ImportError:
        raise HTTPException(status_code=500, detail="playwright or playwright-stealth not installed. Please run pip install.")
    except Exception as e:
        logger.error(f"Error launching browser: {e}")
        raise HTTPException(status_code=500, detail=str(e))
