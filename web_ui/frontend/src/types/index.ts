/**
 * Type definitions for AI Video Factory Web UI
 */

export enum ProjectType {
  Documentary = 1,
  ThenVsNow = 2,
  Movie = 3,
  AsmrGlassCutting = 4
}

/** Visual input strategy for shot videos (project-level). */
export type VideoGenerationType = "t2v" | "i2v" | "r2v";

/** Prompt mode for r2v projects: MiniMax H3 full-reference format flavor. */
export type R2vMode = "standard" | "singularity";

export interface MovieMetadata {
  year?: number;
  cast: string[];
  director?: string;
  genre?: string;
}

export interface YouTubeMetadata {
  title_options: string[];
  seo_keywords: string[];
  chapters: Array<{ timestamp: string; title: string }>;
  description_preview?: string;
}

/** Alternate reference sheet for a character (outfit, weapon state). A
 *  variant whose `scenes` list contains a shot's scene replaces the base
 *  sheet there; `shot.character_variants` overrides per shot. */
export interface CharacterVariant {
  name: string;
  image_prompt?: string;
  reference_image_path?: string;
  /** scene_id labels ('1', '2', ... for new projects; legacy numbers) */
  scenes?: (number | string)[];
}

export interface Character {
  name: string;
  scene_id?: number | string;
  then_prompt?: string;
  now_prompt?: string;
  meeting_prompt?: string;
  departure_prompt?: string;
  then_reference_image_path?: string;
  now_reference_image_path?: string;
  then_age?: number;
  now_age?: number;
  // Non ThenVsNow fields
  image_prompt?: string;
  character_reference_image_path?: string;
  voice_type?: string;
  personality?: string;
  attire?: string;
  variants?: CharacterVariant[];
}

/** Recurring prop that gets a product reference sheet (r2v projects) */
export interface Prop {
  name: string;
  description?: string;
  image_prompt?: string;
  reference_image_path?: string;
}

export interface ProjectStep {
  story: boolean;
  scene_graph: boolean;
  shots: boolean;
  images: boolean;
  videos: boolean;
  narration: boolean;
}

export interface ProjectStats {
  total_shots: number;
  images_generated: number;
  videos_rendered: number;
  narration_generated: boolean;
}

/** Last failure message per pipeline step, keyed by step name (e.g. 'story') */
export type ProjectErrors = Record<string, string>;

export interface Project {
  project_id: string;
  timestamp: string;
  idea: string;
  story_director?: string;
  shots_director?: string;
  prompt_mode?: "video" | "motion";
  started_at: string;
  completed: boolean;
  completed_at?: string;
  steps: ProjectStep;
  stats: ProjectStats;
  errors?: ProjectErrors;
  thumbnail_url?: string;
  thumbnail_url_9_16?: string;
  thumbnail_url_21_8?: string;
  poster_thumbnail_url?: string;
  poster_thumbnail_url_9_16?: string;
  poster_thumbnail_url_21_8?: string;
  aspect_ratio?: string;
  video_generation_type?: VideoGenerationType;
  r2v_mode?: R2vMode;
  total_duration?: number;
  max_shot_duration?: number;
  project_type?: ProjectType; // from project metadata
  story?: Story;
  shots?: Shot[];
}

export interface ProjectListItem {
  project_id: string;
  timestamp: string;
  idea: string;
  started_at: string;
  completed: boolean;
  total_shots: number;
  images_generated: number;
  videos_rendered: number;
  thumbnail_url?: string;
  thumbnail_url_9_16?: string;
  thumbnail_url_21_8?: string;
  poster_thumbnail_url?: string;
  poster_thumbnail_url_9_16?: string;
  poster_thumbnail_url_21_8?: string;
  aspect_ratio?: string;
  project_type?: ProjectType; // from project metadata (story.json only carries it for ThenVsNow/ASMR)
  story?: Story;
}

export interface Story {
  title: string;
  description?: string;
  tags?: string[];
  thumbnail_prompt_16_9?: string;
  thumbnail_prompt_9_16?: string;
  thumbnail_prompt_21_8?: string;
  poster_thumbnail_prompt_16_9?: string;
  poster_thumbnail_prompt_9_16?: string;
  poster_thumbnail_prompt_21_8?: string;
  style: string;
  master_script?: string;
  total_duration?: number;
  scenes?: Scene[];  // Optional for ASMR and ThenVsNow projects
  shots?: Shot[];     // Direct shots for ASMR and ThenVsNow projects
  expanded_objects?: string[];  // For ASMR projects
  user_input?: string;  // For ASMR projects
  aspect_ratio?: string;  // For ASMR projects
  project_type: ProjectType;
  characters?: Character[];
  props?: Prop[];
  youtube_metadata?: YouTubeMetadata;
  movie_metadata?: MovieMetadata;
}

/** One scripted line of a scene's dialogue, spoken on screen by its speaker. */
export interface DialogueLine {
  speaker: string;
  line: string;
  delivery?: string;
}

export interface Scene {
  /** scene_id label from story.json ('1', '2', ... for new projects; legacy numbers) */
  scene_id?: number | string;
  scene_name?: string;
  location: string;
  characters: string;
  action: string;
  emotion: string;
  narration: string;
  /** Scripted lines in playing order; shot planning speaks every one of them. */
  dialogue?: DialogueLine[];
  scene_duration?: number;
  narration_path?: string;
  narration_paths?: string[];
  music_prompt?: string;
  music_path?: string;
  music_paths?: string[];
  music_generated?: boolean;
  // Sticky generation seeds (ComfyUI TTS/music): random on first generation,
  // then reused.
  narration_seed?: number | null;
  music_seed?: number | null;
  set_prompt?: string;
  scene_image_path?: string;
  background_image_path?: string;
  background_generated?: boolean;
  background_is_generated?: boolean;
}

export interface Shot {
  id?: string;
  index: number;
  duration?: number | null;
  video_duration?: number | null;
  meeting_video_duration?: number | null;
  departure_video_duration?: number | null;
  image_prompt: string;
  motion_prompt: string;
  video_prompt?: string | null;
  prompt_type?: "motion" | "video" | null;
  camera: string;
  narration: string;
  batch_number: number;
  image_generated: boolean;
  image_path: string | null;
  image_paths: string[];
  video_rendered: boolean;
  video_path: string | null;
  video_paths?: string[];
  scene_id?: number | string | null;
  character_name?: string;
  characters?: string[] | null;
  props?: string[] | null;
  scene_name?: string;
  order_in_scene?: number;
  // Manual character-sheet variant override: {character display name: variant name}.
  // Wins over the variant's scene list; absent/unknown names use the base sheet.
  character_variants?: Record<string, string> | null;
  // User settings (project shots_settings.json — never LLM-generated, merged
  // onto the shot by the backend). Only present when stored, i.e. non-default.
  shotbookmark?: boolean;
  // FLFI2V mode fields
  is_flfi2v?: boolean;
  character_id?: string;
  then_image_prompt?: string;
  then_image_path?: string;
  then_image_generated?: boolean;
  now_image_prompt?: string;
  now_image_path?: string;
  now_image_generated?: boolean;
  meeting_video_prompt?: string;
  meeting_video_path?: string;
  meeting_video_rendered?: boolean;
  departure_video_prompt?: string;
  departure_video_path?: string;
  departure_video_rendered?: boolean;
  // Sound FX fields
  soundfx_path?: string;
  soundfx_generated?: boolean;
  soundfx_prompt?: string;
  // Music fields
  music_prompt?: string;
  music_path?: string;
  music_generated?: boolean;
  // Sticky generation seeds (ComfyUI): random on first generation, then
  // reused; a dialog-level seed overrides both.
  image_seed?: number | null;
  video_seed?: number | null;
  soundfx_seed?: number | null;
  music_seed?: number | null;
  // Asset references (asset library feature) — ordered, first = primary.
  // Shapes: "i/{id}" (library), "{library}/i/{id}" (non-default library),
  // "p/{project_id}/{media_dir}/{filename}" (other projects' media).
  reference_asset_ids?: string[] | null;
}
export interface CreateProjectRequest {
  idea: string;
  project_id?: string;
  project_type: ProjectType;
  story_director?: string;
  shots_director?: string;
  prompt_mode?: "video" | "motion";
  total_duration?: number;
  max_shot_duration?: number;
  prompts_file?: string;
  aspect_ratio?: "16:9" | "9:16" | "21:8";
  video_generation_type?: VideoGenerationType;
  r2v_mode?: R2vMode;
}

export interface UpdateProjectRequest {
  idea?: string;
  completed?: boolean;
  story_director?: string;
  shots_director?: string;
  prompt_mode?: "video" | "motion";
  aspect_ratio?: "16:9" | "9:16" | "21:8";
  video_generation_type?: VideoGenerationType;
  r2v_mode?: R2vMode;
  max_shot_duration?: number;
}

export interface GlobalConfig {
  llm_provider: string;
  image_generation_mode: string;
  video_generation_mode: string;
  video_workflow: string;
  default_story_director: string;
  default_shots_director: string;
  comfy_url: string;
  target_video_length?: number;
  default_max_shots?: number;
  image_workflow?: string;
  available_video_workflows?: string[];
  available_image_workflows?: string[];
  available_soundfx_workflows?: string[];
  available_music_workflows?: string[];
  available_tts_workflows?: string[];
  music_generation_mode?: string;
  playwright_browser?: string;
  gemini_watermark_tool_image?: string;
  gemini_watermark_tool_video?: string;
  watermark_removal_method?: string;
  geminiweb_default_mode?: string;
  geminiweb_model?: string;
  geminiweb_thinking?: string;
  flow_image_model?: string;
  flow_image_outputs?: string;
  // Full env-backed configuration (see backend _CONFIG_FIELDS registry)
  gemini_model?: string;
  gemini_base_url?: string;
  openai_model?: string;
  openai_base_url?: string;
  qwen_model?: string;
  qwen_base_url?: string;
  kimi_model?: string;
  kimi_base_url?: string;
  zhipu_model?: string;
  zhipu_base_url?: string;
  deepseek_model?: string;
  deepseek_base_url?: string;
  ollama_base_url?: string;
  ollama_model?: string;
  lmstudio_base_url?: string;
  lmstudio_model?: string;
  strata_base_url?: string;
  strata_model?: string;
  chatjimmy_base_url?: string;
  chatjimmy_model?: string;
  chatjimmy_system_prompt?: string;
  chatjimmy_top_k?: number;
  llm_max_tokens?: number;
  shot_generation_batch_size?: number;
  max_parallel_batch_threads?: number;
  // Per-provider generation tuning overrides (empty = inherit the global value above)
  gemini_max_tokens?: string;
  gemini_shot_batch_size?: string;
  gemini_parallel_batch_threads?: string;
  openai_max_tokens?: string;
  openai_shot_batch_size?: string;
  openai_parallel_batch_threads?: string;
  zhipu_max_tokens?: string;
  zhipu_shot_batch_size?: string;
  zhipu_parallel_batch_threads?: string;
  qwen_max_tokens?: string;
  qwen_shot_batch_size?: string;
  qwen_parallel_batch_threads?: string;
  kimi_max_tokens?: string;
  kimi_shot_batch_size?: string;
  kimi_parallel_batch_threads?: string;
  deepseek_max_tokens?: string;
  deepseek_shot_batch_size?: string;
  deepseek_parallel_batch_threads?: string;
  ollama_max_tokens?: string;
  ollama_shot_batch_size?: string;
  ollama_parallel_batch_threads?: string;
  lmstudio_max_tokens?: string;
  lmstudio_shot_batch_size?: string;
  lmstudio_parallel_batch_threads?: string;
  strata_max_tokens?: string;
  strata_shot_batch_size?: string;
  strata_parallel_batch_threads?: string;
  chatjimmy_max_tokens?: string;
  chatjimmy_shot_batch_size?: string;
  chatjimmy_parallel_batch_threads?: string;
  // Thinking / reasoning effort per provider (custom values pass through)
  zhipu_reasoning_effort?: string;
  openai_reasoning_effort?: string;
  gemini_thinking_level?: string;
  deepseek_thinking_level?: string;
  qwen_thinking_level?: string;
  kimi_thinking_level?: string;
  ollama_thinking_level?: string;
  lmstudio_thinking_level?: string;
  strata_thinking_level?: string;
  chatjimmy_thinking_level?: string;
  thinking_options?: Record<string, string[]>;
  thinking_config_fields?: Record<string, string>;
  thinking_level_maps?: Record<string, Record<string, Record<string, string | null>>>;
  models_registry?: Record<string, string[]>;
  soundfx_workflow?: string;
  prompt_mode?: string;
  comfy_output_dir?: string;
  comfy_input_dir?: string;
  image_aspect_ratio?: string;
  image_resolution?: string;
  video_aspect_ratio?: string;
  video_resolution?: string;
  default_shot_length?: number;
  generate_narration?: boolean;
  tts_method?: string;
  tts_workflow?: string;
  tts_voice?: string;
  elevenlabs_model?: string;
  elevenlabs_stability?: number;
  elevenlabs_similarity?: number;
  concurrent_comfyui_limit?: number;
  concurrent_gemini_limit?: number;
  concurrent_geminiweb_limit?: number;
  concurrent_default_limit?: number;
  concurrent_generation_limit?: number;
  flow_project_concurrency?: number;
  video_render_timeout?: number;
  image_generation_max_retries?: number;
  image_generation_retry_delay?: number;
  continue_on_partial_image_failure?: boolean;
  geminiweb_timeout?: number;
  geminiweb_chat_lock_timeout?: number;
  geminiweb_chrome_profile?: string;
  flowweb_url?: string;
  flowweb_timeout?: number;
  output_dir?: string;
  asset_library_dirs?: string;
  web_ui_enabled?: boolean;
  backend_host?: string;
  backend_port?: number;
  backend_bind_host?: string;
  frontend_host?: string;
  frontend_port?: number;
  frontend_bind_host?: string;
  web_ui_cors_origins?: string;
  // Write-only secrets are exposed as "<field>_set" flags
  gemini_api_key_set?: boolean;
  openai_api_key_set?: boolean;
  anthropic_api_key_set?: boolean;
  zhipu_api_key_set?: boolean;
  qwen_api_key_set?: boolean;
  kimi_api_key_set?: boolean;
  deepseek_api_key_set?: boolean;
  elevenlabs_api_key_set?: boolean;
}

/** One workflow's Steps info from GET /api/config/workflow-steps */
export interface WorkflowStepsEntry {
  /** Value baked into the workflow JSON's steps node */
  default: number;
  /** Saved per-workflow override, or null when the workflow default runs */
  saved: number | null;
}

/** category (video/image/music/soundfx/tts) -> workflow key -> steps entry */
export type WorkflowStepsMap = Record<string, Record<string, WorkflowStepsEntry>>;

export interface UpdateGlobalConfigRequest {
  llm_provider?: string;
  image_generation_mode?: string;
  video_generation_mode?: string;
  video_workflow?: string;
  image_workflow?: string;
  soundfx_workflow?: string;
  comfy_url?: string;
  target_video_length?: number;
  gemini_api_key?: string;
  openai_api_key?: string;
  deepseek_api_key?: string;
  elevenlabs_api_key?: string;
  playwright_browser?: string;
  gemini_watermark_tool_image?: string;
  gemini_watermark_tool_video?: string;
  watermark_removal_method?: string;
  geminiweb_default_mode?: string;
  geminiweb_model?: string;
  geminiweb_thinking?: string;
  flow_image_model?: string;
  flow_image_outputs?: string;
  gemini_model?: string;
  gemini_base_url?: string;
  openai_model?: string;
  openai_base_url?: string;
  qwen_api_key?: string;
  qwen_model?: string;
  qwen_base_url?: string;
  kimi_api_key?: string;
  kimi_model?: string;
  kimi_base_url?: string;
  zhipu_api_key?: string;
  zhipu_model?: string;
  zhipu_base_url?: string;
  deepseek_model?: string;
  deepseek_base_url?: string;
  ollama_base_url?: string;
  ollama_model?: string;
  lmstudio_base_url?: string;
  lmstudio_model?: string;
  strata_base_url?: string;
  strata_model?: string;
  chatjimmy_base_url?: string;
  chatjimmy_model?: string;
  chatjimmy_system_prompt?: string;
  chatjimmy_top_k?: number;
  llm_max_tokens?: number;
  shot_generation_batch_size?: number;
  max_parallel_batch_threads?: number;
  // Per-provider generation tuning overrides (empty = inherit the global value above)
  gemini_max_tokens?: string;
  gemini_shot_batch_size?: string;
  gemini_parallel_batch_threads?: string;
  openai_max_tokens?: string;
  openai_shot_batch_size?: string;
  openai_parallel_batch_threads?: string;
  zhipu_max_tokens?: string;
  zhipu_shot_batch_size?: string;
  zhipu_parallel_batch_threads?: string;
  qwen_max_tokens?: string;
  qwen_shot_batch_size?: string;
  qwen_parallel_batch_threads?: string;
  kimi_max_tokens?: string;
  kimi_shot_batch_size?: string;
  kimi_parallel_batch_threads?: string;
  deepseek_max_tokens?: string;
  deepseek_shot_batch_size?: string;
  deepseek_parallel_batch_threads?: string;
  ollama_max_tokens?: string;
  ollama_shot_batch_size?: string;
  ollama_parallel_batch_threads?: string;
  lmstudio_max_tokens?: string;
  lmstudio_shot_batch_size?: string;
  lmstudio_parallel_batch_threads?: string;
  strata_max_tokens?: string;
  strata_shot_batch_size?: string;
  strata_parallel_batch_threads?: string;
  chatjimmy_max_tokens?: string;
  chatjimmy_shot_batch_size?: string;
  chatjimmy_parallel_batch_threads?: string;
  // Thinking / reasoning effort per provider (custom values pass through)
  zhipu_reasoning_effort?: string;
  openai_reasoning_effort?: string;
  gemini_thinking_level?: string;
  deepseek_thinking_level?: string;
  qwen_thinking_level?: string;
  kimi_thinking_level?: string;
  ollama_thinking_level?: string;
  lmstudio_thinking_level?: string;
  strata_thinking_level?: string;
  chatjimmy_thinking_level?: string;
  thinking_options?: Record<string, string[]>;
  thinking_config_fields?: Record<string, string>;
  thinking_level_maps?: Record<string, Record<string, Record<string, string | null>>>;
  models_registry?: Record<string, string[]>;
  prompt_mode?: string;
  comfy_output_dir?: string;
  comfy_input_dir?: string;
  image_aspect_ratio?: string;
  image_resolution?: string;
  video_aspect_ratio?: string;
  video_resolution?: string;
  default_shot_length?: number;
  generate_narration?: boolean;
  tts_method?: string;
  tts_workflow?: string;
  tts_voice?: string;
  elevenlabs_model?: string;
  elevenlabs_stability?: number;
  elevenlabs_similarity?: number;
  concurrent_comfyui_limit?: number;
  concurrent_gemini_limit?: number;
  concurrent_geminiweb_limit?: number;
  concurrent_default_limit?: number;
  concurrent_generation_limit?: number;
  flow_project_concurrency?: number;
  video_render_timeout?: number;
  image_generation_max_retries?: number;
  image_generation_retry_delay?: number;
  continue_on_partial_image_failure?: boolean;
  geminiweb_timeout?: number;
  geminiweb_chat_lock_timeout?: number;
  geminiweb_chrome_profile?: string;
  flowweb_url?: string;
  flowweb_timeout?: number;
  output_dir?: string;
  asset_library_dirs?: string;
  web_ui_enabled?: boolean;
  backend_host?: string;
  backend_port?: number;
  backend_bind_host?: string;
  frontend_host?: string;
  frontend_port?: number;
  frontend_bind_host?: string;
  web_ui_cors_origins?: string;
}

export interface UpdateStoryRequest {
  story: Story;
}

export interface UpdateShotRequest {
  duration?: number | null;
  image_prompt?: string;
  motion_prompt?: string;
  video_prompt?: string;
  prompt_type?: "motion" | "video" | null;
  camera?: string;
  narration?: string;
  scene_id?: number | string | null;
  /** Manual character-sheet variant override: {character name: variant name}. Empty object clears overrides. */
  character_variants?: Record<string, string> | null;
  // FLFI2V fields
  then_image_prompt?: string;
  now_image_prompt?: string;
  meeting_video_prompt?: string;
  departure_video_prompt?: string;
  soundfx_prompt?: string;
  music_prompt?: string;
}

// User-defined shot settings (shots_settings.json) — only supplied fields change
export interface UpdateShotSettingsRequest {
  shotbookmark?: boolean;
}

export interface ProgressEvent {
  type: 'progress' | 'shot_completed' | 'generation_complete' | 'error';
  step?: string;
  current?: number;
  total?: number;
  shot_index?: number;
  image_path?: string;
  video_path?: string;
  message?: string;
  duration_seconds?: number;
}

export interface GenerationStatus {
  is_running: boolean;
  current_step: string;
  progress: number;
  total: number;
  eta?: number;
}

export interface Director {
  id: string;
  name: string;
  type: string;
}

export interface DirectorsByType {
  story: Director[];
  shots: Director[];
  narration: Director[];
}

// Directors editor: hierarchical tree of director files
export interface DirectorFileRef {
  id: string;        // e.g. "documentary/default" or "documentary/_base/base_standard"
  name: string;      // file name without .md
  is_base: boolean;  // base/component file (included by directors, not runnable itself)
  group?: string;    // subdir group, e.g. "_base" | "_contexts" | "_styles" | "base"
}

export interface DirectorCategory {
  id: string;        // e.g. "documentary", "_root" (flat files), "base"
  name: string;
  is_base: boolean;  // whole category is a base/component collection
  directors: DirectorFileRef[];
  base_files: DirectorFileRef[];
}

export type DirectorTree = {
  story: DirectorCategory[];
  shots: DirectorCategory[];
};

// Directors editor: preview segments (raw file split around resolved {{include:...}} directives)
export interface DirectorTextSegment {
  type: "text";
  content: string;
}

export interface DirectorIncludeSegment {
  type: "include";
  name: string;        // include name as written, e.g. "_base/base_standard"
  path: string | null; // resolved directors-relative path without .md; null when not found
  found: boolean;
  circular: boolean;
  children: DirectorSegment[];
}

export type DirectorSegment = DirectorTextSegment | DirectorIncludeSegment;

export interface DirectorPreview {
  content: string;   // raw file content (with include directives)
  expanded: string;  // fully include-expanded prompt as sent to the LLM
  segments: DirectorSegment[];
}

// Queue types
export enum GenerationType {
  IMAGE = "image",
  VIDEO = "video",
  THEN_IMAGE = "then_image",
  NOW_IMAGE = "now_image",
  MEETING_VIDEO = "meeting_video",
  DEPARTURE_VIDEO = "departure_video",
  NARRATION = "narration",
  BACKGROUND = "background",
  SOUNDFX = "soundfx",
  MUSIC = "music",
  ASSET_IMAGE = "asset_image",
  ASSET_VIDEO = "asset_video"
}

export enum QueueItemStatus {
  QUEUED = "queued",
  ACTIVE = "active",
  COMPLETED = "completed",
  CANCELLED = "cancelled",
  PAUSED = "paused",
  FAILED = "failed"
}

export interface QueueItem {
  item_id: string;
  project_id: string;
  shot_index?: number;
  scene_id?: number | string;
  generation_type: GenerationType;
  status: QueueItemStatus;
  progress: number;
  priority: number;
  created_at: string;
  started_at?: string;
  completed_at?: string;
  error_message?: string;
  is_flfi2v: boolean;
  character_name?: string;
  project_title?: string;
  scene_name?: string;
  shot_id?: string;
  // Asset-library generations
  output_path?: string;
  asset_gen_id?: string;
  asset_folder?: string;
  // ComfyUI server the item was routed to (null for other engines)
  comfyui_server_id?: string | null;
}

// ==========================================
// ComfyUI Servers
// ==========================================

/** Kinds of generation a ComfyUI server may be routed ("all" = everything) */
export type ComfyUIAssetType = 'all' | 'image' | 'video' | 'audio' | 'background' | 'music';

export interface ComfyUIServer {
  id: string;
  name: string;
  url: string;
  enabled: boolean;
  /** Concurrent requests this server accepts */
  max_concurrent: number;
  asset_types: ComfyUIAssetType[];
  /** "" = auto-detect */
  output_dir: string;
  /** "" = auto-detect; inputs are uploaded over HTTP when the folder is not on this machine */
  input_dir: string;
  /** The .env-backed server (COMFY_URL): editable, but not deletable */
  is_default: boolean;
}

export interface ComfyUIAssetTypeInfo {
  value: ComfyUIAssetType;
  label: string;
  description: string;
}

export interface ComfyUIServersResponse {
  servers: ComfyUIServer[];
  default_server_id: string;
  asset_types: ComfyUIAssetTypeInfo[];
}

export interface ComfyUIServerGpu {
  name: string | null;
  vram_total: number | null; // bytes
  vram_free: number | null; // bytes
}

/** Result of probing one server (live health / connection test) */
export interface ComfyUIServerProbe {
  online: boolean;
  error: string | null;
  comfyui_version: string | null;
  gpus: ComfyUIServerGpu[];
  queue_running: number;
  queue_pending: number;
}

export interface ComfyUIServerStatus extends ComfyUIServer, ComfyUIServerProbe {
  /** Items this app is currently running on the server */
  active: number;
  capacity: number;
}

/** Partial update — only the keys present are applied */
export type ComfyUIServerFields = Partial<
  Pick<ComfyUIServer, 'name' | 'url' | 'output_dir' | 'input_dir' | 'enabled' | 'max_concurrent' | 'asset_types'>
>;

export interface QueueEtaBreakdown {
  category: string; // image | video | narration | soundfx | music | other
  count: number;
  avg_seconds: number;
  estimated_seconds: number;
  samples: number;
}

export interface QueueEta {
  estimated_seconds: number;
  has_history: boolean;
  unestimated: number;
  breakdown: QueueEtaBreakdown[];
}

export interface QueueStatistics {
  total: number;
  queued: number;
  active: number;
  completed: number;
  cancelled: number;
  failed: number;
  paused: number;
  images: number;
  videos: number;
  flfi2v: number;
  narrations: number;
  backgrounds: number;
  total_projects: number;
  eta?: QueueEta | null;
  /** Why ComfyUI items are not starting (null when they flow) */
  comfyui_wait?: ComfyuiWaitInfo | null;
}

export interface ComfyuiWaitInfo {
  count: number;
  reason: string;
}

export type ViewMode = 'flat' | 'grouped';

// ==========================================
// Asset Library
// ==========================================

export type AssetType = 'image' | 'video' | 'audio' | 'music' | 'text';

// One library root folder (multiple folders supported via ASSET_LIBRARY_DIRS)
export interface AssetLibraryInfo {
  slug: string;
  name: string;
  path: string;
  is_default: boolean;
  exists: boolean;
}

// A single asset — the filename "{id}-{Title}.{ext}" is the metadata
export interface AssetEntry {
  ref: string; // "i/9f3ab21c" — stable id + type letter
  library?: string | null;
  id: string;
  title: string;
  type: AssetType;
  letter: string; // i | v | a | m | g
  cat: string; // "i/Characters/City"
  category: string; // "Images/Characters/City" (display form)
  filename: string;
  ext: string;
  url: string;
  thumb_url?: string | null;
  size_bytes: number;
  modified_at?: string | null;
  media?: { width?: number; height?: number; duration_sec?: number } | null;
}

export interface AssetTreeNode {
  name: string;
  letter: string;
  path: string; // "i/Characters/City"
  count: number;
  children: AssetTreeNode[];
}

export interface AssetUploadResult {
  saved: AssetEntry[];
  skipped: { filename: string; reason: string }[];
  rerouted: { filename: string; to: string }[];
}

// Full text of a Guides (text-type) asset
export interface AssetTextContent {
  ref: string;
  id: string;
  title: string;
  filename: string;
  ext: string;
  content: string;
}

// One generation run into the library (image / video / sound)
export interface AssetGenerationStatus {
  id: string;
  kind: 'image' | 'video' | 'audio';
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
  progress: number;
  message?: string | null;
  prompt: string;
  cat: string;
  folder?: string | null; // Flow/GeminiWeb project name, e.g. "Assets Images Characters City"
  title?: string | null;
  library?: string | null;
  mode?: string | null;
  workflow?: string | null;
  aspect_ratio?: string | null;
  seed?: number | null;
  duration?: number | null;
  image_ref?: string | null;
  video_ref?: string | null;
  reference_refs: string[];
  queue_item_id?: string | null; // shared QueueService item for image/video runs
  ref?: string | null; // asset ref once completed
  url?: string | null;
  thumb_url?: string | null;
  error?: string | null;
  created_at?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
}

export interface GenerateAssetRequest {
  kind: 'image' | 'video' | 'audio';
  prompt: string;
  cat?: string;
  title?: string;
  library?: string;
  mode?: string; // image: comfyui | gemini | geminiweb | flow
  workflow?: string;
  aspect_ratio?: string;
  seed?: number;
  duration?: number;
  image_ref?: string;
  video_ref?: string;
  reference_refs?: string[];
  gemini_model?: string; // geminiweb: exact model picker value
  gemini_thinking?: string; // geminiweb: thinking level
  flow_model?: string; // flow: exact model picker value (e.g. "Nano Banana 3")
}

export interface GenerateWorkflowOption {
  key: string;
  description: string;
}

export interface GenerateOptions {
  image_workflows: GenerateWorkflowOption[];
  video_workflows: GenerateWorkflowOption[];
  soundfx_workflows: GenerateWorkflowOption[];
  video_mode: string;
  aspect_ratios: string[];
}

// A reference resolved to a concrete file — from the asset library
// (kind='library') or another project's media (kind='project').
export interface ResolvedAssetRef {
  ref: string;
  kind: 'library' | 'project';
  title: string;
  type: AssetType;
  letter?: string | null;
  url: string;
  thumb_url?: string | null;
  source?: string | null;
  exists: boolean;
  size_bytes?: number;
  modified_at?: string | null;
  added_at?: string | null;
  media?: { width?: number; height?: number; duration_sec?: number } | null;
}

export interface ProjectCharacterSheet {
  ref: string;
  title: string;
  character_name: string;
  variant: 'character' | 'then' | 'now';
  project_id: string;
  project_title: string;
  type: 'image';
  url: string;
  thumb_url?: string | null;
  size_bytes?: number;
  modified_at?: string | null;
}

// ===== LLM call logs (Logs page) =====

export interface LLMLogEntrySummary {
  id: string;
  timestamp: string;
  provider: string;
  model: string;
  status: 'success' | 'error';
  elapsed_sec: number;
  prompt_chars: number;
  output_chars: number;
  prompt_preview: string;
  response_format?: string | null;
  error?: string | null;
}

export interface LLMLogEntryDetail extends LLMLogEntrySummary {
  prompt: string;
  output?: string | null;
  error?: string | null;
  thread?: string | null;
  raw_request?: Record<string, unknown> | null;
  raw_response?: Record<string, unknown> | null;
}

export interface LLMLogListResponse {
  entries: LLMLogEntrySummary[];
  total: number;
  returned: number;
}
