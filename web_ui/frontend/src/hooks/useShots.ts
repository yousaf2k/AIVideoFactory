/**
 * React hooks for shot management
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/services/api';
import type { Shot, UpdateShotRequest, UpdateShotSettingsRequest } from '@/types';

// Hook to get shots
export function useShots(projectId: string) {
  return useQuery({
    queryKey: ['shots', projectId],
    queryFn: () => api.getShots(projectId),
    enabled: !!projectId,
  });
}

// Hook to update a shot
export function useUpdateShot(projectId: string, shotIdOrIndex: string | number) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (request: UpdateShotRequest) => api.updateShot(projectId, shotIdOrIndex, request),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to bulk update/reorder all shots
export function useUpdateShots(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (shots: Shot[]) => api.updateShots(projectId, shots),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to update a shot's user settings (shots_settings.json, e.g. bookmark)
// Optimistic: the toggle is rendered from the merged shot field, so the cache
// is patched at once and rolled back if the request fails
export function useUpdateShotSettings(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, request }: { shotIdOrIndex: string | number; request: UpdateShotSettingsRequest }) =>
      api.updateShotSettings(projectId, shotIdOrIndex, request),
    onMutate: async ({ shotIdOrIndex, request }) => {
      await queryClient.cancelQueries({ queryKey: ['shots', projectId] });
      const previous = queryClient.getQueryData<Shot[]>(['shots', projectId]);
      queryClient.setQueryData<Shot[]>(['shots', projectId], (old) =>
        old?.map((shot) =>
          (shot.id ? shot.id === shotIdOrIndex : shot.index === shotIdOrIndex)
            ? { ...shot, ...request }
            : shot,
        ),
      );
      return { previous };
    },
    onError: (_error, _variables, context) => {
      if (context?.previous) {
        queryClient.setQueryData(['shots', projectId], context.previous);
      }
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to generate shot image
export function useGenerateImage(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, force, imageMode, imageWorkflow, seed, promptOverride, imageVariant, geminiMode, geminiModel, geminiThinking, flowModel }: { shotIdOrIndex: string | number; force?: boolean; imageMode?: string; imageWorkflow?: string; seed?: number; promptOverride?: string; imageVariant?: string; geminiMode?: string; geminiModel?: string; geminiThinking?: string; flowModel?: string }) =>
      api.generateShotImage(projectId, shotIdOrIndex, force, imageMode, imageWorkflow, seed, promptOverride, imageVariant, geminiMode, geminiModel, geminiThinking, flowModel),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to generate shot video
export function useGenerateVideo(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, force, videoMode, videoWorkflow, videoVariant, appendImagePrompt, generateSoundFX, draftLowResVideo, promptOverride, resolution, geminiMode, soundfxWorkflow, soundfxPrompt, geminiModel, geminiThinking, noMusic, seed }: { shotIdOrIndex: string | number; force?: boolean; videoMode?: string; videoWorkflow?: string; videoVariant?: string; appendImagePrompt?: string; generateSoundFX?: boolean; draftLowResVideo?: boolean; promptOverride?: string; resolution?: string; geminiMode?: string; soundfxWorkflow?: string; soundfxPrompt?: string; geminiModel?: string; geminiThinking?: string; noMusic?: boolean; seed?: number }) =>
      api.generateShotVideo(projectId, shotIdOrIndex, force, videoMode, videoWorkflow, videoVariant, appendImagePrompt, generateSoundFX, draftLowResVideo, promptOverride, resolution, geminiMode, soundfxWorkflow, soundfxPrompt, geminiModel, geminiThinking, noMusic, seed),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to generate sound FX for a shot
export function useGenerateSoundFX(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, force, workflow, promptOverride, seed }: { shotIdOrIndex: string | number; force?: boolean; workflow?: string; promptOverride?: string; seed?: number }) =>
      api.generateSoundFX(projectId, shotIdOrIndex, force, workflow, promptOverride, seed),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to generate music for a shot
export function useGenerateShotMusic(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, force, mode, workflow, promptOverride, seed }: { shotIdOrIndex: string | number; force?: boolean; mode?: string; workflow?: string; promptOverride?: string; seed?: number }) =>
      api.generateMusic(projectId, shotIdOrIndex, force, mode, workflow, promptOverride, seed),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to generate music for a scene
export function useGenerateSceneMusic(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ sceneId, config }: { sceneId: number | string; config?: { force?: boolean; mode?: string; workflow?: string; prompt_override?: string; seed?: number } }) =>
      api.generateSceneMusic(projectId, sceneId, config),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to upload a music file for a shot
export function useUploadShotMusic(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, file }: { shotIdOrIndex: string | number; file: File }) =>
      api.uploadShotMusic(projectId, shotIdOrIndex, file),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to upload a music file for a scene
export function useUploadSceneMusic(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ sceneId, file }: { sceneId: number | string; file: File }) =>
      api.uploadSceneMusic(projectId, sceneId, file),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to delete a shot's music
export function useDeleteShotMusic(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex }: { shotIdOrIndex: string | number }) =>
      api.deleteShotMusic(projectId, shotIdOrIndex),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to delete a scene's music
export function useDeleteSceneMusic(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ sceneId }: { sceneId: number | string }) =>
      api.deleteSceneMusic(projectId, sceneId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook for batch generation
export function useBatchGenerate(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: {
      shot_indices: number[];
      regenerate_images: boolean;
      regenerate_videos: boolean;
      force?: boolean;
      image_mode?: string;
      image_workflow?: string;
      video_workflow?: string;
      draft_low_res_video?: boolean;
      append_image_prompt?: string;
      generate_soundfx?: boolean;
      no_music?: boolean;
      departure_prompt_override?: string;
      then_prompt_override?: string;
      resolution?: string;
      gemini_mode?: string;
      gemini_model?: string;
      gemini_thinking?: string;
      soundfx_workflow?: string;
      soundfx_prompt?: string;
      generate_music?: boolean;
      music_mode?: string;
      music_workflow?: string;
      music_prompt?: string;
    }) => api.batchGenerate(projectId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to select a specific image as the active one
export function useSelectImage(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, imagePath, variant }: { shotIdOrIndex: string | number; imagePath: string; variant?: string }) =>
      api.selectShotImage(projectId, shotIdOrIndex, imagePath, variant),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to replan shots (whole story, or a single scene via scene_id)
export function useReplanShots(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: { max_shots?: number; shots_director: string; max_shot_duration?: number; scene_id?: number | string; }) =>
      api.replanShots(projectId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to remove watermark from a shot
export function useRemoveWatermark(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, variant, type }: { shotIdOrIndex: string | number; variant?: string; type?: string }) =>
      api.removeWatermark(projectId, shotIdOrIndex, variant, type),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to upload a custom image from disk for a shot
export function useUploadShotImage(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, file, variant }: { shotIdOrIndex: string | number; file: File; variant?: string }) =>
      api.uploadShotImage(projectId, shotIdOrIndex, file, variant),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to upload a custom video from disk for a shot
export function useUploadShotVideo(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, file, variant }: { shotIdOrIndex: string | number; file: File; variant?: string }) =>
      api.uploadShotVideo(projectId, shotIdOrIndex, file, variant),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to delete a specific image variation for a shot
export function useDeleteVariationImage(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, imagePath }: { shotIdOrIndex: string | number; imagePath: string }) =>
      api.deleteVariationImage(projectId, shotIdOrIndex, imagePath),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to select a specific video variation for a shot
export function useSelectVideo(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, videoPath, variant }: { shotIdOrIndex: string | number; videoPath: string; variant?: string }) =>
      api.selectShotVideo(projectId, shotIdOrIndex, videoPath, variant),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to delete a specific video variation for a shot
export function useDeleteVariationVideo(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ shotIdOrIndex, videoPath }: { shotIdOrIndex: string | number; videoPath: string }) =>
      api.deleteVariationVideo(projectId, shotIdOrIndex, videoPath),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Narration Hooks
export function useGenerateSceneNarration(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ sceneId, config }: { sceneId: number | string; config: { tts_method?: string, tts_workflow?: string, voice?: string, seed?: number } }) =>
      api.generateSceneNarration(projectId, sceneId, config),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

export function useCancelSceneNarration(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (sceneId: number | string) => api.cancelSceneNarration(projectId, sceneId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

export function useDeleteSceneNarration(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (sceneId: number | string) => api.deleteSceneNarration(projectId, sceneId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

export function useBatchGenerateNarration(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ sceneIndices, config }: { sceneIndices: (number | string)[]; config?: { tts_method?: string, tts_workflow?: string, voice?: string } }) =>
      api.batchGenerateNarration(projectId, sceneIndices, config),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

export function useSelectSceneNarration(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ sceneId, narrationPath }: { sceneId: number | string; narrationPath: string }) =>
      api.selectSceneNarration(projectId, sceneId, narrationPath),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['shots', projectId] });
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}
