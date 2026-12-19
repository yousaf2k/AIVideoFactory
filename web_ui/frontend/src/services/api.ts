/**
 * API client for AI Video Factory
 */
import axios, { AxiosInstance } from 'axios';
import type {
  Project,
  ProjectListItem,
  CreateProjectRequest,
  UpdateProjectRequest,
  Story,
  UpdateStoryRequest,
  Shot,
  UpdateShotRequest,
  UpdateShotSettingsRequest,
  DirectorsByType,
  DirectorTree,
  DirectorPreview,
  GlobalConfig,
  UpdateGlobalConfigRequest,
  WorkflowStepsEntry,
  WorkflowStepsMap,
  AssetLibraryInfo,
  AssetTreeNode,
  AssetEntry,
  AssetUploadResult,
  ResolvedAssetRef,
  ProjectCharacterSheet,
  AssetTextContent,
  AssetGenerationStatus,
  GenerateAssetRequest,
  GenerateOptions,
  ComfyUIServersResponse,
  ComfyUIServer,
  ComfyUIServerStatus,
  ComfyUIServerFields,
  ComfyUIServerProbe,
  LLMLogListResponse,
  LLMLogEntryDetail,
} from '@/types';
import type {
  AgentConfigResponse,
  AgentChatResponse,
  AgentConversationDetail,
  AgentConversationSummary,
  AgentSkill,
  AgentStatusConfig,
  AgentTestResult,
  McpServerConfig,
  McpToolDescriptor,
} from '@/types/agent';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';

/**
 * Extract a human-readable message from an axios/API error, preferring the
 * backend's `detail` field (e.g. "Failed to regenerate story: HTTP 400 ...").
 */
export function getApiErrorMessage(error: unknown, fallback = 'Request failed'): string {
  const err = error as { response?: { data?: { detail?: unknown } }; message?: string };
  const detail = err?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (err?.message) return err.message;
  return fallback;
}

class ApiClient {
  private client: AxiosInstance;

  constructor() {
    this.client = axios.create({
      baseURL: API_BASE_URL,
      headers: {
        'Content-Type': 'application/json',
      },
    });

    // Add response interceptor for error handling
    this.client.interceptors.response.use(
      (response) => response,
      (error) => {
        console.error('API Error:', error.response?.data || error.message);
        return Promise.reject(error);
      }
    );
  }

  // Projects
  async listProjects(): Promise<ProjectListItem[]> {
    const response = await this.client.get<ProjectListItem[]>('/api/projects');
    return response.data;
  }

  async createProject(request: CreateProjectRequest): Promise<Project> {
    const response = await this.client.post<Project>('/api/projects', request);
    return response.data;
  }

  async getProject(projectId: string): Promise<Project> {
    const response = await this.client.get<Project>(`/api/projects/${projectId}`);
    return response.data;
  }

  async updateProject(projectId: string, request: UpdateProjectRequest): Promise<Project> {
    const response = await this.client.put<Project>(`/api/projects/${projectId}`, request);
    return response.data;
  }

  async deleteProject(projectId: string): Promise<void> {
    await this.client.delete(`/api/projects/${projectId}`);
  }

  async duplicateProject(projectId: string, newProjectId?: string): Promise<Project> {
    const response = await this.client.post<Project>(
      `/api/projects/${projectId}/duplicate`,
      newProjectId ? { new_project_id: newProjectId } : {}
    );
    return response.data;
  }

  async generateThumbnail(
    projectId: string,
    aspectRatio: string = '16:9',
    force: boolean = false,
    imageMode?: string,
    imageWorkflow?: string,
    seed?: number,
    isPoster?: boolean,
    flowModel?: string
  ): Promise<string> {
    const response = await this.client.post<{ status: string, thumbnail_url: string }>(
      `/api/projects/${projectId}/thumbnail`,
      {
        aspect_ratio: aspectRatio,
        force,
        image_mode: imageMode,
        image_workflow: imageWorkflow,
        seed,
        is_poster: isPoster || false,
        flow_model: flowModel || undefined
      }
    );
    return response.data.thumbnail_url;
  }

  async uploadThumbnail(
    projectId: string,
    file: File,
    aspectRatio: string = '16:9',
    isPoster: boolean = false
  ): Promise<string> {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('aspect_ratio', aspectRatio);
    formData.append('is_poster', isPoster ? 'true' : 'false');
    
    const response = await this.client.post<{ status: string, thumbnail_url: string }>(
      `/api/projects/${projectId}/thumbnail/upload`,
      formData,
      {
        headers: { 'Content-Type': 'multipart/form-data' }
      }
    );
    return response.data.thumbnail_url;
  }

  // Story
  async getStory(projectId: string): Promise<Story> {
    const project = await this.getProject(projectId);
    if (!project.story) {
      throw new Error('Story not found');
    }
    return project.story;
  }

  async updateStory(projectId: string, request: UpdateStoryRequest): Promise<Story> {
    const response = await this.client.put<Story>(`/api/projects/${projectId}/story`, request);
    return response.data;
  }

  async generateStory(projectId: string, director: string = 'default'): Promise<Story> {
    const response = await this.client.post<Story>(`/api/projects/${projectId}/story/generate`, {
      director,
    });
    return response.data;
  }

  // Shots
  async getShots(projectId: string): Promise<Shot[]> {
    const project = await this.getProject(projectId);
    return project.shots || [];
  }

  async updateShots(projectId: string, shots: Shot[]): Promise<Shot[]> {
    const response = await this.client.put<Shot[]>(`/api/projects/${projectId}/shots`, {
      shots,
    });
    return response.data;
  }

  async updateShot(projectId: string, shotIdOrIndex: string | number, request: UpdateShotRequest): Promise<Shot> {
    const response = await this.client.put<Shot>(
      `/api/projects/${projectId}/shots/${shotIdOrIndex}`,
      request
    );
    return response.data;
  }

  // User-defined shot settings (shots_settings.json — bookmark etc.); only the supplied fields change
  async updateShotSettings(
    projectId: string,
    shotIdOrIndex: string | number,
    request: UpdateShotSettingsRequest
  ): Promise<{ status: string; settings: Partial<Shot> }> {
    const response = await this.client.put(
      `/api/projects/${projectId}/shots/${shotIdOrIndex}/settings`,
      request
    );
    return response.data;
  }

  async generateCharacterReferenceImage(
    projectId: string,
    characterIndex: number,
    request: {
      variant: string;
      variant_name?: string;
      prompt_override?: string;
      template?: string;
      template_values?: Record<string, string>;
      image_mode?: string;
      image_workflow?: string;
      seed?: number;
      gemini_mode?: string;
      gemini_model?: string;
      gemini_thinking?: string;
      background_style?: string;
      flow_model?: string;
    }
  ): Promise<any> {
    const response = await this.client.post(
      `/api/projects/${projectId}/story/characters/${characterIndex}/generate-reference`,
      request
    );
    return response.data;
  }

  /** System sheet prompt templates (committed templates/ folder) */
  async getSheetTemplates(kind: string): Promise<Array<{ name: string }>> {
    const response = await this.client.get(`/api/config/sheet-templates`, { params: { kind } });
    return response.data?.templates ?? [];
  }

  async getSheetTemplate(kind: string, name: string): Promise<{ content: string }> {
    const response = await this.client.get(`/api/config/sheet-template`, { params: { kind, name } });
    return response.data;
  }

  async saveSheetTemplate(kind: string, name: string, content: string): Promise<any> {
    const response = await this.client.put(`/api/config/sheet-template`, { kind, name, content });
    return response.data;
  }

  async createSheetTemplate(kind: string, name: string, content: string): Promise<any> {
    const response = await this.client.post(`/api/config/sheet-template?kind=${encodeURIComponent(kind)}&name=${encodeURIComponent(name)}`, { content });
    return response.data;
  }

  async deleteSheetTemplate(kind: string, name: string): Promise<any> {
    const response = await this.client.delete(`/api/config/sheet-template`, { params: { kind, name } });
    return response.data;
  }

  /** Remove a character variants[] entry (the sheet file stays on disk) */
  async deleteCharacterVariant(
    projectId: string,
    characterIndex: number,
    variantName: string
  ): Promise<any> {
    const response = await this.client.delete(
      `/api/projects/${projectId}/story/characters/${characterIndex}/variants/${encodeURIComponent(variantName)}`
    );
    return response.data;
  }

  async generatePropReferenceImage(
    projectId: string,
    propIndex: number,
    request: {
      prompt_override?: string;
      template?: string;
      template_values?: Record<string, string>;
      image_mode?: string;
      image_workflow?: string;
      seed?: number;
      gemini_mode?: string;
      gemini_model?: string;
      gemini_thinking?: string;
      background_style?: string;
      flow_model?: string;
    }
  ): Promise<any> {
    const response = await this.client.post(
      `/api/projects/${projectId}/story/props/${propIndex}/generate-reference`,
      request
    );
    return response.data;
  }

  async useAssetForPropReference(projectId: string, propIndex: number, ref: string): Promise<any> {
    const response = await this.client.post(
      `/api/projects/${projectId}/story/props/${propIndex}/use-asset`,
      { ref }
    );
    return response.data;
  }

  async useAssetForCharacterReference(
    projectId: string,
    characterIndex: number,
    ref: string,
    variant: string = 'character',
    variantName?: string
  ): Promise<any> {
    const response = await this.client.post(
      `/api/projects/${projectId}/story/characters/${characterIndex}/use-asset`,
      { ref, variant, variant_name: variantName }
    );
    return response.data;
  }

  async useAssetForSceneBackground(projectId: string, sceneId: number | string, ref: string): Promise<any> {
    const response = await this.client.post(
      `/api/projects/${projectId}/story/scenes/${sceneId}/use-asset-background`,
      { ref }
    );
    return response.data;
  }

  async generateShotImage(
    projectId: string,
    shotIdOrIndex: string | number,
    force: boolean = false,
    imageMode?: string,
    imageWorkflow?: string,
    seed?: number,
    promptOverride?: string,
    imageVariant?: string,
    geminiMode?: string,
    geminiModel?: string,
    geminiThinking?: string,
    flowModel?: string
  ): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/shots/${shotIdOrIndex}/generate-image`, {
      force,
      image_mode: imageMode,
      image_workflow: imageWorkflow,
      seed,
      prompt_override: promptOverride || undefined,
      image_variant: imageVariant || undefined,
      gemini_mode: geminiMode || undefined,
      gemini_model: geminiModel || undefined,
      gemini_thinking: geminiThinking || undefined,
      flow_model: flowModel || undefined,
    });
  }

  async generateShotVideo(
    projectId: string,
    shotIdOrIndex: string | number,
    force: boolean = false,
    videoMode?: string,
    videoWorkflow?: string,
    videoVariant?: string,
    appendImagePrompt?: string,
    generateSoundFX?: boolean,
    draftLowResVideo?: boolean,
    promptOverride?: string,
    resolution?: string,
    geminiMode?: string,
    soundfxWorkflow?: string,
    soundfxPrompt?: string,
    geminiModel?: string,
    geminiThinking?: string,
    noMusic?: boolean,
    seed?: number
  ): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/shots/${shotIdOrIndex}/generate-video`, {
      force,
      video_mode: videoMode,
      video_workflow: videoWorkflow,
      video_variant: videoVariant || undefined,
      append_image_prompt: appendImagePrompt,
      generate_soundfx: generateSoundFX || false,
      no_music: noMusic || false,
      draft_low_res_video: draftLowResVideo || false,
      prompt_override: promptOverride || undefined,
      resolution: resolution || undefined,
      gemini_mode: geminiMode || undefined,
      gemini_model: geminiModel || undefined,
      gemini_thinking: geminiThinking || undefined,
      soundfx_workflow: soundfxWorkflow || undefined,
      soundfx_prompt: soundfxPrompt || undefined,
      seed,
    });
  }

  async generateSoundFX(
    projectId: string,
    shotIdOrIndex: string | number,
    force: boolean = false,
    workflow?: string,
    promptOverride?: string,
    seed?: number
  ): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/shots/${shotIdOrIndex}/generate-soundfx`, {
      force,
      workflow,
      prompt_override: promptOverride,
      seed,
    });
  }

  async generateMusic(
    projectId: string,
    shotIdOrIndex: string | number,
    force: boolean = false,
    mode?: string,
    workflow?: string,
    promptOverride?: string,
    seed?: number
  ): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/shots/${shotIdOrIndex}/generate-music`, {
      force,
      mode,
      workflow,
      prompt_override: promptOverride,
      seed,
    });
  }

  async generateSceneMusic(
    projectId: string,
    sceneId: number | string,
    config?: { force?: boolean, mode?: string, workflow?: string, prompt_override?: string, seed?: number }
  ): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/story/scenes/${sceneId}/generate-music`, config || {});
  }

  async generateSceneBackground(
    projectId: string,
    sceneId: number | string,
    request?: {
      prompt?: string;
      negative_prompt?: string;
      seed?: number;
      workflow?: string;
      image_model?: string;
      background_style?: string;
      template?: string;
      template_values?: Record<string, string>;
      flow_model?: string;
    }
  ): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/story/scenes/${sceneId}/generate-background`, request || {});
  }

  async uploadShotMusic(
    projectId: string,
    shotIdOrIndex: string | number,
    file: File
  ): Promise<{ music_path: string }> {
    const formData = new FormData();
    formData.append('file', file);
    const response = await this.client.post<{ status: string; music_path: string }>(
      `/api/projects/${projectId}/shots/${shotIdOrIndex}/upload-music`,
      formData,
      { headers: { 'Content-Type': 'multipart/form-data' } }
    );
    return response.data;
  }

  async uploadSceneMusic(
    projectId: string,
    sceneId: number | string,
    file: File
  ): Promise<{ music_path: string }> {
    const formData = new FormData();
    formData.append('file', file);
    const response = await this.client.post<{ status: string; music_path: string }>(
      `/api/projects/${projectId}/story/scenes/${sceneId}/upload-music`,
      formData,
      { headers: { 'Content-Type': 'multipart/form-data' } }
    );
    return response.data;
  }

  async deleteShotMusic(projectId: string, shotIdOrIndex: string | number): Promise<void> {
    await this.client.delete(`/api/projects/${projectId}/shots/${shotIdOrIndex}/music`);
  }

  async deleteSceneMusic(projectId: string, sceneId: number | string): Promise<{ deleted: string[] }> {
    const response = await this.client.delete<{ status: string; deleted: string[] }>(
      `/api/projects/${projectId}/story/scenes/${sceneId}/music`
    );
    return response.data;
  }



  async cancelGeneration(projectId: string): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/shots/cancel-generation`);
  }

  async cancelShotGeneration(projectId: string, shotIdOrIndex: string | number): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/shots/${shotIdOrIndex}/cancel-generation`);
  }

  async removeWatermark(projectId: string, shotIdOrIndex: string | number, variant?: string, type: string = "image"): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/shots/${shotIdOrIndex}/remove-watermark`, {
      variant: variant || null,
      type: type
    });
  }

  async getQueueStatus(projectId: string): Promise<any> {
    const response = await this.client.get<any>(`/api/projects/${projectId}/shots/queue-status`);
    return response.data;
  }

  async selectShotImage(
    projectId: string,
    shotIdOrIndex: string | number,
    imagePath: string,
    variant?: string
  ): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/shots/${shotIdOrIndex}/select-image`, {
      image_path: imagePath,
      variant: variant || undefined,
    });
  }

  async deleteVariationImage(
    projectId: string,
    shotIdOrIndex: string | number,
    imagePath: string
  ): Promise<{ remaining: number; active_image_path: string | null }> {
    const response = await this.client.delete<{ status: string; remaining: number; active_image_path: string | null }>(
      `/api/projects/${projectId}/shots/${shotIdOrIndex}/images`,
      { params: { image_path: imagePath } }
    );
    return response.data;
  }

  async selectShotVideo(
    projectId: string,
    shotIdOrIndex: string | number,
    videoPath: string,
    variant?: string
  ): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/shots/${shotIdOrIndex}/select-video`, {
      video_path: videoPath,
      variant: variant || undefined,
    });
  }

  async deleteVariationVideo(
    projectId: string,
    shotIdOrIndex: string | number,
    videoPath: string
  ): Promise<{ remaining: number; active_video_path: string | null }> {
    const response = await this.client.delete<{ status: string; remaining: number; active_video_path: string | null }>(
      `/api/projects/${projectId}/shots/${shotIdOrIndex}/videos`,
      { params: { video_path: videoPath } }
    );
    return response.data;
  }

  // Narration API — sceneId is the scene's scene_id label from story.json
  // ('1', '2', ... for new projects; legacy numbers still work)
  async generateSceneNarration(
    projectId: string,
    sceneId: number | string,
    request: { tts_method?: string, tts_workflow?: string, voice?: string, seed?: number }
  ): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/story/scenes/${sceneId}/generate-narration`, request);
  }

  async cancelSceneNarration(projectId: string, sceneId: number | string): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/story/scenes/${sceneId}/cancel-narration`);
  }

  async deleteSceneNarration(projectId: string, sceneId: number | string): Promise<{ deleted: string[] }> {
    const response = await this.client.delete(`/api/projects/${projectId}/story/scenes/${sceneId}/narration`);
    return response.data;
  }

  async batchGenerateNarration(
    projectId: string,
    sceneIds: (number | string)[],
    config?: { tts_method?: string, tts_workflow?: string, voice?: string, seed?: number }
  ): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/story/batch-generate-narration`, {
      scene_indices: sceneIds,
      ...config
    });
  }

  async selectSceneNarration(
    projectId: string,
    sceneId: number | string,
    narrationPath: string
  ): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/story/scenes/${sceneId}/select-narration`, {
      narration_path: narrationPath
    });
  }

  async getBackgroundStyles(): Promise<Array<{ name: string; style: string }>> {
    const response = await this.client.get<{ background_styles?: Array<{ name: string; style: string }> }>(
      '/api/config/styles'
    );
    return response.data?.background_styles ?? [];
  }

  async uploadShotImage(
    projectId: string,
    shotIdOrIndex: string | number,
    file: File,
    variant?: string
  ): Promise<{ image_path: string; filename: string }> {
    const formData = new FormData();
    formData.append('file', file);
    const response = await this.client.post<{ status: string; image_path: string; filename: string }>(
      `/api/projects/${projectId}/shots/${shotIdOrIndex}/upload-image`,
      formData,
      { 
        params: { variant },
        headers: { 'Content-Type': 'multipart/form-data' } 
      }
    );
    return response.data;
  }

  async uploadShotVideo(
    projectId: string,
    shotIdOrIndex: string | number,
    file: File,
    variant?: string
  ): Promise<{ video_path: string; filename: string }> {
    const formData = new FormData();
    formData.append('file', file);
    const response = await this.client.post<{ status: string; video_path: string; filename: string }>(
      `/api/projects/${projectId}/shots/${shotIdOrIndex}/upload-video`,
      formData,
      { 
        params: { variant },
        headers: { 'Content-Type': 'multipart/form-data' } 
      }
    );
    return response.data;
  }

  async batchGenerate(
    projectId: string,
    data: {
      shot_indices: number[];
      regenerate_images: boolean;
      regenerate_videos: boolean;
      force?: boolean;
      force_images?: boolean;
      force_videos?: boolean;
      image_mode?: string;
      image_workflow?: string;
      video_mode?: string;
      video_workflow?: string;
      queue_setting?: string;
      append_image_prompt?: string;
      generate_soundfx?: boolean;
      no_music?: boolean;
      draft_low_res_video?: boolean;
      departure_prompt_override?: string;
      then_prompt_override?: string;
      resolution?: string;
      gemini_mode?: string;
      gemini_model?: string;
      gemini_thinking?: string;
      flow_model?: string;
      soundfx_workflow?: string;
      soundfx_prompt?: string;
      generate_music?: boolean;
      music_mode?: string;
      music_workflow?: string;
      music_prompt?: string;
      background_style?: string;
      character_template?: string;
      prop_template?: string;
      background_template?: string;
      template_values?: Record<string, string>;
    }
  ): Promise<any> {
    const response = await this.client.post(`/api/projects/${projectId}/shots/batch-generate`, data);
    return response.data;
  }

  async replanShots(
    projectId: string,
    data: {
      max_shots?: number;
      shots_director: string;
      max_shot_duration?: number;
      scene_id?: number | string;
    }
  ): Promise<any> {
    const response = await this.client.post(`/api/projects/${projectId}/shots/replan`, data);
    return response.data;
  }

  // Generation
  async startGeneration(projectId: string): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/generation/start`);
  }

  async stopGeneration(projectId: string): Promise<void> {
    await this.client.post(`/api/projects/${projectId}/generation/stop`);
  }

  async getGenerationStatus(projectId: string): Promise<any> {
    const response = await this.client.get(`/api/projects/${projectId}/generation/status`);
    return response.data;
  }

  // Assets
  getAssetUrl(projectId: string, assetType: 'images' | 'videos' | 'music', filename: string): string {
    return `${API_BASE_URL}/api/projects/${projectId}/${assetType}/${filename}`;
  }

  // Config
  async getDirectors(): Promise<DirectorsByType> {
    const response = await this.client.get<DirectorsByType>('/api/config/directors');
    return response.data;
  }

  async getDirectorTree(): Promise<DirectorTree> {
    const response = await this.client.get<DirectorTree>('/api/config/directors/tree');
    return response.data;
  }

  async getConfig(): Promise<GlobalConfig> {
    const response = await this.client.get<GlobalConfig>('/api/config');
    return response.data;
  }

  async updateConfig(request: UpdateGlobalConfigRequest): Promise<any> {
    const response = await this.client.post('/api/config', request);
    return response.data;
  }

  async testLlmConfig(request: {
    provider: string;
    model?: string;
    api_key?: string;
    base_url?: string;
  }): Promise<any> {
    const response = await this.client.post('/api/config/test-llm', request);
    return response.data;
  }

  async getDirectorContent(directorType: string, directorId: string, raw: boolean = false): Promise<string> {
    const response = await this.client.get<{ content: string }>(
      `/api/config/directors/${directorType}/${directorId}`,
      { params: raw ? { raw: true } : undefined }
    );
    return response.data.content;
  }

  async getDirectorFileRaw(directorType: string, directorId: string): Promise<{ content: string; includes: string[] }> {
    const response = await this.client.get<{ content: string; includes: string[] }>(
      `/api/config/directors/${directorType}/${directorId}`,
      { params: { raw: true } }
    );
    return response.data;
  }

  async getDirectorPreview(directorType: string, directorId: string): Promise<DirectorPreview> {
    const response = await this.client.get<DirectorPreview>(
      `/api/config/directors/${directorType}/${directorId}`,
      { params: { view: 'preview' } }
    );
    return response.data;
  }

  async updateDirectorContent(directorType: string, directorId: string, content: string): Promise<any> {
    const response = await this.client.post(`/api/config/directors/${directorType}/${directorId}`, { content });
    return response.data;
  }

  async createDirector(directorType: string, directorId: string, content: string): Promise<any> {
    const response = await this.client.post('/api/config/directors', {
      director_type: directorType,
      director_id: directorId,
      content,
    });
    return response.data;
  }

  // Workflows
  async listWorkflows(): Promise<Record<string, any[]>> {
    const response = await this.client.get<Record<string, any[]>>('/api/config/workflows');
    return response.data;
  }

  // Per-workflow Steps overrides (defaults from the workflow JSONs + saved values)
  async getWorkflowSteps(): Promise<WorkflowStepsMap> {
    const response = await this.client.get<WorkflowStepsMap>('/api/config/workflow-steps');
    return response.data;
  }

  async saveWorkflowSteps(category: string, workflow: string, steps: number | null): Promise<WorkflowStepsEntry | null> {
    const response = await this.client.put<{ steps: WorkflowStepsEntry | null }>('/api/config/workflow-steps', {
      category,
      workflow,
      steps,
    });
    return response.data.steps;
  }

  async getWorkflowContent(category: string, filename: string): Promise<string> {
    const response = await this.client.get<{ content: string }>(`/api/config/workflows/${category}/${filename}`);
    return response.data.content;
  }

  async updateWorkflowContent(category: string, filename: string, content: string): Promise<any> {
    const response = await this.client.post(`/api/config/workflows/${category}/${filename}`, { content });
    return response.data;
  }

  async launchBrowser(): Promise<{ status: string, message: string }> {
    const response = await this.client.post<{ status: string, message: string }>('/api/config/launch-browser');
    return response.data;
  }

  // ComfyUI server pool
  async getComfyUIServers(): Promise<ComfyUIServersResponse> {
    const response = await this.client.get<ComfyUIServersResponse>('/api/config/comfyui-servers');
    return response.data;
  }

  /** Live probe of every server (online / GPU / queue depth). Hits each server, so poll sparingly. */
  async getComfyUIServersStatus(): Promise<ComfyUIServerStatus[]> {
    const response = await this.client.get<{ servers: ComfyUIServerStatus[] }>('/api/config/comfyui-servers/status');
    return response.data.servers;
  }

  /** Probe one server: an unsaved `url` from the form, or a saved `server_id` */
  async testComfyUIServer(request: { server_id?: string; url?: string }): Promise<ComfyUIServerProbe & { url: string }> {
    const response = await this.client.post<ComfyUIServerProbe & { url: string }>('/api/config/comfyui-servers/test', request);
    return response.data;
  }

  async addComfyUIServer(fields: ComfyUIServerFields): Promise<ComfyUIServer> {
    const response = await this.client.post<ComfyUIServer>('/api/config/comfyui-servers', fields);
    return response.data;
  }

  /** Partial update — only the keys present are applied (e.g. { enabled: false }) */
  async updateComfyUIServer(serverId: string, fields: ComfyUIServerFields): Promise<ComfyUIServer> {
    const response = await this.client.put<ComfyUIServer>(`/api/config/comfyui-servers/${serverId}`, fields);
    return response.data;
  }

  async deleteComfyUIServer(serverId: string): Promise<{ status: string; message: string }> {
    const response = await this.client.delete<{ status: string; message: string }>(`/api/config/comfyui-servers/${serverId}`);
    return response.data;
  }

  // Asset library
  async listAssetLibraries(): Promise<AssetLibraryInfo[]> {
    const response = await this.client.get<AssetLibraryInfo[]>('/api/assets/libraries');
    return response.data;
  }

  async updateAssetLibraries(paths: string[]): Promise<AssetLibraryInfo[]> {
    const response = await this.client.post<AssetLibraryInfo[]>('/api/assets/libraries', { paths });
    return response.data;
  }

  async getAssetTree(library?: string): Promise<AssetTreeNode[]> {
    const response = await this.client.get<AssetTreeNode[]>('/api/assets/tree', {
      params: { library },
    });
    return response.data;
  }

  async listAssets(cat: string, library?: string): Promise<AssetEntry[]> {
    const response = await this.client.get<AssetEntry[]>('/api/assets/list', {
      params: { cat, library },
    });
    return response.data;
  }

  async searchAssets(q: string, library?: string, type?: string): Promise<AssetEntry[]> {
    const response = await this.client.get<AssetEntry[]>('/api/assets/search', {
      params: { q, library, type },
    });
    return response.data;
  }

  async getAssetEntry(ref: string, probe: boolean = false): Promise<AssetEntry | ResolvedAssetRef> {
    const response = await this.client.get<AssetEntry | ResolvedAssetRef>('/api/assets/entry', {
      params: { ref, probe },
    });
    return response.data;
  }

  async uploadAssets(cat: string, files: File[], library?: string): Promise<AssetUploadResult> {
    const formData = new FormData();
    files.forEach((file) => formData.append('files', file));
    formData.append('cat', cat);
    if (library) formData.append('library', library);
    const response = await this.client.post<AssetUploadResult>('/api/assets/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return response.data;
  }

  async importAsset(ref: string, cat: string, title?: string, library?: string): Promise<AssetUploadResult> {
    const response = await this.client.post<AssetUploadResult>('/api/assets/import', {
      ref, cat, title, library,
    });
    return response.data;
  }

  async renameAsset(ref: string, title: string): Promise<AssetEntry> {
    const response = await this.client.put<AssetEntry>('/api/assets/rename', { ref, title });
    return response.data;
  }

  async moveAsset(ref: string, toCat: string): Promise<AssetEntry> {
    const response = await this.client.put<AssetEntry>('/api/assets/move', { ref, to_cat: toCat });
    return response.data;
  }

  async deleteAsset(ref: string, force: boolean = false): Promise<{ deleted: boolean }> {
    const response = await this.client.delete<{ deleted: boolean }>('/api/assets/delete', {
      params: { ref, force },
    });
    return response.data;
  }

  async createAssetCategory(cat: string, name: string, library?: string): Promise<{ cat: string }> {
    const response = await this.client.post<{ cat: string }>('/api/assets/categories', {
      cat,
      name,
      library,
    });
    return response.data;
  }

  async deleteAssetCategory(cat: string, force: boolean = false, library?: string): Promise<{ deleted: boolean }> {
    const response = await this.client.delete<{ deleted: boolean }>('/api/assets/categories', {
      params: { cat, force, library },
    });
    return response.data;
  }

  async moveAssetCategory(cat: string, toParent: string, library?: string): Promise<{ cat: string; new_cat: string }> {
    const response = await this.client.put<{ cat: string; new_cat: string }>(
      '/api/assets/categories/move',
      { cat, to_parent: toParent, library }
    );
    return response.data;
  }

  async renameAssetCategory(cat: string, name: string, library?: string): Promise<{ cat: string; new_cat: string }> {
    const response = await this.client.put<{ cat: string; new_cat: string }>(
      '/api/assets/categories/rename',
      { cat, name, library }
    );
    return response.data;
  }

  // Project asset pool + shot references
  async getProjectAssets(projectId: string): Promise<ResolvedAssetRef[]> {
    const response = await this.client.get<ResolvedAssetRef[]>(`/api/projects/${projectId}/assets`);
    return response.data;
  }

  async addProjectAssets(projectId: string, refs: string[]): Promise<ResolvedAssetRef[]> {
    const response = await this.client.post<ResolvedAssetRef[]>(`/api/projects/${projectId}/assets`, { refs });
    return response.data;
  }

  async removeProjectAsset(projectId: string, ref: string, strip: boolean = true): Promise<{ removed: string; pool_size: number }> {
    const path = ref.split('/').map(encodeURIComponent).join('/');
    const response = await this.client.delete<{ removed: string; pool_size: number }>(
      `/api/projects/${projectId}/assets/${path}`,
      { params: { strip } }
    );
    return response.data;
  }

  async getShotReferences(projectId: string, shotId: string | number): Promise<ResolvedAssetRef[]> {
    const response = await this.client.get<ResolvedAssetRef[]>(
      `/api/projects/${projectId}/shots/${shotId}/references`
    );
    return response.data;
  }

  async setShotReferences(projectId: string, shotId: string | number, refs: string[]): Promise<ResolvedAssetRef[]> {
    const response = await this.client.put<ResolvedAssetRef[]>(
      `/api/projects/${projectId}/shots/${shotId}/references`,
      { refs }
    );
    return response.data;
  }

  async addShotReferences(projectId: string, shotId: string | number, refs: string[]): Promise<ResolvedAssetRef[]> {
    const response = await this.client.post<ResolvedAssetRef[]>(
      `/api/projects/${projectId}/shots/${shotId}/references`,
      { refs }
    );
    return response.data;
  }

  async removeShotReference(projectId: string, shotId: string | number, ref: string): Promise<ResolvedAssetRef[]> {
    const path = ref.split('/').map(encodeURIComponent).join('/');
    const response = await this.client.delete<ResolvedAssetRef[]>(
      `/api/projects/${projectId}/shots/${shotId}/references/${path}`
    );
    return response.data;
  }

  async useReferenceAsSource(
    projectId: string,
    shotId: string | number,
    ref: string,
    slot: 'then' | 'now'
  ): Promise<{ shot_id: string | number; slot: string; field: string; path: string }> {
    const response = await this.client.post(
      `/api/projects/${projectId}/shots/${shotId}/references/use-as-source`,
      { ref, slot }
    );
    return response.data;
  }

  async getProjectMedia(projectId: string): Promise<ResolvedAssetRef[]> {
    const response = await this.client.get<ResolvedAssetRef[]>(`/api/assets/projects/${projectId}/media`);
    return response.data;
  }

  async getProjectCharacterSheets(
    excludeProjectId?: string,
    projectId?: string
  ): Promise<ProjectCharacterSheet[]> {
    const params: Record<string, string> = {};
    if (excludeProjectId) params.exclude_project_id = excludeProjectId;
    if (projectId) params.project_id = projectId;
    const response = await this.client.get<ProjectCharacterSheet[]>(
      '/api/assets/projects/character-sheets',
      { params }
    );
    return response.data;
  }

  async getAssetText(ref: string): Promise<AssetTextContent> {
    const response = await this.client.get<AssetTextContent>('/api/assets/content', { params: { ref } });
    return response.data;
  }

  async getTemplateText(ref: string): Promise<AssetTextContent> {
    const response = await this.client.get<AssetTextContent>('/api/assets/template', { params: { ref } });
    return response.data;
  }

  async updateAssetText(ref: string, content: string): Promise<AssetTextContent> {
    const response = await this.client.put<AssetTextContent>('/api/assets/content', { ref, content });
    return response.data;
  }

  async createAssetText(request: {
    cat: string;
    title: string;
    content: string;
    library?: string;
  }): Promise<AssetEntry> {
    const response = await this.client.post<AssetEntry>('/api/assets/text', request);
    return response.data;
  }

  async getGenerateOptions(): Promise<GenerateOptions> {
    const response = await this.client.get<GenerateOptions>('/api/assets/generate/options');
    return response.data;
  }

  async startAssetGeneration(request: GenerateAssetRequest): Promise<AssetGenerationStatus> {
    const response = await this.client.post<AssetGenerationStatus>('/api/assets/generate', request);
    return response.data;
  }

  async listAssetGenerations(): Promise<AssetGenerationStatus[]> {
    const response = await this.client.get<AssetGenerationStatus[]>('/api/assets/generate');
    return response.data;
  }

  async getAssetGeneration(genId: string): Promise<AssetGenerationStatus> {
    const response = await this.client.get<AssetGenerationStatus>(`/api/assets/generate/${genId}`);
    return response.data;
  }

  async cancelAssetGeneration(genId: string): Promise<AssetGenerationStatus> {
    const response = await this.client.delete<AssetGenerationStatus>(`/api/assets/generate/${genId}`);
    return response.data;
  }

  // Logs
  async listLLMLogs(
    limit = 200,
    order: 'asc' | 'desc' = 'desc',
    status?: string,
    provider?: string
  ): Promise<LLMLogListResponse> {
    const response = await this.client.get<LLMLogListResponse>('/api/logs/llm', {
      params: { limit, order, ...(status ? { status } : {}), ...(provider ? { provider } : {}) },
    });
    return response.data;
  }

  async getLLMLog(entryId: string): Promise<LLMLogEntryDetail> {
    const response = await this.client.get<LLMLogEntryDetail>(`/api/logs/llm/${entryId}`);
    return response.data;
  }

  async clearLLMLogs(): Promise<{ message: string }> {
    const response = await this.client.delete<{ message: string }>('/api/logs/llm');
    return response.data;
  }

  async deleteLLMLog(entryId: string): Promise<{ message: string; deleted: number }> {
    const response = await this.client.delete<{ message: string; deleted: number }>(
      `/api/logs/llm/${entryId}`
    );
    return response.data;
  }

  async deleteLLMLogs(ids: string[]): Promise<{ message: string; deleted: number }> {
    const response = await this.client.post<{ message: string; deleted: number }>(
      '/api/logs/llm/delete',
      { ids }
    );
    return response.data;
  }

  // Agent Assistant
  async getAgentConfig(): Promise<AgentConfigResponse> {
    const response = await this.client.get<AgentConfigResponse>('/api/agent/config');
    return response.data;
  }

  async updateAgentConfig(update: {
    provider?: string;
    model?: string;
    effort?: string;
    max_iterations?: number;
    dangerous_tools_allowed?: boolean;
    enabled_tools?: Record<string, boolean>;
    mcp_servers?: Record<string, McpServerConfig>;
    extra_system_prompt?: string;
    auto_include_project_context?: boolean;
  }): Promise<AgentStatusConfig> {
    const response = await this.client.put<AgentStatusConfig>('/api/agent/config', update);
    return response.data;
  }

  async testAgentLlm(): Promise<AgentTestResult> {
    const response = await this.client.post<AgentTestResult>('/api/agent/test');
    return response.data;
  }

  async listMcpServerTools(server: string): Promise<{ server: string; tools: McpToolDescriptor[] }> {
    const response = await this.client.get<{ server: string; tools: McpToolDescriptor[] }>(
      `/api/agent/mcp/${encodeURIComponent(server)}/tools`,
    );
    return response.data;
  }

  async listAgentSkills(): Promise<AgentSkill[]> {
    const response = await this.client.get<AgentSkill[]>('/api/agent/skills');
    return response.data;
  }

  async createAgentSkill(request: { name: string; description: string; content: string }): Promise<{ name: string; created: boolean }> {
    const response = await this.client.post<{ name: string; created: boolean }>('/api/agent/skills', request);
    return response.data;
  }

  async readAgentSkill(name: string): Promise<{ name: string; description: string; content: string; files: string[] }> {
    const response = await this.client.get(`/api/agent/skills/${encodeURIComponent(name)}`);
    return response.data;
  }

  async deleteAgentSkill(name: string): Promise<{ deleted: boolean }> {
    const response = await this.client.delete<{ deleted: boolean }>(`/api/agent/skills/${encodeURIComponent(name)}`);
    return response.data;
  }

  async listAgentConversations(): Promise<AgentConversationSummary[]> {
    const response = await this.client.get<AgentConversationSummary[]>('/api/agent/conversations');
    return response.data;
  }

  async getAgentConversation(id: string): Promise<AgentConversationDetail> {
    const response = await this.client.get<AgentConversationDetail>(`/api/agent/conversations/${id}`);
    return response.data;
  }

  async createAgentConversation(projectId?: string | null): Promise<AgentConversationDetail> {
    const response = await this.client.post<AgentConversationDetail>('/api/agent/conversations', {
      project_id: projectId ?? null,
    });
    return response.data;
  }

  async deleteAgentConversation(id: string): Promise<{ deleted: boolean }> {
    const response = await this.client.delete<{ deleted: boolean }>(`/api/agent/conversations/${id}`);
    return response.data;
  }

  async agentChat(request: {
    message: string;
    conversation_id?: string | null;
    project_id?: string | null;
  }): Promise<AgentChatResponse> {
    const response = await this.client.post<AgentChatResponse>('/api/agent/chat', request);
    return response.data;
  }

  /** WebSocket URL for streaming agent chat */
  getAgentWsUrl(): string {
    const base = API_BASE_URL.replace(/^http:/, 'ws:').replace(/^https:/, 'wss:');
    return `${base}/api/agent/ws`;
  }

  // Generic HTTP methods for queue operations
  async get<T = any>(url: string, params?: any): Promise<{ data: T }> {
    return await this.client.get<T>(url, { params });
  }

  async post<T = any>(url: string, data?: any): Promise<{ data: T }> {
    return await this.client.post<T>(url, data);
  }

  async put<T = any>(url: string, data?: any): Promise<{ data: T }> {
    return await this.client.put<T>(url, data);
  }

  async delete<T = any>(url: string, params?: any): Promise<{ data: T }> {
    return await this.client.delete<T>(url, { params });
  }
}

// Export singleton instance
export const api = new ApiClient();
