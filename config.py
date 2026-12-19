"""
Configuration for AI Film Studio System
"""
import os
import json
import re
from dotenv import load_dotenv

# Load environment variables from .env file in the same directory as config.py
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

# Import secrets management for decryption
from core.secrets import decrypt_env_var


def _env_bool(name, default=False):
    """Read a boolean env var ("1"/"true"/"yes"/"on", case-insensitive)."""
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name, default):
    """Read an integer env var (tolerates floats like "600.0")."""
    try:
        return int(float(os.getenv(name, default)))
    except (TypeError, ValueError):
        return default


def _env_float(name, default):
    """Read a float env var, falling back to `default` on garbage input."""
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default

# ==========================================
# LLM PROVIDER CONFIGURATION
# ==========================================
# Primary LLM provider (gemini, openai, anthropic, zhipu, deepseek, qwen, kimi, ollama, lmstudio, strata, chatjimmy)
# Provider endpoints and available models live in models.json (PI models.json
# format); API keys stay in .env - models.json references them as ${ENV_VAR}.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini")

# Maximum tokens for LLM responses (increase for large JSON outputs)
# Set higher to avoid truncation when generating many shots
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "16384"))  # Default: 16K tokens

# LLM request timeout in seconds (local models on slow hardware need more;
# 0/negative falls back to the per-provider hard default of 300s). Override
# per provider with e.g. OLLAMA_TIMEOUT=600, LMSTUDIO_TIMEOUT=600, STRATA_TIMEOUT=900.
LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "300"))
OPENAI_TIMEOUT = int(os.getenv("OPENAI_TIMEOUT", "0"))
GEMINI_TIMEOUT = int(os.getenv("GEMINI_TIMEOUT", "0"))
DEEPSEEK_TIMEOUT = int(os.getenv("DEEPSEEK_TIMEOUT", "0"))
QWEN_TIMEOUT = int(os.getenv("QWEN_TIMEOUT", "0"))
KIMI_TIMEOUT = int(os.getenv("KIMI_TIMEOUT", "0"))
OLLAMA_TIMEOUT = int(os.getenv("OLLAMA_TIMEOUT", "0"))
LMSTUDIO_TIMEOUT = int(os.getenv("LMSTUDIO_TIMEOUT", "0"))
STRATA_TIMEOUT = int(os.getenv("STRATA_TIMEOUT", "0"))
CHATJIMMY_TIMEOUT = int(os.getenv("CHATJIMMY_TIMEOUT", "0"))

# Batch size for generating shots (process scenes in batches to avoid truncation)
SHOT_GENERATION_BATCH_SIZE = int(os.getenv("SHOT_GENERATION_BATCH_SIZE", "1"))  # Process 1 scenes at a time to prevent LLM context errors

# Maximum parallel threads for batch processing (only for cloud providers, not local models)
# Higher values = faster processing but more API rate limits
# Recommended: 3-5 for most APIs, 1-2 for free tier accounts
MAX_PARALLEL_BATCH_THREADS = int(os.getenv("MAX_PARALLEL_BATCH_THREADS", "5"))  # Default: 5 parallel threads

# Per-provider overrides for the three tuning values above; empty = inherit
# the global default. Written by the Web UI; resolved via get_llm_tuning().
GEMINI_MAX_TOKENS = os.getenv("GEMINI_MAX_TOKENS", "")
GEMINI_SHOT_BATCH_SIZE = os.getenv("GEMINI_SHOT_BATCH_SIZE", "")
GEMINI_PARALLEL_BATCH_THREADS = os.getenv("GEMINI_PARALLEL_BATCH_THREADS", "")
OPENAI_MAX_TOKENS = os.getenv("OPENAI_MAX_TOKENS", "")
OPENAI_SHOT_BATCH_SIZE = os.getenv("OPENAI_SHOT_BATCH_SIZE", "")
OPENAI_PARALLEL_BATCH_THREADS = os.getenv("OPENAI_PARALLEL_BATCH_THREADS", "")
ZHIPU_MAX_TOKENS = os.getenv("ZHIPU_MAX_TOKENS", "")
ZHIPU_SHOT_BATCH_SIZE = os.getenv("ZHIPU_SHOT_BATCH_SIZE", "")
ZHIPU_PARALLEL_BATCH_THREADS = os.getenv("ZHIPU_PARALLEL_BATCH_THREADS", "")
QWEN_MAX_TOKENS = os.getenv("QWEN_MAX_TOKENS", "")
QWEN_SHOT_BATCH_SIZE = os.getenv("QWEN_SHOT_BATCH_SIZE", "")
QWEN_PARALLEL_BATCH_THREADS = os.getenv("QWEN_PARALLEL_BATCH_THREADS", "")
KIMI_MAX_TOKENS = os.getenv("KIMI_MAX_TOKENS", "")
KIMI_SHOT_BATCH_SIZE = os.getenv("KIMI_SHOT_BATCH_SIZE", "")
KIMI_PARALLEL_BATCH_THREADS = os.getenv("KIMI_PARALLEL_BATCH_THREADS", "")
DEEPSEEK_MAX_TOKENS = os.getenv("DEEPSEEK_MAX_TOKENS", "")
DEEPSEEK_SHOT_BATCH_SIZE = os.getenv("DEEPSEEK_SHOT_BATCH_SIZE", "")
DEEPSEEK_PARALLEL_BATCH_THREADS = os.getenv("DEEPSEEK_PARALLEL_BATCH_THREADS", "")
OLLAMA_MAX_TOKENS = os.getenv("OLLAMA_MAX_TOKENS", "")
OLLAMA_SHOT_BATCH_SIZE = os.getenv("OLLAMA_SHOT_BATCH_SIZE", "")
OLLAMA_PARALLEL_BATCH_THREADS = os.getenv("OLLAMA_PARALLEL_BATCH_THREADS", "")
LMSTUDIO_MAX_TOKENS = os.getenv("LMSTUDIO_MAX_TOKENS", "")
LMSTUDIO_SHOT_BATCH_SIZE = os.getenv("LMSTUDIO_SHOT_BATCH_SIZE", "")
LMSTUDIO_PARALLEL_BATCH_THREADS = os.getenv("LMSTUDIO_PARALLEL_BATCH_THREADS", "")
STRATA_MAX_TOKENS = os.getenv("STRATA_MAX_TOKENS", "")
STRATA_SHOT_BATCH_SIZE = os.getenv("STRATA_SHOT_BATCH_SIZE", "")
STRATA_PARALLEL_BATCH_THREADS = os.getenv("STRATA_PARALLEL_BATCH_THREADS", "")
ANTHROPIC_MAX_TOKENS = os.getenv("ANTHROPIC_MAX_TOKENS", "")
ANTHROPIC_SHOT_BATCH_SIZE = os.getenv("ANTHROPIC_SHOT_BATCH_SIZE", "")
ANTHROPIC_PARALLEL_BATCH_THREADS = os.getenv("ANTHROPIC_PARALLEL_BATCH_THREADS", "")
CHATJIMMY_MAX_TOKENS = os.getenv("CHATJIMMY_MAX_TOKENS", "")
CHATJIMMY_SHOT_BATCH_SIZE = os.getenv("CHATJIMMY_SHOT_BATCH_SIZE", "")
CHATJIMMY_PARALLEL_BATCH_THREADS = os.getenv("CHATJIMMY_PARALLEL_BATCH_THREADS", "")


def get_llm_tuning(provider=None):
    """Resolve generation tuning for a provider.

    Per-provider overrides ({PROVIDER}_MAX_TOKENS / _SHOT_BATCH_SIZE /
    _PARALLEL_BATCH_THREADS) win when set; otherwise the global defaults
    apply. Returns ints: {'max_tokens', 'shot_batch_size', 'parallel_threads'}.
    """
    prefix = str(provider or LLM_PROVIDER).upper()

    def _resolve(suffix, global_value, default):
        raw = str(globals().get(f"{prefix}_{suffix}", "") or "").strip()
        if raw:
            try:
                return int(raw)
            except ValueError:
                pass
        return global_value if global_value else default

    return {
        "max_tokens": _resolve("MAX_TOKENS", LLM_MAX_TOKENS, 16384),
        "shot_batch_size": _resolve("SHOT_BATCH_SIZE", SHOT_GENERATION_BATCH_SIZE, 1),
        "parallel_threads": _resolve("PARALLEL_BATCH_THREADS", MAX_PARALLEL_BATCH_THREADS, 5),
    }

# Maximum concurrent generations in the background queue per engine type
# This allows separate limits for different backends (useful for local GPUs vs cloud APIs)
CONCURRENT_GENERATION_LIMITS = {
    "comfyui": int(os.getenv("CONCURRENT_COMFYUI_LIMIT", "1")),     # ComfyUI is VRAM heavy
    "gemini": int(os.getenv("CONCURRENT_GEMINI_LIMIT", "2")),       # Gemini API can handle more
    "geminiweb": int(os.getenv("CONCURRENT_GEMINIWEB_LIMIT", "1")), # Browser automation is heavy
    # Flow image generation drives the same cloned browser profiles as
    # GeminiWeb, so it shares the browser worker pool limit.
    "flow": int(os.getenv("CONCURRENT_GEMINIWEB_LIMIT", "1")),
    "default": int(os.getenv("CONCURRENT_DEFAULT_LIMIT", "1"))      # Fallback for other engines
}

# Legacy limit for backwards compatibility
CONCURRENT_GENERATION_LIMIT = int(os.getenv("CONCURRENT_GENERATION_LIMIT", "1"))  # Default: 1 concurrent generations

# ==========================================
# GEMINI API CONFIGURATION
# ==========================================
# Get your API key from: https://ai.google.dev/
GEMINI_API_KEY = decrypt_env_var("GEMINI_API_KEY", "")

# Text generation model (for story, shots, etc. "gemini-3.5-flash-lite" is faster and cheaper, "gemini-3-pro-preview" is higher quality but more expensive)
GEMINI_TEXT_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

# Optional override of the Gemini API endpoint (empty = SDK default)
GEMINI_BASE_URL = os.getenv("GEMINI_BASE_URL", "")

# ==========================================
# OPENAI (CHATGPT) CONFIGURATION
# ==========================================
# Get your API key from: https://platform.openai.com/api-keys
OPENAI_API_KEY = decrypt_env_var("OPENAI_API_KEY", "")

# ChatGPT model (gpt-4o is latest, gpt-4o-mini is faster/cheaper)
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o")

# Optional override of the OpenAI-compatible API endpoint (empty = https://api.openai.com/v1)
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "")

# ==========================================
# ANTHROPIC (CLAUDE) CONFIGURATION
# ==========================================
# Get your API key from: https://platform.claude.com/settings/keys
ANTHROPIC_API_KEY = decrypt_env_var("ANTHROPIC_API_KEY", "")

# Claude model (claude-sonnet-5-5 is the balanced default; claude-opus-5-5 and
# claude-fable-5-2 are higher quality, claude-haiku-5-5 is faster/cheaper)
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")

# Optional override of the Anthropic API endpoint (empty = https://api.anthropic.com)
ANTHROPIC_BASE_URL = os.getenv("ANTHROPIC_BASE_URL", "")

# Request timeout override (0 = LLM_TIMEOUT -> 300s hard default)
ANTHROPIC_TIMEOUT = int(os.getenv("ANTHROPIC_TIMEOUT", "0"))

# Prompt caching (ephemeral) on Claude Messages requests: the server caches
# the request prefix, so repeat calls with the same leading content read it
# back cheaper/faster. Watch usage.cache_read_input_tokens in the raw
# response log to confirm hits.
ANTHROPIC_PROMPT_CACHING = os.getenv("ANTHROPIC_PROMPT_CACHING", "true").strip().lower() in ("1", "true", "yes", "on")

# ==========================================
# ZHIPU CONFIGURATION
# ==========================================
# Get your API key from Z.AI platform
ZHIPU_API_KEY = decrypt_env_var("ZHIPU_API_KEY", "")

# Zhipu model (glm-5.4 is latest, glm-5.3-flash is faster/cheaper,
# glm-5.2 keeps toggleable thinking)
ZHIPU_MODEL = os.getenv("ZHIPU_MODEL", "glm-5.4")

# Optional override of the Z.AI API endpoint (empty = https://api.z.ai/api/coding/paas/v4)
ZHIPU_BASE_URL = os.getenv("ZHIPU_BASE_URL", "")

# Request timeout in seconds (reasoning models like glm-5.3 can think for minutes
# on long story prompts; the old hardcoded 120s caused read timeouts)
ZHIPU_TIMEOUT = int(os.getenv("ZHIPU_TIMEOUT", os.getenv("LLM_TIMEOUT", "300")))


# ==========================================
# QWEN (ALIBABA CLOUD) CONFIGURATION
# ==========================================
# Get your API key from Alibaba Cloud
QWEN_API_KEY = decrypt_env_var("QWEN_API_KEY", "")

# Qwen model (qwen-max is latest)
QWEN_MODEL = os.getenv("QWEN_MODEL", "qwen-max")

# Optional override of the DashScope API endpoint (empty = https://dashscope.aliyuncs.com/api/v1)
QWEN_BASE_URL = os.getenv("QWEN_BASE_URL", "")

# ==========================================
# KIMI (MOONSHOT) CONFIGURATION
# ==========================================
# Get your API key from Moonshot AI
KIMI_API_KEY = decrypt_env_var("KIMI_API_KEY", "")

# Kimi K2 2.5 model (kimi-labs is recommended)
KIMI_MODEL = os.getenv("KIMI_MODEL", "kimi-labs")

# Optional override of the Moonshot API endpoint (empty = https://api.moonshot.cn/v1)
KIMI_BASE_URL = os.getenv("KIMI_BASE_URL", "")

# ==========================================
# DEEPSEEK CONFIGURATION
# ==========================================
# Get your API key from: https://platform.deepseek.com/api_keys
DEEPSEEK_API_KEY = decrypt_env_var("DEEPSEEK_API_KEY", "")

# DeepSeek model (deepseek-flash = V4.1-Flash fast/cheap, deepseek-v4-pro =
# quality; one model serves both thinking and non-thinking modes)
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-flash")

# Optional override of the API endpoint (models.json provides the default)
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "")

# ==========================================
# OLLAMA CONFIGURATION (Local LLM)
# ==========================================
# Ollama server URL (models.json provides the default; set to override)
# Download Ollama from: https://ollama.com
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "")

# Model to use (e.g., llama2, mistral, codellama, qwen2, etc.)
# List available models: ollama list
# Download models: ollama pull <model-name>
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama2")

# ==========================================
# LM STUDIO CONFIGURATION (Local LLM)
# ==========================================
# LM Studio server URL (models.json provides the default; set to override)
# Download LM Studio from: https://lmstudio.ai
LMSTUDIO_BASE_URL = os.getenv("LMSTUDIO_BASE_URL", "")

# Model to use (e.g., lmstudio-community/qwen2, etc.)
# Models are managed in LM Studio application
LMSTUDIO_MODEL = os.getenv("LMSTUDIO_MODEL", "lmstudio-community/qwen2")

# ==========================================
# STRATA CONFIGURATION (Local LLM)
# ==========================================
# Strata local server URL (models.json provides the default; set to override)
STRATA_BASE_URL = os.getenv("STRATA_BASE_URL", "")

# Model to use as exposed by the Strata server
STRATA_MODEL = os.getenv("STRATA_MODEL", "qwen3.8-flash-next")

# ==========================================
# CHATJIMMY CONFIGURATION (Free Community LLM)
# ==========================================
# chatjimmy.ai exposes a free, unauthenticated chat endpoint running fast
# Llama inference (no API key). CHATJIMMY_BASE_URL is the FULL endpoint URL
# (models.json provides the default; set to override).
CHATJIMMY_BASE_URL = os.getenv("CHATJIMMY_BASE_URL", "")

# Model id offered by the site's chatOptions.selectedModel (e.g. llama3.1-8B)
CHATJIMMY_MODEL = os.getenv("CHATJIMMY_MODEL", "llama3.1-8B")

# Optional system prompt injected via chatOptions.systemPrompt (empty = none)
CHATJIMMY_SYSTEM_PROMPT = os.getenv("CHATJIMMY_SYSTEM_PROMPT", "")

# chatOptions.topK sampling value used by the site's client
CHATJIMMY_TOP_K = int(os.getenv("CHATJIMMY_TOP_K", "8"))

# Image generation model (NanoBanana Pro)
GEMINI_IMAGE_MODEL = "gemini-3-pro-image-preview"

# ==========================================
# SYSTEM PATHS CONFIGURATION
# ==========================================
# Project root directory (absolute path to the folder containing this config.py)
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# Global output directory
OUTPUT_DIR = os.getenv("OUTPUT_DIR", "output")

# Projects directory (where project data is stored)
PROJECTS_DIR = os.path.join(OUTPUT_DIR, "projects")

# Helper to resolve relative paths to project root or output dir
def resolve_path(relative_path):
    if not relative_path:
        return relative_path
    if os.path.isabs(relative_path):
        return relative_path
        
    # Standardize to forward slashes for prefix checking
    norm_rel = relative_path.replace('\\', '/')
    
    # If the path starts with "output/", try to resolve it relative to where OUTPUT_DIR is
    # This handles cases where OUTPUT_DIR is on a different drive than PROJECT_ROOT
    if norm_rel.startswith('output/'):
        if os.path.isabs(OUTPUT_DIR):
            # Resolve relative to the parent of OUTPUT_DIR
            # e.g., if OUTPUT_DIR is E:/output, parent is E:/
            # joining E:/ with output/projects/xxx/shot.png correctly resolves it
            output_parent = os.path.dirname(OUTPUT_DIR)
            return os.path.join(output_parent, relative_path)
            
    return os.path.join(PROJECT_ROOT, relative_path)

# Absolute versions of directories
ABS_OUTPUT_DIR = resolve_path(OUTPUT_DIR)
ABS_PROJECTS_DIR = resolve_path(PROJECTS_DIR)

# ==========================================
# ASSET LIBRARY CONFIGURATION
# ==========================================
# Asset library roots. Semicolon-separated list of folders holding asset
# categories. The first entry is the default library served by the
# /api/assets/{letter}/... URL scheme. Each library contains type folders
# (Images/Videos/Audio/Music/Guides, see ASSET_TYPES below) with nested category
# subfolders. Assets are single files named "{id}-{Title}.{ext}" — the
# filename is the metadata, there is no index JSON.
ASSET_LIBRARY_DIRS = os.getenv("ASSET_LIBRARY_DIRS", "output/Assets")

# Main (top-level) asset categories: URL letter alias -> folder name + asset type
# Templates (t) hold text prompt templates with {placeholder} fields; the
# generate dialog fills them and submits the result as the prompt.
ASSET_TYPES = {
    "i": {"folder": "Images", "type": "image"},
    "v": {"folder": "Videos", "type": "video"},
    "a": {"folder": "Audio", "type": "audio"},
    "m": {"folder": "Music", "type": "music"},
    "g": {"folder": "Guides", "type": "text"},
    "t": {"folder": "Templates", "type": "text"},
}


def get_asset_library_dirs():
    """Parsed asset library roots as absolute paths.

    Reads the env var on every call so a settings update takes effect live
    (see update_env_config usage in config_api.py)."""
    raw = os.environ.get("ASSET_LIBRARY_DIRS", ASSET_LIBRARY_DIRS) or ""
    dirs = []
    for part in raw.split(";"):
        part = part.strip().strip('"')
        if not part:
            continue
        dirs.append(resolve_path(part))
    if not dirs:
        dirs = [resolve_path("output/Assets")]
    return dirs

# ==========================================
# CONFIGURATION UTILITY WRAPPERS
# ==========================================
# These wrapper functions provide convenient access to utility functions
# with config values pre-filled, maintaining backward compatibility

def get_max_shots_from_config():
    """
    Wrapper that calls calculate_max_shots_from_config with current config values.
    
    Returns:
        int or None: Maximum number of shots, or None for no limit
    """
    from core.config_utils import calculate_max_shots_from_config as _calculate_max_shots
    return _calculate_max_shots(
        default_max_shots=DEFAULT_MAX_SHOTS,
        target_video_length=TARGET_VIDEO_LENGTH,
        default_shot_length=DEFAULT_SHOT_LENGTH
    )


def get_image_dimensions():
    """
    Wrapper that calls calculate_image_dimensions with current config values.
    
    Returns:
        Tuple of (width, height) as integers
    """
    from core.config_utils import calculate_image_dimensions as _calculate_image_dims
    return _calculate_image_dims(
        aspect_ratio=IMAGE_ASPECT_RATIO,
        resolution=IMAGE_RESOLUTION
    )


def get_video_dimensions():
    """
    Wrapper that calls calculate_video_dimensions with current config values.
    
    Returns:
        Tuple of (width, height) as integers
    """
    from core.config_utils import calculate_video_dimensions as _calculate_video_dims
    return _calculate_video_dims(
        aspect_ratio=VIDEO_ASPECT_RATIO,
        resolution=VIDEO_RESOLUTION
    )


# Backward compatibility - original function names
def calculate_max_shots_from_config():
    """
    Calculate maximum number of shots from configuration settings.
    
    This is a wrapper that maintains backward compatibility with existing code.
    
    Returns:
        int or None: Maximum number of shots, or None for no limit
    """
    return get_max_shots_from_config()


def calculate_image_dimensions(aspect_ratio=None, resolution=None):
    """
    Calculate image width and height from aspect ratio and resolution.
    
    Args:
        aspect_ratio: String like "16:9", "9:16", "1:1", "4:3", "3:4" (uses IMAGE_ASPECT_RATIO if None)
        resolution: String like "512", "1024", "2048" (uses IMAGE_RESOLUTION if None)
    
    Returns:
        Tuple of (width, height) as integers
    """
    if aspect_ratio is None:
        aspect_ratio = IMAGE_ASPECT_RATIO
    if resolution is None:
        resolution = IMAGE_RESOLUTION
    
    from core.config_utils import calculate_image_dimensions as _calculate_image_dims
    return _calculate_image_dims(aspect_ratio, resolution)


def calculate_video_dimensions(aspect_ratio=None, resolution=None, draft_low_res_video=False):
    """
    Calculate video width and height from aspect ratio and resolution.
    
    Args:
        aspect_ratio: String like "16:9", "9:16", "1:1", "4:3", "3:4" (uses VIDEO_ASPECT_RATIO if None)
        resolution: String like "512", "720", "1024", "1080", "1280", "2048" (uses VIDEO_RESOLUTION if None)
        draft_low_res_video: Generate at half resolution
    
    Returns:
        Tuple of (width, height) as integers
    """
    if aspect_ratio is None:
        aspect_ratio = VIDEO_ASPECT_RATIO
    if resolution is None:
        resolution = VIDEO_RESOLUTION
    
    from core.config_utils import calculate_video_dimensions as _calculate_video_dims
    return _calculate_video_dims(aspect_ratio, resolution, draft_low_res_video=draft_low_res_video)

# ==========================================
# AI MODELS REGISTRY
# ==========================================
# Supported AI models per category. These names are the canonical identifiers
# used across the pipeline (e.g. for workflow selection, detection markers and
# model-specific behavior like resolution calculations).
# Detection is done case-insensitively against workflow filenames/model names
# (e.g. "minimax_h3_i2v.json" -> MiniMaxH3).
AI_MODELS = {
    # Text generation (LLM providers, see core/llm_engine.py)
    "text": [
        "Gemini",
        "OpenAI",
        "Zhipu",
        "DeepSeek",
        "Qwen",
        "Kimi",
        "Ollama",
        "LMStudio",
    ],
    # Audio generation (narration TTS + sound FX, see core/narration_generator.py)
    "audio": [
        "EdgeTTS",      # local TTS (TTS_METHOD = "local")
        "ElevenLabs",   # TTS_METHOD = "elevenlabs"
        "MMAudio",      # sound FX generation (SOUNDFX_WORKFLOW = "mmaudio")
    ],
    # Image generation (workflows in workflow/image/)
    "image": [
        "Flux",
        "Flux2",
        "HiDream",
        "ZImage",
        "SDXL",
        "Gemini",       # Gemini API / GeminiWeb image modes
    ],
    # Video generation (workflows in workflow/video/)
    "video": [
        "Wan2.1",
        "Wan2.2",
        "MiniMaxH3",
        "LTX2",
        "GeminiWeb",    # browser-automation video mode
    ],
}


def get_ai_models(category=None):
    """
    Get available AI model names, optionally filtered by category.

    Args:
        category: One of "text", "audio", "image", "video" (case-insensitive).
                  Returns all categories if None.

    Returns:
        List of model names for the category, or the full AI_MODELS dict.
    """
    if category is None:
        return AI_MODELS
    return AI_MODELS.get(category.lower(), [])


# ==========================================
# COMFYUI CONFIGURATION
# ==========================================
# ComfyUI server URL
COMFY_URL = os.getenv("COMFY_URL", "http://127.0.0.1:8188")

# ComfyUI output directory (where ComfyUI saves generated videos/images)
# Set this if ComfyUI is installed in a different location
# Leave as empty string "" to auto-detect from ComfyUI API
# Examples:
#   COMFY_OUTPUT_DIR = ""  # Auto-detect (recommended)
#   COMFY_OUTPUT_DIR = "C:/ComfyUI/output"  # Manual path for Windows
#   COMFY_OUTPUT_DIR = "/home/user/ComfyUI/output"  # Manual path for Linux/Mac
COMFY_OUTPUT_DIR = os.getenv("COMFY_OUTPUT_DIR", r"E:\ComfyUI\Output")

# ComfyUI input directory (where ComfyUI loads input images)
# Set this if ComfyUI is installed in a different location
# Leave as empty string "" to auto-detect from ComfyUI API
# Examples:
#   COMFY_INPUT_DIR = ""  # Auto-detect (recommended)
#   COMFY_INPUT_DIR = "C:/ComfyUI/input"  # Manual path for Windows
COMFY_INPUT_DIR = os.getenv("COMFY_INPUT_DIR", "")


# ==========================================
# VIDEO WORKFLOW CONFIGURATION
# ==========================================
# Active video workflow to use (must exist in VIDEO_WORKFLOWS)
VIDEO_WORKFLOW = os.getenv("VIDEO_WORKFLOW", "wan22_workflow")

# Video workflow definitions
# Each workflow is auto-detected from the workflow/video directory
VIDEO_WORKFLOWS = {}

# Per-shot clip duration range the shot planner LLM chooses from (seconds).
# MiniMax H3 renders clips between 1 and 15 seconds; each workflow can clamp
# further via min_duration/max_duration in its VIDEO_WORKFLOWS entry.
# (Defined before the discovery loop below, which references these.)
MIN_SHOT_DURATION = 1
MAX_SHOT_DURATION = 15

# ==========================================
# DYNAMIC VIDEO WORKFLOW DISCOVERY
# ==========================================
# Auto-discover any new video workflows in the workflow/video directory
# Uses Node Title Tags (e.g., "[prompt]", "[image_in]", "[video_out]") or smart heuristics
try:
    # Steps-node detection for the per-workflow Steps override (API-format
    # workflows only; UI-format conversion drops widget literals, so legacy
    # UI files expose no overridable steps)
    from core.workflow_loader import detect_steps_nodes as _detect_steps_nodes
except Exception:
    _detect_steps_nodes = None
_video_workflow_dir = resolve_path("workflow/video")
if os.path.exists(_video_workflow_dir):
    for _wf_file in os.listdir(_video_workflow_dir):
        if _wf_file.endswith(".json"):
            _wf_key = os.path.splitext(_wf_file)[0]
            if _wf_key not in VIDEO_WORKFLOWS:
                _wf_path = os.path.join(_video_workflow_dir, _wf_file)
                try:
                    with open(_wf_path, "r", encoding="utf-8") as _f:
                        _wf_raw = json.load(_f)
                    
                    # Normalize workflow format (API JSON vs Workflow JSON)
                    _wf_nodes = {}
                    if "nodes" in _wf_raw and isinstance(_wf_raw["nodes"], list):
                        # Workflow JSON format
                        _links = {}
                        if "links" in _wf_raw and isinstance(_wf_raw["links"], list):
                            for _l in _wf_raw["links"]:
                                # Link: [id, origin_id, origin_slot, target_id, target_slot, type]
                                if len(_l) >= 2:
                                    _links[_l[0]] = [_l[1], _l[2]]
                                    
                        for _n in _wf_raw["nodes"]:
                            _n_id = str(_n.get("id", ""))
                            if _n_id:
                                _node_inputs = {}
                                # Convert UI links to API-style inputs for tracing
                                if "inputs" in _n and isinstance(_n["inputs"], list):
                                    for _inp in _n["inputs"]:
                                        _name = _inp.get("name")
                                        _link_id = _inp.get("link")
                                        if _name and _link_id in _links:
                                            _node_inputs[_name] = _links[_link_id]
                                            
                                _wf_nodes[_n_id] = {
                                    "class_type": _n.get("type", ""),
                                    "inputs": _node_inputs,
                                    "_meta": {"title": _n.get("title", "")}
                                }
                    elif isinstance(_wf_raw, dict):
                        # API JSON format
                        _wf_nodes = _wf_raw
                    
                    _load_image_node_id = None
                    _load_image_first_node_id = None
                    _load_image_last_node_id = None
                    _motion_prompt_node_id = None
                    _wan_video_node_id = None
                    _seed_node_id = None
                    _duration_node_id = None

                    _load_image_candidates = []
                    _text_encode_candidates = []
                    _video_gen_candidates = []
                    _seed_candidates = []
                    _primitive_float_candidates = []
                    _ref_image_nodes = []  # [(index, node_id)] from [ref_N] title tags
                    _image_in_tagged = []  # node IDs from [image_in] title tags, in JSON order
                    _is_r2v = False        # MiniMax H3 Reference-to-Video workflow

                    # 1. First pass: strict tag matching and gathering candidates
                    for _n_id, _n_data in _wf_nodes.items():
                        if not isinstance(_n_data, dict): continue
                        _title = _n_data.get("_meta", {}).get("title", "")
                        if not _title: _title = ""
                        _title = _title.lower()
                        _class_type = _n_data.get("class_type", "")

                        # Explicit title tag discovery
                        if "[motion_prompt]" in _title or "[prompt]" in _title:
                            _motion_prompt_node_id = _n_id
                        elif "[image_in_first]" in _title:
                            _load_image_first_node_id = _n_id
                        elif "[image_in_last]" in _title:
                            _load_image_last_node_id = _n_id
                        elif "[image_in]" in _title:
                            _image_in_tagged.append(_n_id)
                        elif "[video_out]" in _title or "[video_gen]" in _title:
                            _wan_video_node_id = _n_id
                        elif "[seed]" in _title:
                            _seed_node_id = _n_id
                        elif "[duration]" in _title:
                            _duration_node_id = _n_id

                        # Candidate gathering for heuristics
                        if "LoadImage" == _class_type:
                            _load_image_candidates.append(_n_id)
                        # Reference-to-video (r2v): the MiniMax H3 R2V node is the video
                        # generator, and [ref_N]-tagged LoadImage nodes are ref slots
                        if _class_type == "MiniMaxH3ReferenceToVideo":
                            _video_gen_candidates.insert(0, _n_id)
                            _is_r2v = True
                        if _title.startswith("[ref_"):
                            _tag_ref = re.match(r"\[ref_(\d+)\]", _title)
                            if _tag_ref:
                                _ref_image_nodes.append((int(_tag_ref.group(1)), _n_id))
                        if "CLIPTextEncode" == _class_type:
                            _text_encode_candidates.append((_n_id, _title))
                        if _class_type == "PrimitiveFloat":
                            _primitive_float_candidates.append(_n_id)
                        if any(x in _class_type for x in ["WanImageToVideo", "WanVideoTextToVideo", "WanVideoSampler", "WanSampler", "WanVideoGenerator", "WanFirstLastFrameToVideo", "WanVideoFirstLastFrameToVideo", "MiniMaxH3ImageToVideo"]):
                            # Prioritize specialized Wan/MiniMax video nodes
                            _video_gen_candidates.insert(0, _n_id)
                        elif "Sampler" in _class_type or "KSampler" in _class_type:
                            _video_gen_candidates.append(_n_id)
                        if any(x in _class_type for x in ["Seed", "RandomNoise", "KSamplerAdvanced", "KSampler (Advanced)"]):
                            _seed_candidates.append(_n_id)

                    # Resolve [image_in] tags: a single one is the plain image
                    # loader; two of them (an FLF export that never renamed its
                    # loaders) read as first/last frame in JSON order instead of
                    # the last match silently winning
                    if _image_in_tagged:
                        if len(_image_in_tagged) == 1:
                            if not _load_image_node_id:
                                _load_image_node_id = _image_in_tagged[0]
                        else:
                            if not _load_image_first_node_id:
                                _load_image_first_node_id = _image_in_tagged[0]
                            if not _load_image_last_node_id:
                                _load_image_last_node_id = _image_in_tagged[-1]

                    # 2. Second pass: Tracing connections from the identified Video Sampler
                    # This is much more robust than title matching
                    if not _wan_video_node_id and _video_gen_candidates:
                        _wan_video_node_id = _video_gen_candidates[0]
                        
                    if _wan_video_node_id:
                        _sampler_node = _wf_nodes.get(_wan_video_node_id)
                        _inputs = _sampler_node.get("inputs", {})
                        
                        # Trace Positive Prompt (Motion Prompt)
                        # MiniMax H3 nodes use a "prompt" input instead of "positive"
                        _prompt_input = None
                        if "positive" in _inputs:
                            _prompt_input = "positive"
                        elif "prompt" in _inputs:
                            _prompt_input = "prompt"
                        if not _motion_prompt_node_id and _prompt_input:
                            _p_val = _inputs[_prompt_input]
                            if isinstance(_p_val, list) and len(_p_val) > 0:
                                _motion_prompt_node_id = str(_p_val[0])
                        
                        # Trace Load Image
                        if not _load_image_node_id and not _load_image_first_node_id:
                            for _img_input in ["start_image", "image", "pixels"]:
                                if _img_input in _inputs:
                                    _i_val = _inputs[_img_input]
                                    if isinstance(_i_val, list) and len(_i_val) > 0:
                                        _load_image_node_id = str(_i_val[0])
                                        break

                        # First-last-frame generators wire a second loader for
                        # the closing frame (e.g. WanFirstLastFrameToVideo's
                        # end_image); trace it so both frames get injected
                        if not _load_image_last_node_id:
                            for _img_input in ["end_image", "last_image", "image2"]:
                                if _img_input in _inputs:
                                    _i_val = _inputs[_img_input]
                                    if isinstance(_i_val, list) and len(_i_val) > 0:
                                        _load_image_last_node_id = str(_i_val[0])
                                        break

                    # 3. Third pass: Heuristics fallbacks for missing IDs
                    # Text/Motion Prompt: Look for nodes called "prompt" or "motion"
                    if not _motion_prompt_node_id:
                        _motion_filter = [c[0] for c in _text_encode_candidates if "motion" in c[1] or "prompt" in c[1]]
                        # Exclude likely negative prompts
                        _motion_filter = [c for c in _motion_filter if "negative" not in _wf_nodes[c].get("_meta", {}).get("title", "").lower()]
                        if _motion_filter:
                            _motion_prompt_node_id = _motion_filter[0]
                        elif len(_text_encode_candidates) > 0:
                            _motion_prompt_node_id = _text_encode_candidates[0][0]

                    # Image Loaders:
                    if not _load_image_node_id and not _load_image_first_node_id:
                        if len(_load_image_candidates) == 1:
                            _load_image_node_id = _load_image_candidates[0]
                        elif len(_load_image_candidates) == 2:
                            _load_image_first_node_id = _load_image_candidates[0]
                            _load_image_last_node_id = _load_image_candidates[1]
                            
                    # Seed: Use first candidate as per user request
                    if not _seed_node_id and _seed_candidates:
                        _seed_node_id = _seed_candidates[0]

                    # Steps: [steps] tag wins; fall back to sampler nodes with
                    # a steps input (literal or traced through a link)
                    _steps_targets = _detect_steps_nodes(_wf_nodes) if _detect_steps_nodes else []

                    # Duration: title tag wins; fall back to a lone PrimitiveFloat
                    # (e.g. the MiniMax H3 seconds input feeding its frame-count math node)
                    if not _duration_node_id and len(_primitive_float_candidates) == 1:
                        _duration_node_id = _primitive_float_candidates[0]

                    # Detect if this is an FLFI2V workflow
                    _is_flfi2v = "flf2v" in _wf_key.lower() or "flfi2v" in _wf_key.lower()

                    # Always add the workflow if it was parseable
                    _detected_wf = {
                        "workflow_path": _wf_path,
                        "description": f"Auto-detected workflow: {_wf_key}",
                        "is_flfi2v": _is_flfi2v
                    }
                    if _load_image_node_id: _detected_wf["load_image_node_id"] = _load_image_node_id
                    if _load_image_first_node_id: _detected_wf["load_image_first_node_id"] = _load_image_first_node_id
                    if _load_image_last_node_id: _detected_wf["load_image_last_node_id"] = _load_image_last_node_id
                    if _motion_prompt_node_id: _detected_wf["motion_prompt_node_id"] = _motion_prompt_node_id
                    if _wan_video_node_id: _detected_wf["wan_video_node_id"] = _wan_video_node_id
                    if _seed_node_id: _detected_wf["seed_node_id"] = _seed_node_id
                    if _duration_node_id: _detected_wf["duration_node_id"] = _duration_node_id
                    if _steps_targets:
                        _detected_wf["steps_targets"] = _steps_targets
                        _detected_wf["steps_default"] = _steps_targets[0]["default"]

                    # Reference-to-video workflows: refs wire through [ref_N] slots;
                    # the single-image / first-last image mappings don't apply
                    if _is_r2v:
                        _detected_wf["is_ref2video"] = True
                        _ref_image_nodes.sort()
                        if _ref_image_nodes:
                            _detected_wf["reference_image_node_ids"] = [nid for _, nid in _ref_image_nodes]
                        elif _load_image_candidates:
                            _detected_wf["reference_image_node_ids"] = list(_load_image_candidates)
                        _detected_wf.pop("load_image_node_id", None)
                        _detected_wf.pop("load_image_first_node_id", None)
                        _detected_wf.pop("load_image_last_node_id", None)

                    # MiniMax H3 clips accept any length between 1 and 15 seconds
                    if "minimax_h3" in _wf_key.lower():
                        _detected_wf["min_duration"] = MIN_SHOT_DURATION
                        _detected_wf["max_duration"] = MAX_SHOT_DURATION

                    VIDEO_WORKFLOWS[_wf_key] = _detected_wf
                        
                except Exception as e:
                    # Skip unparseable files but surface why - a silent skip here
                    # makes workflows vanish from the UI with no trace
                    print(f"[WARN] Could not parse video workflow '{_wf_file}': {e}")

# Legacy Key Mapping & Defaults
# Resolve wan22_flfi2v to any discovered FLFI2V workflow
if "wan22_flfi2v" not in VIDEO_WORKFLOWS:
    _fl_candidates = [k for k, v in VIDEO_WORKFLOWS.items() if v.get("is_flfi2v")]
    if _fl_candidates:
        VIDEO_WORKFLOWS["wan22_flfi2v"] = VIDEO_WORKFLOWS[_fl_candidates[0]]
    elif "default" in VIDEO_WORKFLOWS:
        VIDEO_WORKFLOWS["wan22_flfi2v"] = VIDEO_WORKFLOWS["default"]

# Ensure a "default" workflow exists for backward compatibility
if "default" not in VIDEO_WORKFLOWS:
    if "wan22_workflow" in VIDEO_WORKFLOWS:
        VIDEO_WORKFLOWS["default"] = VIDEO_WORKFLOWS["wan22_workflow"]
    elif VIDEO_WORKFLOWS:
        _first_key = list(VIDEO_WORKFLOWS.keys())[0]
        VIDEO_WORKFLOWS["default"] = VIDEO_WORKFLOWS[_first_key]

# Helper constant for ThenVsNow directors
THEN_VS_NOW_DIRECTORS = ["then_vs_now"]

# Legacy single workflow settings (deprecated, use VIDEO_WORKFLOWS instead)
# Node IDs are resolved per workflow via VIDEO_WORKFLOWS discovery (title tags
# and class-type heuristics) - no hardcoded global fallback IDs.
WORKFLOW_PATH = resolve_path("workflow/video/wan22_workflow.json")

# ==========================================
# IMAGE GENERATION CONFIGURATION
# ==========================================
# Image generation mode: "gemini", "comfyui", or "geminiweb"
IMAGE_GENERATION_MODE = os.getenv("IMAGE_GENERATION_MODE", "comfyui")  # Options: "gemini", "comfyui", "geminiweb", "flow"

# Default negative prompt for ComfyUI image generation
# Common negative prompts: "blurry, low quality, distorted, deformed"
DEFAULT_NEGATIVE_PROMPT = "Vibrant colors, overexposed, static, blurry details, subtitles, style, artwork, painting, image, still, overall grayish, worst quality, low quality, JPEG compression residue, ugly, incomplete, extra fingers, poorly drawn hands, poorly drawn faces, deformed, disfigured, distorted limbs, fingers fused together, static image, cluttered background, three legs, many people in the background, walking backwards, blurry, too dark, too bright, too saturated, too sharp, too soft, too high contrast, too bland, too monotonous, too complex, too simple, too abstract, text, logo, watermark, signature"

# Number of images to generate per shot (with different seeds)
# Set to 1 for single image per shot, or higher for multiple variations
# Each image will be named: shot_001_001.png, shot_001_002.png, etc.
IMAGES_PER_SHOT = 1

# Output directory for generated images
IMAGES_OUTPUT_DIR = resolve_path(os.path.join(OUTPUT_DIR, "generated_images"))

# Image aspect ratio (options: "1:1", "16:9", "9:16", "4:3", "3:4")
IMAGE_ASPECT_RATIO = os.getenv("IMAGE_ASPECT_RATIO", "16:9")

# Image resolution (options: "512", "1024", "1280" "2048")
IMAGE_RESOLUTION = os.getenv("IMAGE_RESOLUTION", "2048")

# ==========================================
# IMAGE WORKFLOW CONFIGURATION
# ==========================================
# Active image workflow to use (must exist in IMAGE_WORKFLOWS)
IMAGE_WORKFLOW = os.getenv("IMAGE_WORKFLOW", "krea2_reference")

# Image workflow definitions
# Each workflow is auto-detected from the workflow/image directory
IMAGE_WORKFLOWS = {}

# ==========================================
# DYNAMIC IMAGE WORKFLOW DISCOVERY
# ==========================================
# Auto-discover any new image workflows in the workflow/image directory
_image_workflow_dir = resolve_path("workflow/image")
if os.path.exists(_image_workflow_dir):
    for _wf_file in os.listdir(_image_workflow_dir):
        if _wf_file.endswith(".json"):
            _wf_key = os.path.splitext(_wf_file)[0]
            if _wf_key not in IMAGE_WORKFLOWS:
                _wf_path = os.path.join(_image_workflow_dir, _wf_file)
                try:
                    with open(_wf_path, "r", encoding="utf-8") as _f:
                        _wf_raw = json.load(_f)
                    
                    # Normalize workflow format (API JSON vs Workflow JSON)
                    _wf_nodes = {}
                    if "nodes" in _wf_raw and isinstance(_wf_raw["nodes"], list):
                        # Workflow JSON format
                        for _n in _wf_raw["nodes"]:
                            _n_id = str(_n.get("id", ""))
                            if _n_id:
                                _wf_nodes[_n_id] = {
                                    "class_type": _n.get("type", ""),
                                    "_meta": {"title": _n.get("title", "")}
                                }
                    elif isinstance(_wf_raw, dict):
                        # API JSON format
                        _wf_nodes = _wf_raw
                    
                    _text_node_id = None
                    _neg_text_node_id = None
                    _ksampler_node_id = None
                    _vae_node_id = None
                    _save_node_id = None
                    _load_reference_node_id = None
                    _ipadapter_node_id = None
                    
                    _text_candidates = []
                    _sampler_candidates = []
                    _vae_candidates = []
                    _save_candidates = []
                    _load_image_candidates = []
                    _ipadapter_candidates = []
                    
                    # 1. First pass: strict tag matching and gathering candidates
                    for _n_id, _n_data in _wf_nodes.items():
                        if not isinstance(_n_data, dict): continue
                        _title = _n_data.get("_meta", {}).get("title", "")
                        if not _title: _title = ""
                        _title = _title.lower()
                        _class_type = _n_data.get("class_type", "")
                        
                        # Explicit title tag discovery
                        if "[positive]" in _title or "[prompt]" in _title:
                            _text_node_id = _n_id
                        elif "[negative]" in _title or "[neg]" in _title:
                            _neg_text_node_id = _n_id
                        elif "[ksampler]" in _title or "[sampler]" in _title:
                            _ksampler_node_id = _n_id
                        elif "[vae]" in _title:
                            _vae_node_id = _n_id
                        elif "[save]" in _title:
                            _save_node_id = _n_id
                        elif "[reference]" in _title or "[load_ref]" in _title:
                            _load_reference_node_id = _n_id
                        elif "[ipadapter]" in _title:
                            _ipadapter_node_id = _n_id
                            
                        # Candidate gathering for heuristics
                        if "CLIPTextEncode" == _class_type:
                            _text_candidates.append((_n_id, _title))
                        if any(x in _class_type for x in ["KSampler", "SamplerCustomAdvanced", "KSamplerAdvanced", "KSampler (Advanced)"]):
                            _sampler_candidates.append(_n_id)
                        if "VAEDecode" == _class_type:
                            _vae_candidates.append(_n_id)
                        if "SaveImage" == _class_type:
                            _save_candidates.append(_n_id)
                        if "LoadImage" == _class_type:
                            _load_image_candidates.append(_n_id)
                        if "IPAdapter" in _class_type:
                            _ipadapter_candidates.append(_n_id)
                    
                    # 2. Second pass: Tracing connections from the identified KSampler
                    # This is much more robust than title matching
                    if not _ksampler_node_id and _sampler_candidates:
                        _ksampler_node_id = _sampler_candidates[0]
                    
                    if _ksampler_node_id:
                        _sampler_node = _wf_nodes.get(_ksampler_node_id)
                        _inputs = _sampler_node.get("inputs", {})

                        # Trace Positive Prompt - follow full chain until CLIPTextEncode
                        if not _text_node_id:
                            for _pos_input in ["positive", "conditioning", "guider"]:
                                if _pos_input in _inputs:
                                    _p_val = _inputs[_pos_input]
                                    if isinstance(_p_val, list) and len(_p_val) > 0:
                                        _current_node_id = str(_p_val[0])

                                        # Follow the chain recursively (max 10 hops to prevent infinite loops)
                                        for _hop in range(10):
                                            _current_node = _wf_nodes.get(_current_node_id)
                                            if not _current_node:
                                                break

                                            _class_type = _current_node.get("class_type", "")

                                            # Found CLIPTextEncode - this is the target
                                            if "CLIPTextEncode" in _class_type:
                                                _text_node_id = _current_node_id
                                                break

                                            # For guider nodes, trace through their conditioning input
                                            _current_inputs = _current_node.get("inputs", {})
                                            if "conditioning" in _current_inputs:
                                                _c_val = _current_inputs["conditioning"]
                                                if isinstance(_c_val, list) and len(_c_val) > 0:
                                                    _current_node_id = str(_c_val[0])
                                                    continue

                                            # Not a guider or CLIPTextEncode, stop tracing
                                            break

                                    if _text_node_id:
                                        break

                        # Trace Negative Prompt
                        if not _neg_text_node_id and "negative" in _inputs:
                            _n_val = _inputs["negative"]
                            if isinstance(_n_val, list) and len(_n_val) > 0:
                                _neg_text_node_id = str(_n_val[0])

                    # 3. Third pass: Heuristics for missing IDs
                    # Text Nodes (Positive/Negative)
                    if not _text_node_id:
                        # Improved heuristic: pick "positive" or "prompt", but EXCLUDE those that look like negative prompts
                        _pos_filter = [c[0] for c in _text_candidates if "positive" in c[1] or ("prompt" in c[1] and "negative" not in c[1] and "neg " not in c[1])]
                        if _pos_filter: _text_node_id = _pos_filter[0]
                        elif len(_text_candidates) > 0: _text_node_id = _text_candidates[0][0]
                    
                    if not _neg_text_node_id:
                        _neg_filter = [c[0] for c in _text_candidates if "negative" in c[1] or "neg" in c[1]]
                        if _neg_filter: _neg_text_node_id = _neg_filter[0]
                        elif len(_text_candidates) > 1:
                            # If we have 2+ nodes and haven't picked the positive one already
                            if _text_candidates[1][0] != _text_node_id:
                                _neg_text_node_id = _text_candidates[1][0]
                    
                    # VAE / Save / LoadRef / IPAdapter (Sampler already handled in tracing pass)
                    if not _vae_node_id and _vae_candidates: _vae_node_id = _vae_candidates[0]
                    if not _save_node_id and _save_candidates: _save_node_id = _save_candidates[0]
                    if not _load_reference_node_id and _load_image_candidates: _load_reference_node_id = _load_image_candidates[0]
                    if not _ipadapter_node_id and _ipadapter_candidates: _ipadapter_node_id = _ipadapter_candidates[0]

                    # Always add the workflow if it was parseable
                    IMAGE_WORKFLOWS[_wf_key] = {
                        "workflow_path": _wf_path,
                        "text_node_id": _text_node_id,
                        "neg_text_node_id": _neg_text_node_id,
                        "ksampler_node_id": _ksampler_node_id,
                        "vae_node_id": _vae_node_id,
                        "save_node_id": _save_node_id,
                        "load_reference_node_id": _load_reference_node_id,
                        "ipadapter_node_id": _ipadapter_node_id,
                        "description": f"Auto-detected image workflow: {_wf_key}"
                    }

                    # Steps: [steps] tag wins; fall back to sampler nodes with
                    # a steps input (literal or traced through a link)
                    _steps_targets = _detect_steps_nodes(_wf_nodes) if _detect_steps_nodes else []
                    if _steps_targets:
                        IMAGE_WORKFLOWS[_wf_key]["steps_targets"] = _steps_targets
                        IMAGE_WORKFLOWS[_wf_key]["steps_default"] = _steps_targets[0]["default"]
                        
                except Exception as e:
                    # Skip unparseable files but surface why - a silent skip here
                    # makes workflows vanish from the UI with no trace
                    print(f"[WARN] Could not parse image workflow '{_wf_file}': {e}")

# Ensure a "default" image workflow exists
if "default" not in IMAGE_WORKFLOWS:
    if "flux" in IMAGE_WORKFLOWS:
        IMAGE_WORKFLOWS["default"] = IMAGE_WORKFLOWS["flux"]
    elif "image_generation_workflow" in IMAGE_WORKFLOWS:
        IMAGE_WORKFLOWS["default"] = IMAGE_WORKFLOWS["image_generation_workflow"]
    elif IMAGE_WORKFLOWS:
        _first_key = list(IMAGE_WORKFLOWS.keys())[0]
        IMAGE_WORKFLOWS["default"] = IMAGE_WORKFLOWS[_first_key]

# Legacy single workflow settings (deprecated, use IMAGE_WORKFLOWS instead)
# Kept for backward compatibility
IMAGE_WORKFLOW_PATH = resolve_path("workflow/image/image_generation_workflow.json")
IMAGE_TEXT_NODE_ID = "6"
IMAGE_NEG_TEXT_NODE_ID = None
IMAGE_KSAMPLER_NODE_ID = "13"
IMAGE_VAE_NODE_ID = "8"
IMAGE_SAVE_NODE_ID = "9"

# ==========================================
# VIDEO GENERATION CONFIGURATION
# ==========================================
# Video generation mode: "comfyui" or "geminiweb"
VIDEO_GENERATION_MODE = os.getenv("VIDEO_GENERATION_MODE", "comfyui")

# Default video length per shot (in seconds)
DEFAULT_SHOT_LENGTH = float(os.getenv("DEFAULT_SHOT_LENGTH", "5"))

# MIN_SHOT_DURATION / MAX_SHOT_DURATION are defined above the workflow
# discovery block (they are referenced there for MiniMax H3 workflows).

# Cut times in video_prompt must leave this much room before the clip ends so
# the final sub-shot can play out (H3 frame snapping can extend a clip slightly)
VIDEO_PROMPT_CUT_MARGIN_SECONDS = 0.7

# Maximum number of shots to generate (for testing)
# Set to 0 for no limit (generates all shots from story)
# Recommended for testing: 3-5 shots
DEFAULT_MAX_SHOTS = 0  # 0 = no limit

# ==========================================
# SHOT PLANNING CONFIGURATION
# ==========================================
# Default number of shots to generate per scene (when no max_shots specified)
DEFAULT_SHOTS_PER_SCENE = 0  # 0 = auto (LLM determines based on context or duration)

# Minimum shots per scene (enforced in planning logic)
MIN_SHOTS_PER_SCENE = 0  # 0 = no hard minimum

# Maximum shots per scene (prevents over-generation for long stories)
MAX_SHOTS_PER_SCENE = 0  # 0 = no hard maximum

# ==========================================
# SCENE DURATION CONFIGURATION
# ==========================================
# Minimum scene duration in seconds (for intelligent scene-based shot distribution)
MIN_SCENE_LENGTH = 15  # Each scene should be at least 15 seconds

# Tolerance for scene duration validation (as percentage, e.g., 0.15 = 15%)
# If sum of scene durations deviates more than this from target, auto-correction is applied
SCENE_DURATION_TOLERANCE = 0.15  # 15% tolerance for duration validation

# Video framerate (fps)
VIDEO_FPS = 16

# Video aspect ratio (options: "1:1", "16:9", "9:16", "4:3", "3:4")
# Default uses same as images for compatibility
VIDEO_ASPECT_RATIO = os.getenv("VIDEO_ASPECT_RATIO", "16:9")

# Video resolution (options: "512", "720", "1024", "1080", "1280", "2048",
# or p-labels "120p"/"240p"/"480p"/"720p"/"1080p")
# For landscape: width = resolution, height calculated from aspect ratio
# For portrait: height = resolution, width calculated from aspect ratio
VIDEO_RESOLUTION = os.getenv("VIDEO_RESOLUTION", "1280")  # 720p HD (1280x720 for 16:9)

# Case-insensitive substring matched against the video workflow filename to
# detect MiniMax H3 workflows (e.g. "minimax_h3_i2v.json"). These workflows
# require dimensions that are multiples of 32 instead of the usual 8.
MINIMAX_H3_WORKFLOW_MARKER = "minimax_h3"

# Append image prompt to motion prompt for video generation
# When enabled, the image_prompt will be concatenated with motion_prompt
# This can help video AI models better understand the scene context and generate more accurate videos
#
# Benefits:
# - Provides visual context to the video generation model
# - Helps maintain consistency between the reference image and generated video
# - Can improve motion prediction based on scene description
#
# Trade-offs:
# - Longer prompts may slow down video generation slightly
# - Some video models work better with shorter prompts
#
# Recommendations:
# - Enable for Wan 2.2 and similar models that benefit from detailed context
# - Set to "end" for most use cases (motion + image description)
# - Set to "start" if you want visual context emphasized first
APPEND_IMAGE_TO_MOTION_PROMPT = False  # Set to True to enable image prompt appending

# Position to append image prompt: "start" or "end"
# "start" = image_prompt + motion_prompt (image description first, then motion)
# "end" = motion_prompt + image_prompt (motion first, then image description)
IMAGE_PROMPT_APPEND_POSITION = "end"  # Options: "start", "end"

# Target total video length (in seconds)
# Set to None to generate based on story length
# Note: If both DEFAULT_MAX_SHOTS and TARGET_VIDEO_LENGTH are set,
#       max_shots will be calculated as: int(TARGET_VIDEO_LENGTH / DEFAULT_SHOT_LENGTH)
TARGET_VIDEO_LENGTH = _env_int("TARGET_VIDEO_LENGTH", 600)  # or specify like: 60.0 for 60 seconds

# Movie screenplays (directors/story/movie/*): share of the film's running time
# taken by spoken words. Dialogue is lip-synced speech authored by the video
# model; narration is the narrator's voice-over. The rest is action, reaction
# and silence. 0.40 + 0.15 = speech for ~55% of a film, close to a real
# feature (which averages 60-80 spoken dialogue words per screen minute at
# 2.5 words/s). Raise MOVIE_DIALOGUE_SHARE for talk-driven films.
MOVIE_DIALOGUE_SHARE = _env_float("MOVIE_DIALOGUE_SHARE", 0.40)
MOVIE_NARRATION_SHARE = _env_float("MOVIE_NARRATION_SHARE", 0.15)

# Video rendering timeout (in seconds)
# Maximum time to wait for a single video render to complete
VIDEO_RENDER_TIMEOUT = _env_int("VIDEO_RENDER_TIMEOUT", 900)  # 15 minutes

# LoRA node IDs in the workflow (for camera-based LoRA loading)
# Array of LoRA node pairs - each pair contains HIGH_NOISE_LORA_NODE_ID and LOW_NOISE_LORA_NODE_ID
# This allows up to 4 different camera types to load their LoRAs simultaneously
LORA_NODES = [
    {"HIGH_NOISE_LORA_NODE_ID": "128", "LOW_NOISE_LORA_NODE_ID": "127"},
    {"HIGH_NOISE_LORA_NODE_ID": "130", "LOW_NOISE_LORA_NODE_ID": "131"},
    {"HIGH_NOISE_LORA_NODE_ID": "132", "LOW_NOISE_LORA_NODE_ID": "133"},
    {"HIGH_NOISE_LORA_NODE_ID": "134", "LOW_NOISE_LORA_NODE_ID": "135"},
]

# Legacy single node IDs (for backward compatibility)
LORA_NODE_ID = "127"
LORA_NODE_ID_2 = "128"

# ==========================================
# CAMERA-TO-LORA MAPPING
# ==========================================
# Map camera types to specific LoRA files and trigger keywords for different motion effects
# Camera types from shots.json will be matched to these LoRAs
# Trigger keywords are appended to motion prompts to activate specific LoRA effects
#
# Each shot can have multiple cameras (e.g., "dolly,pan" or ["pan", "drone"])
# When multiple cameras are present, they are assigned to LORA_NODES pairs sequentially:
# - First camera -> LORA_NODES[0]
# - Second camera -> LORA_NODES[1]
# - Third camera -> LORA_NODES[2]
# - Fourth camera -> LORA_NODES[3]
#
# Each camera type has:
# - high_noise_lora: High noise model for more dynamic motion
# - low_noise_lora: Low noise model for more stable/subtle motion
# - trigger_keyword: Text appended to motion prompt to activate LoRA effects
# - strength_low: LoRA strength for low noise model (0.0 to 1.0), required
# - strength_high: LoRA strength for high noise model (0.0 to 1.0), required
CAMERA_LORA_MAPPING = {
    "slow pan": {
        "high_noise_lora": "",
        "low_noise_lora": "",
        "trigger_keyword": "slow pan",
        "strength_low": 0.0,
        "strength_high": 0.0
    },
    "pan": {
        "high_noise_lora": "",
        "low_noise_lora": "",
        "trigger_keyword": "pan",
        "strength_low": 0.0,
        "strength_high": 0.0
    },
    "static": {
        "high_noise_lora": "",
        "low_noise_lora": "",
        "trigger_keyword": "static shot",
        "strength_low": 0.0,
        "strength_high": 0.0
    },
    "dolly": {
        "high_noise_lora": "dolly-zoom-wan22-high.safetensors",
        "low_noise_lora": "",
        "trigger_keyword": "dolly-zoom shot",
        "strength_low": 0.0,
        "strength_high": 1.0
    },
    "orbit": {
        "high_noise_lora": "Surround_Camera_S1440.safetensors",
        "low_noise_lora": "",
        "trigger_keyword": "ymq",
        "strength_low": 0.0,
        "strength_high": 1.0
    },
    "zoom": {
        "high_noise_lora": "POV_Parkour_high_noise.safetensors",
        "low_noise_lora": "POV_Parkour_low_noise.safetensors",
        "trigger_keyword": "POV Parkour",
        "strength_low": 1.0,
        "strength_high": 1.0
    },
    "tracking": {
        "high_noise_lora": "",
        "low_noise_lora": "",
        "trigger_keyword": "tracking shot",
        "strength_low": 0.0,
        "strength_high": 0.8
    },
    "drone": {
        "high_noise_lora": "wan22-video8-drone-16-sel-2.safetensors",
        "low_noise_lora": "",
        "trigger_keyword": "drone shot",
        "strength_low": 0.0,
        "strength_high": 0.9
    },
    "arc": {
        "high_noise_lora": "wan22-video10-arcshot-16-sel-7-high.safetensors",
        "low_noise_lora": "",
        "trigger_keyword": "arc shot",
        "strength_low": 0.0,
        "strength_high": 0.8
    },
    "walk": {
        "high_noise_lora": "Walk01_HighWan2_2.safetensors",
        "low_noise_lora": "Walk01_LowWan2_2.safetensors",
        "trigger_keyword": "walking into the direction of the moving camera",
        "strength_low": 0.0,
        "strength_high": 0.9
    },
    "fpv": {
        "high_noise_lora": "wan2.2extremebodycam_000000300_high_noise.safetensors",
        "low_noise_lora": "",
        "trigger_keyword": "the viewer runs trought , the hand shows throught camera",
        "strength_low": 0.0,
        "strength_high": 0.9
    },
    "dronedive": {
        "high_noise_lora": "FPV_drone_dive_high_noise.safetensors",
        "low_noise_lora": "",
        "trigger_keyword": "Dr0ne Div3",
        "strength_low": 0.0,
        "strength_high": 1.0
    },
    "bullettime": {
        "high_noise_lora": "wan2.2bullet_time_high_noise.safetensors",
        "low_noise_lora": "",
        "trigger_keyword": "BULLETTIME",
        "strength_low": 0.0,
        "strength_high": 0.9
    },
    "selfie": {
        "high_noise_lora": "wan2.2extremebodycam_000000300_high_noise.safetensors",
        "low_noise_lora": "",
        "trigger_keyword": "handheld POV movement",
        "strength_low": 0.0,
        "strength_high": 0.8
    },
    "default": {
        "high_noise_lora": "",
        "low_noise_lora": "",
        "trigger_keyword": "",
        "strength_low": 0.0,
        "strength_high": 0.8
    }
}

# ==========================================
# WORKFLOW EXECUTION MODE
# ==========================================
# Step progression mode: "auto" or "manual"
# - auto: Automatically proceed to next step after completion
# - manual: Stop after each step, require user to continue or re-execute
AUTO_STEP_MODE = True  # True = auto, False = manual


# ==========================================
# DIRECTOR CONFIGURATION
# ==========================================
# Default directors to use for each step
# Director files are stored in directors/{type}/{name}.md
# Available directors depend on files in the directors folder

# Story generation director (default, dramatic, documentary, time_traveler, netflix_documentary, youtube_documentary, prehistoric_dinosaur, prehistoric_pov)
STORY_DIRECTOR = "default"

# Shots director (default, artistic, time_traveler, prehistoric_dinosaur, prehistoric_pov)
SHOTS_DIRECTOR = "default"

# Default prompt style for video generation when a shot/project doesn't specify one:
#   "video"  - detailed timestamped MiniMax H3 video_prompt (falls back to motion_prompt
#              when the shot has no video_prompt)
#   "motion" - classic short motion_prompt (Wan 2.2 style)
DEFAULT_PROMPT_MODE = os.getenv("PROMPT_MODE", "video")


# ==========================================
# WATERMARK REMOVAL CONFIGURATION
# ==========================================
# External watermark removal tools (full paths)
GEMINI_WATERMARK_TOOL_IMAGE = os.getenv("GEMINI_WATERMARK_TOOL_IMAGE", "GeminiWatermarkTool")
GEMINI_WATERMARK_TOOL_VIDEO = os.getenv("GEMINI_WATERMARK_TOOL_VIDEO", "")

# Watermark removal method: "builtin" or "external"
# - builtin: Uses the internal high-precision image restoration (for images only)
# - external: Calls the configured external tool with the file path as the first argument
WATERMARK_REMOVAL_METHOD = os.getenv("WATERMARK_REMOVAL_METHOD", "builtin")

# ==========================================
# NARRATION/TTS CONFIGURATION
# ==========================================
# Whether to generate narration for videos
GENERATE_NARRATION = _env_bool("GENERATE_NARRATION", False)  # Set to True to enable narration by default

# TTS method: "comfyui", "local" (edge-tts), or "elevenlabs"
TTS_METHOD = os.getenv("TTS_METHOD", "local")  # Options: "comfyui", "local", "elevenlabs"

# ComfyUI TTS workflows
# Each workflow defines its own node IDs and path
TTS_WORKFLOW = os.getenv("TTS_WORKFLOW", "default")
TTS_WORKFLOWS = {
    "default": {
        "workflow_path": resolve_path("workflow/voice/tts_workflow.json"),
        "text_node_id": "text_input_node",  # Node ID for text input
        "save_node_id": "save_audio_node",   # Node ID for audio output/save
        "description": "Default ComfyUI TTS workflow"
    }
}

# ==========================================
# DYNAMIC TTS WORKFLOW DISCOVERY
# ==========================================
# Auto-discover TTS workflows in workflow/voice. Node discovery: title tags
# first ([tts_text]/[text]/[prompt]/[input] and [audio_out]/[save_audio]/
# [out_audio]), then heuristics (a node with a string "text"-like input for
# injection; SaveAudio*/PreviewAudio* for the output). A static TTS_WORKFLOWS
# entry with the same name always wins, so users can override discovery.
_tts_workflow_dir = resolve_path("workflow/voice")
if os.path.exists(_tts_workflow_dir):
    for _wf_file in os.listdir(_tts_workflow_dir):
        if not _wf_file.endswith(".json") or "example" in _wf_file.lower():
            continue
        _wf_key = os.path.splitext(_wf_file)[0]
        if _wf_key in TTS_WORKFLOWS:
            continue
        _wf_path = os.path.join(_tts_workflow_dir, _wf_file)
        try:
            with open(_wf_path, "r", encoding="utf-8") as _f:
                _wf_raw = json.load(_f)

            # Normalize workflow format (API JSON vs Workflow JSON)
            _wf_nodes = {}
            if "nodes" in _wf_raw and isinstance(_wf_raw["nodes"], list):
                # Workflow JSON format
                for _n in _wf_raw["nodes"]:
                    _n_id = str(_n.get("id", ""))
                    if _n_id:
                        _wf_nodes[_n_id] = {
                            "class_type": _n.get("type", ""),
                            "_meta": {"title": _n.get("title", "")},
                            "inputs": _n.get("inputs_values", _n.get("inputs", {})) or {}
                        }
            elif isinstance(_wf_raw, dict):
                # API JSON format
                _wf_nodes = _wf_raw

            _text_node_id = None
            _save_node_id = None
            _seed_node_id = None

            # 1. First pass: strict title-tag matching
            for _n_id, _n_data in _wf_nodes.items():
                if not isinstance(_n_data, dict):
                    continue
                _title = (_n_data.get("_meta", {}).get("title", "") or "").lower()

                if any(tag in _title for tag in ("[tts_text]", "[text]", "[prompt]", "[input]")):
                    _text_node_id = _n_id
                if any(tag in _title for tag in ("[audio_out]", "[out_audio]", "[save_audio]")):
                    _save_node_id = _n_id
                if "[seed]" in _title:
                    _seed_node_id = _n_id

            # 2. Heuristic fallbacks for missing IDs
            if not _text_node_id:
                for _n_id, _n_data in _wf_nodes.items():
                    if not isinstance(_n_data, dict):
                        continue
                    _inputs = _n_data.get("inputs", {}) or {}
                    if any(isinstance(_inputs.get(_k), str)
                           for _k in ("text", "tts_text", "input_text", "text_input", "string")):
                        _text_node_id = _n_id
                        break

            if not _save_node_id:
                for _n_id, _n_data in _wf_nodes.items():
                    if isinstance(_n_data, dict) and \
                            str(_n_data.get("class_type", "")).startswith(("SaveAudio", "PreviewAudio")):
                        _save_node_id = _n_id
                        break

            if not _seed_node_id:
                # A node with a numeric seed/noise_seed input (often the same
                # node as the text input, e.g. Drama3Generate)
                for _n_id, _n_data in _wf_nodes.items():
                    if not isinstance(_n_data, dict):
                        continue
                    _inputs = _n_data.get("inputs", {}) or {}
                    if isinstance(_inputs.get("seed"), (int, float)) or isinstance(_inputs.get("noise_seed"), (int, float)):
                        _seed_node_id = _n_id
                        break

            # Only register workflows where we can inject the narration text
            if _text_node_id:
                TTS_WORKFLOWS[_wf_key] = {
                    "workflow_path": _wf_path,
                    "text_node_id": _text_node_id,
                    "save_node_id": _save_node_id,
                    "seed_node_id": _seed_node_id,
                    "description": f"Auto-detected TTS workflow: {_wf_key}"
                }

                # Steps: [steps] tag wins; fall back to sampler nodes with a
                # steps input (literal or traced through a link)
                _steps_targets = _detect_steps_nodes(_wf_nodes) if _detect_steps_nodes else []
                if _steps_targets:
                    TTS_WORKFLOWS[_wf_key]["steps_targets"] = _steps_targets
                    TTS_WORKFLOWS[_wf_key]["steps_default"] = _steps_targets[0]["default"]

        except Exception:
            # Silently skip unparseable files
            pass

# The static "default" entry points at workflow/voice/tts_workflow.json, which
# need not exist. When it is missing, alias "default" to the first discovered
# workflow so TTS_WORKFLOW = "default" stays usable.
if not os.path.exists(TTS_WORKFLOWS.get("default", {}).get("workflow_path", "")):
    for _wf_key, _wf_cfg in TTS_WORKFLOWS.items():
        if _wf_key != "default" and os.path.exists(_wf_cfg.get("workflow_path", "")):
            TTS_WORKFLOWS["default"] = _wf_cfg
            break

# ==========================================
# SOUNDFX CONFIGURATION
# ==========================================
# Active soundfx workflow to use (must exist in SOUNDFX_WORKFLOWS)
SOUNDFX_WORKFLOW = os.getenv("SOUNDFX_WORKFLOW", "mmaudio")

# SoundFX workflow definitions
# Each workflow is auto-detected from the workflow/soundfx directory
SOUNDFX_WORKFLOWS = {}

# ==========================================
# DYNAMIC SOUNDFX WORKFLOW DISCOVERY
# ==========================================
# Auto-discover any new soundfx workflows in the workflow/soundfx directory
_soundfx_workflow_dir = resolve_path("workflow/soundfx")
if os.path.exists(_soundfx_workflow_dir):
    for _wf_file in os.listdir(_soundfx_workflow_dir):
        if _wf_file.endswith(".json"):
            _wf_key = os.path.splitext(_wf_file)[0]
            if _wf_key not in SOUNDFX_WORKFLOWS:
                _wf_path = os.path.join(_soundfx_workflow_dir, _wf_file)
                try:
                    with open(_wf_path, "r", encoding="utf-8") as _f:
                        _wf_raw = json.load(_f)
                    
                    # Normalize workflow format (API JSON vs Workflow JSON)
                    _wf_nodes = {}
                    if "nodes" in _wf_raw and isinstance(_wf_raw["nodes"], list):
                        # Workflow JSON format
                        for _n in _wf_raw["nodes"]:
                            _n_id = str(_n.get("id", ""))
                            if _n_id:
                                _wf_nodes[_n_id] = {
                                    "class_type": _n.get("type", ""),
                                    "_meta": {"title": _n.get("title", "")},
                                    "inputs": _n.get("inputs_values", _n.get("inputs", {})) or {}
                                }
                    elif isinstance(_wf_raw, dict):
                        # API JSON format
                        _wf_nodes = _wf_raw

                    _load_video_node_id = None
                    _sampler_node_id = None
                    _combine_node_id = None
                    _seed_node_id = None
                    
                    # Candidates
                    _load_video_candidates = []
                    _sampler_candidates = []
                    _combine_candidates = []
                    
                    # 1. First pass: strict tag matching and gathering candidates
                    for _n_id, _n_data in _wf_nodes.items():
                        if not isinstance(_n_data, dict): continue
                        _title = _n_data.get("_meta", {}).get("title", "")
                        if not _title: _title = ""
                        _title = _title.lower()
                        _class_type = _n_data.get("class_type", "")
                        
                        # Explicit title tag discovery
                        if any(tag in _title for tag in ["[video_in]", "[in_video]", "[input_video]", "[load_video]"]):
                            _load_video_node_id = _n_id
                        elif any(tag in _title for tag in ["[sampler]", "[prompt]", "[generator]", "[woosh_sampler]"]):
                            _sampler_node_id = _n_id
                        elif any(tag in _title for tag in ["[video_out]", "[out_video]", "[combine]", "[video_combine]", "[save_video]"]):
                            _combine_node_id = _n_id
                        if "[seed]" in _title:
                            _seed_node_id = _n_id

                        # Candidate gathering for heuristics
                        if _class_type in ["VHS_LoadVideo", "WooshLoadVideo"]:
                            _load_video_candidates.append(_n_id)
                        if _class_type in ["MMAudioSampler", "WooshSample"]:
                            _sampler_candidates.append(_n_id)
                        if _class_type in ["VHS_VideoCombine"]:
                            _combine_candidates.append(_n_id)

                    # 2. Heuristics fallbacks for missing IDs
                    if not _load_video_node_id and _load_video_candidates:
                        # Prefer VHS_LoadVideo if multiple candidates exist during heuristics
                        _vhs_loads = [cid for cid in _load_video_candidates if _wf_nodes.get(cid, {}).get("class_type") == "VHS_LoadVideo"]
                        _load_video_node_id = _vhs_loads[0] if _vhs_loads else _load_video_candidates[0]

                    if not _sampler_node_id and _sampler_candidates:
                        _sampler_node_id = _sampler_candidates[0]
                    if not _combine_node_id and _combine_candidates:
                        _combine_node_id = _combine_candidates[0]
                    if not _seed_node_id:
                        # Prefer the sampler's seed input, else any node with one
                        for _cid in _sampler_candidates:
                            _inputs = _wf_nodes.get(_cid, {}).get("inputs", {}) or {}
                            if "seed" in _inputs or "noise_seed" in _inputs:
                                _seed_node_id = _cid
                                break
                        if not _seed_node_id:
                            for _cid, _cdata in _wf_nodes.items():
                                _inputs = _cdata.get("inputs", {}) or {} if isinstance(_cdata, dict) else {}
                                if "seed" in _inputs or "noise_seed" in _inputs:
                                    _seed_node_id = _cid
                                    break

                    # Always add the workflow if it was parseable
                    SOUNDFX_WORKFLOWS[_wf_key] = {
                        "workflow_path": _wf_path,
                        "load_video_node_id": _load_video_node_id,
                        "sampler_node_id": _sampler_node_id,
                        "combine_node_id": _combine_node_id,
                        "seed_node_id": _seed_node_id,
                        "description": f"Auto-detected soundfx workflow: {_wf_key}"
                    }

                    # Steps: [steps] tag wins; fall back to sampler nodes with
                    # a steps input (literal or traced through a link)
                    _steps_targets = _detect_steps_nodes(_wf_nodes) if _detect_steps_nodes else []
                    if _steps_targets:
                        SOUNDFX_WORKFLOWS[_wf_key]["steps_targets"] = _steps_targets
                        SOUNDFX_WORKFLOWS[_wf_key]["steps_default"] = _steps_targets[0]["default"]
                        
                except Exception as e:
                    # Silently skip unparseable files
                    pass

# Ensure a "default" soundfx workflow exists
if "default" not in SOUNDFX_WORKFLOWS:
    if "mmaudio" in SOUNDFX_WORKFLOWS:
        SOUNDFX_WORKFLOWS["default"] = SOUNDFX_WORKFLOWS["mmaudio"]
    elif SOUNDFX_WORKFLOWS:
        _first_key = list(SOUNDFX_WORKFLOWS.keys())[0]
        SOUNDFX_WORKFLOWS["default"] = SOUNDFX_WORKFLOWS[_first_key]

# ==========================================
# MUSIC CONFIGURATION
# ==========================================
# Music generation mode: "comfyui" (ACE-Step / local workflows) or "geminiweb"
# (browser automation on gemini.google.com, prompt sent as "N seconds of ...")
MUSIC_GENERATION_MODE = os.getenv("MUSIC_GENERATION_MODE", "comfyui")

# Maximum music length (seconds) injected into a [duration] node when present
MUSIC_MAX_DURATION_SECONDS = _env_int("MUSIC_MAX_DURATION_SECONDS", 240)

# Active music workflow to use (must exist in MUSIC_WORKFLOWS)
MUSIC_WORKFLOW = os.getenv("MUSIC_WORKFLOW", "default")

# Music workflow definitions
# Each workflow is auto-detected from the workflow/music directory
MUSIC_WORKFLOWS = {}

# ==========================================
# DYNAMIC MUSIC WORKFLOW DISCOVERY
# ==========================================
# Auto-discover any new music workflows in the workflow/music directory.
# Node discovery: title tags first ([prompt], [lyrics], [duration], [audio_out]),
# then class-type heuristics (TextEncodeAceStepAudio / ACEStepSampler / SaveAudio...).
_music_workflow_dir = resolve_path("workflow/music")
if os.path.exists(_music_workflow_dir):
    for _wf_file in os.listdir(_music_workflow_dir):
        if _wf_file.endswith(".json"):
            _wf_key = os.path.splitext(_wf_file)[0]
            if _wf_key not in MUSIC_WORKFLOWS:
                _wf_path = os.path.join(_music_workflow_dir, _wf_file)
                try:
                    with open(_wf_path, "r", encoding="utf-8") as _f:
                        _wf_raw = json.load(_f)

                    # Normalize workflow format (API JSON vs Workflow JSON)
                    _wf_nodes = {}
                    if "nodes" in _wf_raw and isinstance(_wf_raw["nodes"], list):
                        # Workflow JSON format
                        for _n in _wf_raw["nodes"]:
                            _n_id = str(_n.get("id", ""))
                            if _n_id:
                                _wf_nodes[_n_id] = {
                                    "class_type": _n.get("type", ""),
                                    "_meta": {"title": _n.get("title", "")},
                                    "inputs": _n.get("inputs_values", _n.get("inputs", {})) or {}
                                }
                    elif isinstance(_wf_raw, dict):
                        # API JSON format
                        _wf_nodes = _wf_raw

                    _prompt_node_id = None
                    _lyrics_node_id = None
                    _duration_node_id = None
                    _output_node_id = None
                    _seed_node_id = None

                    _prompt_candidates = []
                    _output_candidates = []
                    _seed_candidates = []

                    # 1. First pass: strict tag matching and gathering candidates
                    for _n_id, _n_data in _wf_nodes.items():
                        if not isinstance(_n_data, dict):
                            continue
                        _title = _n_data.get("_meta", {}).get("title", "") or ""
                        _title = _title.lower()
                        _class_type = _n_data.get("class_type", "")

                        # Explicit title tag discovery ([prompt] and [lyrics] may
                        # live on the same node, e.g. native TextEncodeAceStepAudio)
                        if any(tag in _title for tag in ["[prompt]"]):
                            _prompt_node_id = _n_id
                        if any(tag in _title for tag in ["[lyrics]"]):
                            _lyrics_node_id = _n_id
                        if any(tag in _title for tag in ["[duration]"]):
                            _duration_node_id = _n_id
                        if any(tag in _title for tag in ["[audio_out]", "[out_audio]", "[save_audio]", "[music_out]"]):
                            _output_node_id = _n_id
                        if "[seed]" in _title:
                            _seed_node_id = _n_id

                        # Candidate gathering for heuristics
                        if _class_type in ["ACEStepSampler", "TextEncodeAceStepAudio", "CLIPTextEncode", "Textbox"]:
                            _prompt_candidates.append(_n_id)
                        if _class_type.startswith("SaveAudio") or _class_type.startswith("PreviewAudio"):
                            _output_candidates.append(_n_id)
                        if _class_type == "VHS_VideoCombine":
                            _output_candidates.append(_n_id)
                        if _class_type in ("KSampler", "KSamplerAdvanced", "RandomNoise", "ACEStepSampler"):
                            _seed_candidates.append(_n_id)

                    # 2. Heuristics fallbacks for missing IDs
                    if not _prompt_node_id:
                        # Prefer ACE-Step text encoders / samplers over generic CLIPTextEncode
                        _ace = [cid for cid in _prompt_candidates
                                if _wf_nodes.get(cid, {}).get("class_type") in ("ACEStepSampler", "TextEncodeAceStepAudio")]
                        if _ace:
                            _prompt_node_id = _ace[0]
                        elif _prompt_candidates:
                            # Fallback: any node whose inputs contain a prompt-ish key
                            for _cid in _prompt_candidates:
                                _inputs = _wf_nodes.get(_cid, {}).get("inputs", {}) or {}
                                if any(k in _inputs for k in ("prompt", "description", "tags", "text")):
                                    _prompt_node_id = _cid
                                    break
                            if not _prompt_node_id:
                                _prompt_node_id = _prompt_candidates[0]

                    if not _output_node_id and _output_candidates:
                        _save = [cid for cid in _output_candidates
                                 if _wf_nodes.get(cid, {}).get("class_type", "").startswith("SaveAudio")]
                        _output_node_id = _save[0] if _save else _output_candidates[0]

                    if not _seed_node_id:
                        # Prefer a candidate with a real seed/noise_seed input,
                        # else any node that has one
                        for _cid in _seed_candidates:
                            _inputs = _wf_nodes.get(_cid, {}).get("inputs", {}) or {}
                            if "seed" in _inputs or "noise_seed" in _inputs:
                                _seed_node_id = _cid
                                break
                        if not _seed_node_id:
                            for _cid, _cdata in _wf_nodes.items():
                                _inputs = _cdata.get("inputs", {}) or {} if isinstance(_cdata, dict) else {}
                                if "seed" in _inputs or "noise_seed" in _inputs:
                                    _seed_node_id = _cid
                                    break

                    # Only register workflows where we can inject a prompt and read output
                    if _prompt_node_id and _output_node_id:
                        MUSIC_WORKFLOWS[_wf_key] = {
                            "workflow_path": _wf_path,
                            "prompt_node_id": _prompt_node_id,
                            "lyrics_node_id": _lyrics_node_id,
                            "duration_node_id": _duration_node_id,
                            "output_node_id": _output_node_id,
                            "seed_node_id": _seed_node_id,
                            "description": f"Auto-detected music workflow: {_wf_key}"
                        }

                        # Steps: [steps] tag wins; fall back to sampler nodes
                        # with a steps input (literal or traced through a link)
                        _steps_targets = _detect_steps_nodes(_wf_nodes) if _detect_steps_nodes else []
                        if _steps_targets:
                            MUSIC_WORKFLOWS[_wf_key]["steps_targets"] = _steps_targets
                            MUSIC_WORKFLOWS[_wf_key]["steps_default"] = _steps_targets[0]["default"]

                except Exception as e:
                    # Silently skip unparseable files
                    pass

# Ensure a "default" music workflow exists
if "default" not in MUSIC_WORKFLOWS:
    if "acestep_t2m" in MUSIC_WORKFLOWS:
        MUSIC_WORKFLOWS["default"] = MUSIC_WORKFLOWS["acestep_t2m"]
    elif MUSIC_WORKFLOWS:
        _first_key = list(MUSIC_WORKFLOWS.keys())[0]
        MUSIC_WORKFLOWS["default"] = MUSIC_WORKFLOWS[_first_key]

# Legacy single workflow setting (deprecated)
TTS_WORKFLOW_PATH = resolve_path("workflow/voice/tts_workflow.json")

# ==========================================
# ELEVENLABS API CONFIGURATION
# ==========================================
# Get your API key from: https://elevenlabs.io/app/settings/api-keys
ELEVENLABS_API_KEY = decrypt_env_var("ELEVENLABS_API_KEY", "")

# Default voice for TTS
# For edge-tts: voice names like "en-US-AriaNeural", "en-GB-SoniaNeural"
# For ComfyUI: depends on your workflow (e.g., "female_01", "male_01")
# For ElevenLabs: voice IDs or names (e.g., "Rachel", "Domi", "21m00Tcm4TlvDq8ikWAM")
TTS_VOICE = os.getenv("TTS_VOICE", "en-US-AriaNeural")

# ElevenLabs model selection
# Options: "eleven_multilingual_v2", "eleven_turbo_v2", "eleven_monolingual_v1"
ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2")

# ElevenLabs voice settings
ELEVENLABS_STABILITY = float(os.getenv("ELEVENLABS_STABILITY", "0.5"))  # 0.0 to 1.0 (higher = more stable)
ELEVENLABS_SIMILARITY = float(os.getenv("ELEVENLABS_SIMILARITY", "0.75"))  # 0.0 to 1.0 (higher = more similar to original voice)


# ==========================================
# LOGGING CONFIGURATION
# ==========================================
LOG_DIR = resolve_path(os.path.join(OUTPUT_DIR, "logs"))
CONSOLE_LOG_LEVEL = "INFO"
FILE_LOG_LEVEL = "DEBUG"
LOG_MAX_BYTES = 10 * 1024 * 1024  # 10MB
LOG_BACKUP_COUNT = 5


# ==========================================
# CUSTOM PROMPTS FILE CONFIGURATION
# ==========================================
# Default camera type for prompts without explicit camera specification
DEFAULT_CAMERA_FOR_PROMPTS = "static"

# Default motion prompt for shots without explicit motion
DEFAULT_MOTION_FOR_PROMPTS = "Subtle camera movement, slow and smooth"

# Auto-detect camera from prompt text (enabled by default)
AUTO_DETECT_CAMERA_FROM_PROMPTS = True


# Pre-calculate current dimensions
IMAGE_WIDTH, IMAGE_HEIGHT = get_image_dimensions()

# Pre-calculate video dimensions
VIDEO_WIDTH, VIDEO_HEIGHT = get_video_dimensions()


# ==========================================
# IMAGE GENERATION RETRY CONFIGURATION
# ==========================================
# Maximum retry attempts for failed image generation (including initial attempt)
IMAGE_GENERATION_MAX_RETRIES = _env_int("IMAGE_GENERATION_MAX_RETRIES", 3)

# Delay between retry attempts in seconds
IMAGE_GENERATION_RETRY_DELAY = _env_int("IMAGE_GENERATION_RETRY_DELAY", 5)

# Continue to video generation even if some images failed
CONTINUE_ON_PARTIAL_IMAGE_FAILURE = _env_bool("CONTINUE_ON_PARTIAL_IMAGE_FAILURE", True)


# ==========================================
# GEMINIWEB (BROWSER-BASED) IMAGE GENERATION
# ==========================================
# Playwright browser configuration
# Options: "chromium", "firefox", "webkit"
PLAYWRIGHT_BROWSER = os.getenv("PLAYWRIGHT_BROWSER", "chromium").lower()

# Browser channel (only for chromium/webkit)
# Options: "chrome", "msedge", "chrome-beta", etc.
PLAYWRIGHT_CHANNEL = os.getenv("PLAYWRIGHT_CHANNEL", "chrome").lower()

# Browser profile directory for persistent Google login
# We use separate folders for different browsers to avoid compatibility issues
def _get_profile_folder_name():
    if PLAYWRIGHT_BROWSER == "firefox":
        return "firefox_profile"
    if PLAYWRIGHT_BROWSER == "webkit":
        return "webkit_profile"
    
    # Handle chromium-based browsers
    if "msedge" in PLAYWRIGHT_CHANNEL:
        return "edge_profile"
    if "chrome" in PLAYWRIGHT_CHANNEL:
        return "chrome_profile"
    
    return "chromium_profile"

_default_profile_name = _get_profile_folder_name()
GEMINIWEB_CHROME_PROFILE = os.getenv("GEMINIWEB_CHROME_PROFILE", resolve_path(os.path.join(OUTPUT_DIR, _default_profile_name)))
if not os.path.isabs(GEMINIWEB_CHROME_PROFILE):
    GEMINIWEB_CHROME_PROFILE = resolve_path(GEMINIWEB_CHROME_PROFILE)

# Timeout for waiting for image generation (seconds)
GEMINIWEB_TIMEOUT = _env_int("GEMINIWEB_TIMEOUT", 300)

# Seconds a GeminiWeb worker waits for the per-project generation lock before
# proceeding unlocked. The lock serializes image/video generations per project
# chat (Gemini drops one response's image when two generate simultaneously).
GEMINIWEB_CHAT_LOCK_TIMEOUT = int(os.getenv("GEMINIWEB_CHAT_LOCK_TIMEOUT", "600"))

# Gemini web URL
GEMINIWEB_URL = "https://gemini.google.com/app"

# Gemini Web model + thinking level. The values map 1:1 to the Gemini Web
# mode picker: models "3.5 Flash-Lite" (Fastest answers), "3.8 Flash"
# (All-around help), "3.1 Pro" (Advanced reasoning); thinking levels "Low"
# (Quick and efficient — extended thinking off), "Medium" (Balanced depth),
# "High" (Extra thorough).
_GEMINIWEB_LEGACY_MODES = {
    'fast': ('3.5 Flash-Lite', 'Low'),
    'medium': ('3.8 Flash', 'Low'),
    'pro': ('3.1 Pro', 'Low'),
    'fast thinking': ('3.5 Flash-Lite', 'High'),
    'medium thinking': ('3.8 Flash', 'High'),
    'pro thinking': ('3.1 Pro', 'High'),
    'thinking': ('3.8 Flash', 'High'),
}
_gm, _gt = _GEMINIWEB_LEGACY_MODES.get(
    os.getenv("GEMINIWEB_DEFAULT_MODE", "Fast").lower().strip(),
    ('3.8 Flash', 'Low'))
GEMINIWEB_MODEL = os.getenv("GEMINIWEB_MODEL", _gm)
GEMINIWEB_THINKING = os.getenv("GEMINIWEB_THINKING", _gt)
# Legacy six-mode name kept for backward compatibility of stored configs.
GEMINIWEB_DEFAULT_MODE = os.getenv("GEMINIWEB_DEFAULT_MODE", "Fast")


# ==========================================
# FLOWWEB (GOOGLE FLOW) IMAGE GENERATION
# ==========================================
# Browser-based image generation via https://flow.google.com/ (Google Flow).
# Uses the same Playwright browser profile as GeminiWeb (shared Google login).
FLOWWEB_URL = os.getenv("FLOWWEB_URL", "https://flow.google.com/")

# Timeout for waiting for a Flow image generation (seconds)
FLOWWEB_TIMEOUT = int(os.getenv("FLOWWEB_TIMEOUT", "300"))

# While OUR tile is still generating (progress %, 'Queued'), the wait extends
# up to this many seconds beyond FLOWWEB_TIMEOUT instead of giving up. Busy
# models (Nano Banana 3) queue for a long time; an early timeout used to make
# the newest-tile fallback download a sibling worker's finished image.
FLOWWEB_BUSY_WAIT_EXTEND = int(os.getenv("FLOWWEB_BUSY_WAIT_EXTEND", "240"))

# Default Flow image model. Matches the Flow model picker exactly:
# "Nano Banana 2 Lite", "Nano Banana 2.1", "Nano Banana 3".
# The automation only changes the model when the picker shows a different one.
# Per-generation overrides come from the generate dialog's Flow Model select.
FLOW_IMAGE_MODEL = os.getenv("FLOW_IMAGE_MODEL", "Nano Banana 3")

# Outputs per prompt: "x1" (default), "x2", "x3", "x4".
FLOW_IMAGE_OUTPUTS = os.getenv("FLOW_IMAGE_OUTPUTS", "x1")

# Director mode stays OFF by default; the automation never toggles the Director
# button in Flow's prompt bar.
FLOW_AGENT_MODE = os.getenv("FLOW_AGENT_MODE", "false").lower() == "true"

# How many image generations may run in parallel inside ONE Flow project.
# Flow's grid handles concurrent generations natively (that is what the x2-x4
# outputs option does). Results are attributed to their prompt via the tile
# label, so parallel prompts should be distinct.
FLOW_PROJECT_CONCURRENCY = int(os.getenv("FLOW_PROJECT_CONCURRENCY", "2"))
# ==========================================
# Web UI Configuration
# ==========================================
# Enable/disable Web UI server
WEB_UI_ENABLED = os.getenv("WEB_UI_ENABLED", "true").lower() == "true"

# Backend Configuration
# BACKEND_HOST: External hostname/IP for URLs (default: 127.0.0.1)
# BACKEND_BIND_HOST: Address to listen on (default: 0.0.0.0 for network access)
BACKEND_HOST = os.getenv("BACKEND_HOST", os.getenv("WEB_UI_HOST", "127.0.0.1")).strip('"\' ')
BACKEND_PORT = int(os.getenv("BACKEND_PORT", os.getenv("WEB_UI_PORT", "8000")).strip('"\' '))
BACKEND_BIND_HOST = os.getenv("BACKEND_BIND_HOST", "0.0.0.0" if BACKEND_HOST != "127.0.0.1" and BACKEND_HOST != "localhost" else BACKEND_HOST).strip('"\' ')

# Frontend Configuration
# FRONTEND_HOST: External hostname/IP for URLs (default: 127.0.0.1)
# FRONTEND_BIND_HOST: Address to listen on (default: 0.0.0.0 for network access)
FRONTEND_HOST = os.getenv("FRONTEND_HOST", "127.0.0.1").strip('"\' ')
FRONTEND_PORT = int(os.getenv("FRONTEND_PORT", "3000").strip('"\' '))
FRONTEND_BIND_HOST = os.getenv("FRONTEND_BIND_HOST", "0.0.0.0" if FRONTEND_HOST != "127.0.0.1" and FRONTEND_HOST != "localhost" else FRONTEND_HOST).strip('"\' ')

# Base URLs
BACKEND_URL = f"http://{BACKEND_HOST}:{BACKEND_PORT}"
FRONTEND_URL = f"http://{FRONTEND_HOST}:{FRONTEND_PORT}"

# Backward Compatibility
WEB_UI_HOST = BACKEND_HOST
WEB_UI_PORT = BACKEND_PORT

# CORS origins (comma-separated list of allowed origins for API)
# Dynamically include the configured frontend URLs and common loopbacks
_default_cors = [
    f"http://localhost:{FRONTEND_PORT}",
    f"http://127.0.0.1:{FRONTEND_PORT}",
    f"http://[::1]:{FRONTEND_PORT}",  # IPv6 loopback
    f"http://{FRONTEND_HOST}:{FRONTEND_PORT}",
    FRONTEND_URL
]
_env_cors = os.getenv("WEB_UI_CORS_ORIGINS", "").strip('"\' ')
if _env_cors:
    WEB_UI_CORS_ORIGINS = [c.strip() for c in _env_cors.split(",")]
else:
    # Use unique origins sorted
    WEB_UI_CORS_ORIGINS = sorted(list(set(_default_cors)))


# ==========================================
# AI Agent Assistant Configuration
# ==========================================
# The Web UI ships an AI Agent Assistant (left dock panel + /agent page) that
# can operate the whole pipeline through tools. The LLM used by the agent is
# configured independently from the story-generation LLM: leave
# AGENT_LLM_PROVIDER empty to follow LLM_PROVIDER.

# Provider for the agent ("gemini", "openai", "zhipu", "deepseek", "qwen",
# "kimi", "ollama", "lmstudio"); empty = follow LLM_PROVIDER.
AGENT_LLM_PROVIDER = os.getenv("AGENT_LLM_PROVIDER", "").strip() or None

# Optional model override for the agent (applied to whichever provider is
# selected); empty = the provider's configured model.
AGENT_LLM_MODEL = os.getenv("AGENT_LLM_MODEL", "").strip() or None

# Max tool-call round trips per user message (keeps runaway loops bounded).
AGENT_MAX_ITERATIONS = int(os.getenv("AGENT_MAX_ITERATIONS", "12"))

# Folder with agent SKILL.md files the agent can load at runtime.
AGENT_SKILLS_DIR = os.path.join(PROJECT_ROOT, os.getenv("AGENT_SKILLS_DIR", "agent_skills").strip().strip('/\\'))

# Runtime data (config.json, conversations) lives under output/agent/.
AGENT_DATA_DIR = os.path.join(ABS_OUTPUT_DIR, "agent")

# Gate for destructive tools (delete_project, delete_shot, delete_file, ...).
AGENT_ALLOW_DANGEROUS_TOOLS = os.getenv("AGENT_ALLOW_DANGEROUS_TOOLS", "false").lower() == "true"

# Use native shell commands for the agent's file search tool (PowerShell
# Select-String on Windows, grep on Linux/macOS) with a pure-Python fallback.
AGENT_FILE_SEARCH_USE_SHELL = os.getenv("AGENT_FILE_SEARCH_USE_SHELL", "true").lower() == "true"

# Tool results fed back to the agent are truncated to this many characters.
AGENT_MAX_TOOL_RESULT_CHARS = int(os.getenv("AGENT_MAX_TOOL_RESULT_CHARS", "32768"))

# Context-window size (tokens) used by the agent's usage meter. 0 = estimate
# from the provider's typical window (see engine._PROVIDER_CONTEXT_LIMITS).
AGENT_CONTEXT_LIMIT_TOKENS = int(os.getenv("AGENT_CONTEXT_LIMIT_TOKENS", "0"))

# How many past messages (user/assistant/tool results) are serialized into
# each agent prompt.
AGENT_HISTORY_MAX_MESSAGES = int(os.getenv("AGENT_HISTORY_MAX_MESSAGES", "40"))

# Agent vision (view_image): images are downscaled to this longest side before
# they are sent to the model, and at most this many images from the current
# turn travel with one agent prompt.
AGENT_VISION_MAX_PIXELS = int(os.getenv("AGENT_VISION_MAX_PIXELS", "1568"))
AGENT_VISION_MAX_IMAGES = int(os.getenv("AGENT_VISION_MAX_IMAGES", "4"))

# Reasoning/thinking effort per provider: defined in the THINKING LEVEL
# CONFIGURATION section below (standard levels for every provider, mapped to
# each model's real value via its thinkingLevelMap in models.json). The agent
# settings page overrides these at runtime.

# Stream LLM output to the console token-by-token as it is generated
# (all providers). Disable for quiet batch/pipeline runs.
LLM_STREAM_TO_CONSOLE = os.getenv("LLM_STREAM_TO_CONSOLE", "true").strip().lower() in ("1", "true", "yes", "on")

# Full raw LLM API request/response wire logging: every provider call records
# the final URL, redacted headers and the exact JSON body (incl. thinking
# fields) into llm_io.log and the llm_calls.jsonl entry (Logs page detail).
LOG_LLM_RAW_REQUESTS = os.getenv("LOG_LLM_RAW_REQUESTS", "true").strip().lower() in ("1", "true", "yes", "on")

# ==========================================
# THINKING LEVEL CONFIGURATION (user configurable in Settings)
# ==========================================
# The Settings dropdown offers these standard (PI canonical) levels for EVERY
# provider. The selected level is translated to each model's real value via
# its thinkingLevelMap in models.json; a null mapping (unsupported model or
# level) sends nothing. Custom values typed in the Settings text box pass
# through the map unchanged (absent key) or are dropped (null key).
THINKING_LEVELS = ["off", "minimal", "low", "medium", "high", "xhigh"]
THINKING_OPTIONS = {p: list(THINKING_LEVELS) for p in (
    "gemini", "openai", "anthropic", "zhipu", "deepseek", "qwen", "kimi",
    "ollama", "lmstudio", "strata", "chatjimmy")}

# Settings field that stores each provider's configured thinking level
THINKING_CONFIG_FIELDS = {
    "gemini": "gemini_thinking_level",
    "openai": "openai_reasoning_effort",
    "anthropic": "anthropic_thinking_level",
    "zhipu": "zhipu_reasoning_effort",
    "deepseek": "deepseek_thinking_level",
    "qwen": "qwen_thinking_level",
    "kimi": "kimi_thinking_level",
    "ollama": "ollama_thinking_level",
    "lmstudio": "lmstudio_thinking_level",
    "strata": "strata_thinking_level",
    "chatjimmy": "chatjimmy_thinking_level",
}

GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "").strip().lower() or None
OPENAI_REASONING_EFFORT = os.getenv("OPENAI_REASONING_EFFORT", "").strip().lower() or None
ANTHROPIC_THINKING_LEVEL = os.getenv("ANTHROPIC_THINKING_LEVEL", "").strip().lower() or None
ZHIPU_REASONING_EFFORT = os.getenv("ZHIPU_REASONING_EFFORT", "").strip().lower() or None
DEEPSEEK_THINKING_LEVEL = os.getenv("DEEPSEEK_THINKING_LEVEL", "").strip().lower() or None
QWEN_THINKING_LEVEL = os.getenv("QWEN_THINKING_LEVEL", "").strip().lower() or None
KIMI_THINKING_LEVEL = os.getenv("KIMI_THINKING_LEVEL", "").strip().lower() or None
OLLAMA_THINKING_LEVEL = os.getenv("OLLAMA_THINKING_LEVEL", "").strip().lower() or None
LMSTUDIO_THINKING_LEVEL = os.getenv("LMSTUDIO_THINKING_LEVEL", "").strip().lower() or None
STRATA_THINKING_LEVEL = os.getenv("STRATA_THINKING_LEVEL", "").strip().lower() or None
CHATJIMMY_THINKING_LEVEL = os.getenv("CHATJIMMY_THINKING_LEVEL", "").strip().lower() or None

# ── Named generation styles (styles.json) ───────────────────────────────────
# name/style pairs that populate the background-style dropdown in the web UI.
# The selected style text is appended to the background prompt at generation
# time; the file is re-read on every request so edits apply without a restart.
BACKGROUND_STYLES_FILE = os.path.join(PROJECT_ROOT, "styles.json")


def load_background_styles():
    """List of {name, style} dicts from styles.json (empty list on any error)."""
    try:
        with open(BACKGROUND_STYLES_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        styles = data.get('background_styles') or []
        return [s for s in styles
                if isinstance(s, dict) and s.get('name') and s.get('style')]
    except FileNotFoundError:
        return []
    except Exception:
        return []
