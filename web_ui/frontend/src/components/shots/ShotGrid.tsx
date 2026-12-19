/**
 * ShotGrid component - Grid view of shots with thumbnails and bulk actions
 */
import { useState, useCallback, useMemo, useEffect } from "react";
import { ShotCard } from "./ShotCard";
import { SceneVideoPreviewModal, extractPreviewClips } from "./SceneVideoPreviewModal";
import { Shot, Scene, Character, Prop } from "@/types";
import { useDirectors, useConfig } from "@/hooks/useDirectors";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";
import {
  GEMINI_MODELS,
  GEMINI_THINKING,
  DEFAULT_GEMINI_MODEL,
  DEFAULT_GEMINI_THINKING,
  decodeLegacyGeminiMode,
} from "@/lib/geminiModes";
import { FLOW_MODELS, DEFAULT_FLOW_MODEL } from "@/lib/flowModes";
import { useUpdateShots } from "@/hooks/useShots";
import { usePersistedState } from "@/hooks/usePersistedState";
import { useProject } from "@/hooks/useProjects";
import {
  CheckSquare,
  Square,
  Image as ImageIcon,
  Video,
  X,
  RotateCw,
  Search,
  Filter,
  XCircle,
  Plus,
  Layers,
  ChevronRight,
  ChevronDown,
  Info,
  Clock,
  Mic,
  Music,
  Play,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { sceneDisplayNumber } from "@/lib/sceneIds";
import { toast } from "sonner";
import { useProgress } from "@/hooks/useProgress";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  DndContext,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  DragEndEvent,
} from "@dnd-kit/core";
import {
  arrayMove,
  SortableContext,
  sortableKeyboardCoordinates,
  rectSortingStrategy,
} from "@dnd-kit/sortable";
import { restrictToParentElement } from "@dnd-kit/modifiers";

interface ShotGridProps {
  shots: Shot[];
  projectId: string;
  scenes?: Scene[];
  /** Story cast + props — resolves shot chips to their reference sheets */
  characters?: Character[];
  props?: Prop[];
  aspectRatio?: string;
  projectDirector?: string;
}

export function ShotGrid({ shots, projectId, scenes, characters, props: storyProps, aspectRatio = "16:9", projectDirector }: ShotGridProps) {
  const [selectedIndices, setSelectedIndices] = useState<number[]>([]);
  const [showBatchModal, setShowBatchModal] = useState<
    "image" | "video" | "both" | "narration" | null
  >(null);
  const [showSceneMoveModal, setShowSceneMoveModal] = useState(false);
  const [targetMoveScene, setTargetMoveScene] = useState<number | string | null>(null);
  const [generatingIndices, setGeneratingIndices] = useState<Set<number>>(
    new Set(),
  );
  const [queuedIndices, setQueuedIndices] = useState<Set<number>>(new Set());
  const [generatingScenes, setGeneratingScenes] = useState<Set<number | string>>(new Set());
  const queryClient = useQueryClient();
  const updateShotsMutation = useUpdateShots(projectId);
  const { data: project } = useProject(projectId);
  // r2v projects auto-queue background sheets with batch images — the style
  // dropdown below appends its text to those sheet prompts
  const isR2V = project?.video_generation_type === "r2v";
  const [batchBackgroundStyle, setBatchBackgroundStyle] = usePersistedState<string>(
    `background_style_${projectId}`, 'none');
  const { data: backgroundStyleOptions = [] } = useQuery({
    queryKey: ['background-styles'],
    queryFn: () => api.getBackgroundStyles(),
    staleTime: 5 * 60 * 1000,
  });
  const [viewModeOverride, setViewModeOverride] = useState<
    "image" | "video" | null
  >(null);
  const [isGroupingEnabled, setIsGroupingEnabled] = useState(true);
  const [activeSceneTab, setActiveSceneTab] = useState<string | "all">("all");
  const [expandedScenes, setExpandedScenes] = useState<Record<string, boolean>>({});
  const [previewConfig, setPreviewConfig] = useState<{
    title: string;
    subtitle?: string;
    shots: Shot[];
  } | null>(null);

  const toggleSceneExpansion = (sceneKey: string) => {
    setExpandedScenes((prev) => ({
      ...prev,
      [sceneKey]: !prev[sceneKey],
    }));
  };

  // Insert modal state
  const [insertModalConfig, setInsertModalConfig] = useState<{
    position: number;
  } | null>(null);
  const [newShotData, setNewShotData] = useState<Partial<Shot>>({
    image_prompt: "",
    motion_prompt: "",
    video_prompt: "",
    prompt_type: undefined,
    camera: "static",
    narration: "",
    soundfx_prompt: "",
    duration: 5,
    scene_id: undefined,
    character_id: undefined,
    then_image_prompt: undefined,
    now_image_prompt: undefined,
    meeting_video_prompt: undefined,
    departure_video_prompt: undefined,
  });

  // Opens the insert modal; when inserting relative to an existing shot the
  // new shot inherits its scene, otherwise it defaults to the first scene.
  const openInsertModal = (position: number, referenceSceneId?: number | string | null) => {
    const defaultSceneId =
      referenceSceneId !== undefined && referenceSceneId !== null
        ? referenceSceneId
        : scenes && scenes.length > 0
          ? scenes[0].scene_id ?? null
          : null;
    setNewShotData((prev) => ({ ...prev, scene_id: defaultSceneId }));
    setInsertModalConfig({ position });
  };

  const { shotProgress, sceneProgress } = useProgress(
    projectId,
    useCallback(
      (id: string | number, type: 'shot' | 'scene') => {
        // Whenever a WebSocket progress message broadcasts 'completed', refresh this project's UI!
        queryClient.invalidateQueries({ queryKey: ["shots", projectId] });
        queryClient.invalidateQueries({ queryKey: ["project", projectId] });

        // Clear from generatingIndices on completion to remove sticky overlays
        if (type === 'shot') {
          setGeneratingIndices((prev) => {
            const next = new Set(prev);
            const shot = shots.find(s => s.id === id || s.index.toString() === id.toString());
            if (shot) next.delete(shot.index);
            return next;
          });
        }
      },
      [queryClient, projectId, shots],
    ),
  );

  // Filter state
  const [filterNoImages, setFilterNoImages] = useState(false);
  const [filterNoVideos, setFilterNoVideos] = useState(false);
  const [filterNoNarration, setFilterNoNarration] = useState(false);
  const [filterCamera, setFilterCamera] = useState<string>("");
  const [filterText, setFilterText] = useState<string>("");

  // Overrides state — persisted per project so bulk-generation settings survive a relaunch
  const [imageMode, setImageMode] = usePersistedState<string>(`batch_image_mode_${projectId}`, "comfyui");
  const [imageWorkflow, setImageWorkflow] = usePersistedState<string>(`batch_image_workflow_${projectId}`, "flux2");
  const [flowModel, setFlowModel] = usePersistedState<string>(`batch_flow_model_${projectId}`, DEFAULT_FLOW_MODEL);
  const [videoWorkflow, setVideoWorkflow] = usePersistedState<string>(`batch_video_workflow_${projectId}`, "wan22");
  const [videoMode, setVideoMode] = usePersistedState<string>(`batch_video_mode_${projectId}`, "comfyui");
  const [batchSkipImages, setBatchSkipImages] = usePersistedState<boolean>(`batch_skip_images_${projectId}`, true);
  const [queueSetting, setQueueSetting] = usePersistedState<string>(`batch_queue_setting_${projectId}`, "all_images_then_videos");
  const [appendImagePrompt, setAppendImagePrompt] = usePersistedState<string>(`batch_append_image_prompt_${projectId}`, "default");
  const [geminiModel, setGeminiModel] = useState<string>(() => {
    return (
      localStorage.getItem(`gemini_model_${projectId}`) ||
      decodeLegacyGeminiMode(localStorage.getItem(`gemini_mode_${projectId}`)).model ||
      DEFAULT_GEMINI_MODEL
    );
  });
  const [geminiThinking, setGeminiThinking] = useState<string>(() => {
    return (
      localStorage.getItem(`gemini_thinking_${projectId}`) ||
      decodeLegacyGeminiMode(localStorage.getItem(`gemini_mode_${projectId}`)).thinking ||
      DEFAULT_GEMINI_THINKING
    );
  });

  const [ttsMethod, setTtsMethod] = usePersistedState<string>(`batch_tts_method_${projectId}`, "local");
  const [ttsVoice, setTtsVoice] = usePersistedState<string>(`batch_tts_voice_${projectId}`, "en-US-AriaNeural");
  const [resolution, setResolution] = usePersistedState<string>(`batch_resolution_${projectId}`, "720p");
  const [generateSoundFX, setGenerateSoundFX] = usePersistedState<boolean>(`batch_generate_soundfx_${projectId}`, false);
  const [soundfxWorkflow, setSoundfxWorkflow] = usePersistedState<string>(`batch_soundfx_workflow_${projectId}`, "default");
  const [batchSoundfxPrompt, setBatchSoundfxPrompt] = usePersistedState<string>(`batch_soundfx_prompt_${projectId}`, "");
  const [batchNoMusic, setBatchNoMusic] = usePersistedState<boolean>(`batch_no_music_${projectId}`, false);
  const [generateMusic, setGenerateMusic] = usePersistedState<boolean>(`batch_generate_music_${projectId}`, false);
  const [musicMode, setMusicMode] = usePersistedState<string>(`batch_music_mode_${projectId}`, "comfyui");
  const [musicWorkflow, setMusicWorkflow] = usePersistedState<string>(`batch_music_workflow_${projectId}`, "default");
  const [batchMusicPrompt, setBatchMusicPrompt] = usePersistedState<string>(`batch_music_prompt_${projectId}`, "");

  // Batch Departure Override states
  const [batchUseDepartureOverride, setBatchUseDepartureOverride] = usePersistedState<boolean>(`batch_use_departure_override_${projectId}`, true);
  const DEFAULT_DEPARTURE_PROMPT = "(cinematic quality, consistent style), slowly departing the scene from the character's appearance, transitioning towards the next scene. focus on the departure motion and environment shift.";
  const [batchDeparturePrompt, setBatchDeparturePrompt] = usePersistedState<string>(`batch_departure_prompt_${projectId}`, DEFAULT_DEPARTURE_PROMPT);

  // Batch Then Override states
  const isDirectorOverrideDefault = projectDirector === "then_vs_now_closeup" || projectDirector === "then_vs_now";
  const [batchUseThenOverride, setBatchUseThenOverride] = usePersistedState<boolean>(`batch_use_then_override_${projectId}`, isDirectorOverrideDefault);
  const DEFAULT_THEN_PROMPT = "Remove only the person standing on the right side of this reference image. No change in background set or environment, no side angle, no profile view, no tilt. Make the left person looking directly into camera in center of the frame with happy, cheerful smiling expressions. Do NOT remove or change any background crew members, equipment, or props. ";
  const [batchThenPrompt, setBatchThenPrompt] = usePersistedState<string>(`batch_then_prompt_${projectId}`, isDirectorOverrideDefault ? DEFAULT_THEN_PROMPT : "");


  const { data: directors } = useDirectors();
  const { data: globalConfig } = useConfig();

  // Drag and drop sensors
  const sensors = useSensors(
    useSensor(PointerSensor, {
      activationConstraint: {
        distance: 8, // 8px movement required to start dragging
      },
    }),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    })
  );

  const handleDragEnd = async (event: DragEndEvent) => {
    const { active, over } = event;

    if (!over || active.id === over.id) {
      return;
    }

    // Find the shots in the filtered list
    const oldIndex = filteredShots.findIndex((s) => s.index === active.id);
    const newIndex = filteredShots.findIndex((s) => s.index === over.id);

    if (oldIndex === -1 || newIndex === -1) {
      return;
    }

    // Reorder the filtered shots
    const reorderedFilteredShots = arrayMove(filteredShots, oldIndex, newIndex);

    // Now we need to update the full shots array
    // Create a map of the new indices for reordered shots
    const indexUpdates: Record<number, number> = {};
    reorderedFilteredShots.forEach((shot, idx) => {
      indexUpdates[shot.index] = idx + 1;
    });

    // Create updated shots array with new indices
    const updatedShots = shots.map((shot) => {
      if (indexUpdates[shot.index] !== undefined) {
        return { ...shot, index: indexUpdates[shot.index] };
      }
      return shot;
    });

    // Sort by new index to ensure proper order
    updatedShots.sort((a, b) => a.index - b.index);

    try {
      await updateShotsMutation.mutateAsync(updatedShots);
      toast.success("Shots reordered successfully", {
        description: `Shot ${active.id} has been moved to position ${newIndex + 1}.`,
      });
    } catch (error) {
      console.error("Failed to reorder shots:", error);
      toast.error("Failed to reorder shots", {
        description: "Please try again.",
      });
    }
  };

  // Apply config defaults only for settings the user hasn't saved themselves
  useEffect(() => {
    const savedVideoWf = localStorage.getItem(`batch_video_workflow_${projectId}`);
    if (savedVideoWf) {
      if (!globalConfig?.available_video_workflows || globalConfig.available_video_workflows.includes(savedVideoWf)) {
        setVideoWorkflow(savedVideoWf);
      } else if (globalConfig?.video_workflow) {
        setVideoWorkflow(globalConfig.video_workflow);
      }
    } else if (globalConfig?.video_workflow) {
      setVideoWorkflow(globalConfig.video_workflow);
    }

    const savedModel = localStorage.getItem(`gemini_model_${projectId}`);
    const savedThinking = localStorage.getItem(`gemini_thinking_${projectId}`);
    const legacyPair = decodeLegacyGeminiMode(localStorage.getItem(`gemini_mode_${projectId}`));
    setGeminiModel(savedModel || legacyPair.model || globalConfig?.geminiweb_model || DEFAULT_GEMINI_MODEL);
    setGeminiThinking(savedThinking || legacyPair.thinking || globalConfig?.geminiweb_thinking || DEFAULT_GEMINI_THINKING);

    // Flow model: apply the global default only when the user hasn't picked one
    if (!localStorage.getItem(`batch_flow_model_${projectId}`)) {
      setFlowModel(globalConfig?.flow_image_model || DEFAULT_FLOW_MODEL);
    }

    const savedSoundfxWf = localStorage.getItem(`batch_soundfx_workflow_${projectId}`);
    if (savedSoundfxWf) {
      if (!globalConfig?.available_soundfx_workflows || globalConfig.available_soundfx_workflows.includes(savedSoundfxWf)) {
        setSoundfxWorkflow(savedSoundfxWf);
      }
    } else if (globalConfig?.available_soundfx_workflows && globalConfig.available_soundfx_workflows.length > 0) {
      setSoundfxWorkflow(globalConfig.available_soundfx_workflows[0]);
    }
  }, [globalConfig, projectId]);

  // Extract unique camera values for the dropdown
  const cameraOptions = useMemo(() => {
    const cameras = new Set(shots.map((s) => s.camera).filter(Boolean));
    return Array.from(cameras).sort();
  }, [shots]);

  // Apply filters
  const filteredShots = useMemo(() => {
    let result = shots;

    if (filterNoImages) {
      result = result.filter((s) => !s.image_generated);
    }
    if (filterNoVideos) {
      result = result.filter((s) => !s.video_rendered);
    }
    if (filterCamera) {
      result = result.filter((s) => s.camera === filterCamera);
    }
    if (filterText.trim()) {
      const q = filterText.trim().toLowerCase();
      result = result.filter((s) => {
        return (
          (s.image_prompt || "").toLowerCase().includes(q) ||
          (s.motion_prompt || "").toLowerCase().includes(q) ||
          (s.narration || "").toLowerCase().includes(q)
        );
      });
    }

    if (isGroupingEnabled && activeSceneTab !== "all") {
      // activeSceneTab holds the scene's scene_id label — compare as text
      result = result.filter((s) => String(s.scene_id ?? -1) === activeSceneTab);
    }

    return result;
  }, [shots, filterNoImages, filterNoVideos, filterCamera, filterText, activeSceneTab, isGroupingEnabled]);

  const groupedShots = useMemo(() => {
    if (!isGroupingEnabled) return { all: filteredShots };

    const groups: Record<number | string, Shot[]> = {};

    // Pre-populate groups with the relevant scenes to ensure headers show even if empty
    if (scenes && scenes.length > 0) {
      if (activeSceneTab === "all") {
        scenes.forEach((scene, idx) => {
          groups[String(scene.scene_id ?? `idx${idx}`)] = [];
        });
      } else {
        groups[activeSceneTab] = [];
      }
    }

    filteredShots.forEach((shot) => {
      const sceneKey =
        shot.scene_id === undefined || shot.scene_id === null
          ? "unassigned"
          : String(shot.scene_id);
      if (!groups[sceneKey]) {
        groups[sceneKey] = [];
      }
      groups[sceneKey].push(shot);
    });
    return groups;
  }, [filteredShots, isGroupingEnabled, scenes]);

  const hasActiveFilters =
    filterNoImages || filterNoVideos || !!filterCamera || !!filterText.trim();

  // Shots belonging to the currently selected scene tab (or all shots when
  // "All Scenes" / ungrouped) for continuous video preview
  const activeTabPreviewShots = useMemo(() => {
    if (isGroupingEnabled && activeSceneTab !== "all") {
      return shots.filter((s) => String(s.scene_id ?? -1) === activeSceneTab);
    }
    return shots;
  }, [shots, isGroupingEnabled, activeSceneTab]);

  const activeTabVideoCount = useMemo(
    () => extractPreviewClips(activeTabPreviewShots, scenes).length,
    [activeTabPreviewShots, scenes]
  );

  const openPreviewForCurrentTab = () => {
    if (isGroupingEnabled && activeSceneTab !== "all") {
      const scene = scenes?.find((sc) => String(sc.scene_id) === activeSceneTab) ?? null;
      const sceneNum = scene ? sceneDisplayNumber(scenes, scene.scene_id) : null;
      setPreviewConfig({
        title: sceneNum !== null ? `Scene ${sceneNum} Preview` : "Scene Preview",
        subtitle: scene?.location || undefined,
        shots: activeTabPreviewShots,
      });
    } else {
      setPreviewConfig({
        title: "All Scenes Preview",
        subtitle: `${scenes?.length ? `${scenes.length} scenes` : `${shots.length} shots`}`,
        shots: activeTabPreviewShots,
      });
    }
  };

  const openPreviewForScene = (sceneNum: number | null, scene: Scene | null, sceneShots: Shot[]) => {
    setPreviewConfig({
      title: sceneNum !== null ? `Scene ${sceneNum} Preview` : "Scene Preview",
      subtitle: scene?.location || undefined,
      shots: sceneShots,
    });
  };

  const toggleSelectAll = () => {
    if (selectedIndices.length === filteredShots.length) {
      setSelectedIndices([]);
    } else {
      setSelectedIndices(filteredShots.map((s) => s.index));
    }
  };

  const toggleSelectShot = (index: number, selected: boolean) => {
    if (selected) {
      setSelectedIndices((prev) => [...prev, index]);
    } else {
      setSelectedIndices((prev) => prev.filter((i) => i !== index));
    }
  };

  const isSceneSelected = (groupShots: Shot[]) => {
    if (groupShots.length === 0) return false;
    return groupShots.every((s) => selectedIndices.includes(s.index));
  };

  const isSceneIndeterminate = (groupShots: Shot[]) => {
    const selectedCount = groupShots.filter((s) =>
      selectedIndices.includes(s.index)
    ).length;
    return selectedCount > 0 && selectedCount < groupShots.length;
  };

  const toggleSelectScene = (groupShots: Shot[], selected: boolean) => {
    const shotIndices = groupShots.map((s) => s.index);
    if (selected) {
      setSelectedIndices((prev) => prev.filter((i) => !shotIndices.includes(i)));
    } else {
      setSelectedIndices((prev) => {
        const next = [...prev];
        shotIndices.forEach((idx) => {
          if (!next.includes(idx)) {
            next.push(idx);
          }
        });
        return next;
      });
    }
  };


  const handleBatchSubmit = useCallback(async () => {
    if (selectedIndices.length === 0 || !showBatchModal) return;

    const indicesToProcess = [...selectedIndices];
    const type = showBatchModal;

    // Close modal and clear selection immediately
    setShowBatchModal(null);
    setSelectedIndices([]);

    // Resolve the selected background style name to its prompt text (styles.json)
    const backgroundStyle = backgroundStyleOptions.find(
      (s) => s.name === batchBackgroundStyle
    )?.style;

    const actualIndicesQueued = indicesToProcess.filter(idx => {
      const shot = shots.find((s: any) => s.index === idx);
      if (!shot) return false;
      if (type === "image" && batchSkipImages && !!shot.image_path) {
        return false;
      }
      return true;
    });

    // Mark all selected shots as generating
    setGeneratingIndices((prev) => {
      const next = new Set(prev);
      actualIndicesQueued.forEach((i) => next.add(i));
      return next;
    });

    if (type === "both") {
      try {
        await api.batchGenerate(projectId, {
          shot_indices: indicesToProcess,
          regenerate_images: true,
          regenerate_videos: true,
          force_images: !batchSkipImages,
          force_videos: true,
          image_mode: imageMode,
          image_workflow: imageWorkflow,
          flow_model: imageMode === "flow" ? flowModel : undefined,
          video_mode: videoMode,
          video_workflow: videoWorkflow,
          queue_setting: queueSetting,
          append_image_prompt: appendImagePrompt === "default" ? undefined : appendImagePrompt,
          departure_prompt_override: batchUseDepartureOverride ? batchDeparturePrompt : undefined,
          then_prompt_override: batchUseThenOverride ? batchThenPrompt : undefined,
          resolution: resolution,
          gemini_mode: `${geminiModel}|${geminiThinking}`,
          gemini_model: geminiModel,
          gemini_thinking: geminiThinking,
          generate_soundfx: generateSoundFX,
          no_music: batchNoMusic,
          soundfx_workflow: generateSoundFX ? soundfxWorkflow : undefined,
          soundfx_prompt: generateSoundFX && batchSoundfxPrompt ? batchSoundfxPrompt : undefined,
          generate_music: generateMusic,
          music_mode: generateMusic ? musicMode : undefined,
          music_workflow: generateMusic && musicMode === "comfyui" ? musicWorkflow : undefined,
          music_prompt: generateMusic && batchMusicPrompt ? batchMusicPrompt : undefined,
          background_style: backgroundStyle || undefined,
        });
      } catch (error) {
        console.error("Failed to start batch both generation:", error);
      }
    } else if (type === "image") {
      try {
        await api.batchGenerate(projectId, {
          shot_indices: indicesToProcess,
          regenerate_images: true,
          regenerate_videos: false,
          force_images: !batchSkipImages,
          image_mode: imageMode,
          image_workflow: imageWorkflow,
          flow_model: imageMode === "flow" ? flowModel : undefined,
          then_prompt_override: batchUseThenOverride ? batchThenPrompt : undefined,
          gemini_mode: `${geminiModel}|${geminiThinking}`,
          gemini_model: geminiModel,
          gemini_thinking: geminiThinking,
          background_style: backgroundStyle || undefined,
        });
      } catch (error) {
        console.error("Failed to start batch image generation:", error);
      }
    } else if (type === "video") {
      try {
        await api.batchGenerate(projectId, {
          shot_indices: indicesToProcess,
          regenerate_images: false,
          regenerate_videos: true,
          force_videos: true,
          video_mode: videoMode,
          video_workflow: videoWorkflow,
          append_image_prompt: appendImagePrompt === "default" ? undefined : appendImagePrompt,
          departure_prompt_override: batchUseDepartureOverride ? batchDeparturePrompt : undefined,
          resolution: resolution,
          gemini_mode: `${geminiModel}|${geminiThinking}`,
          gemini_model: geminiModel,
          gemini_thinking: geminiThinking,
          generate_soundfx: generateSoundFX,
          no_music: batchNoMusic,
          soundfx_workflow: generateSoundFX ? soundfxWorkflow : undefined,
          soundfx_prompt: generateSoundFX && batchSoundfxPrompt ? batchSoundfxPrompt : undefined,
          generate_music: generateMusic,
          music_mode: generateMusic ? musicMode : undefined,
          music_workflow: generateMusic && musicMode === "comfyui" ? musicWorkflow : undefined,
          music_prompt: generateMusic && batchMusicPrompt ? batchMusicPrompt : undefined,
        });
      } catch (error) {
        console.error("Failed to start batch video generation:", error);
      }
    } else if (type === "narration") {
      try {
        // Collect unique scene_id labels from selected shots (skip unassigned)
        const sceneIndices = Array.from(new Set(
          shots
            .filter(s => indicesToProcess.includes(s.index))
            .map(s => s.scene_id)
            .filter((v): v is number | string => v !== undefined && v !== null)
        ));

        await api.batchGenerateNarration(projectId, sceneIndices, {
          tts_method: ttsMethod,
          voice: ttsVoice,
        });

        // Mark scenes as generating
        setGeneratingScenes(new Set(sceneIndices));
      } catch (error) {
        console.error("Failed to start batch narration generation:", error);
      }
    }

    // Modal cleanup - the actual progress will be tracked organically via the WebSocket state we implemented
    setShowBatchModal(null);
    setSelectedIndices([]);
    setGeneratingIndices(new Set()); // Fallback visual clear, websocket will fill valid ones
    setQueuedIndices(new Set(actualIndicesQueued));

    // We optionally fetch the latest data just in case
    queryClient.invalidateQueries({ queryKey: ["shots", projectId] });
    queryClient.invalidateQueries({ queryKey: ["project", projectId] });
  }, [
    selectedIndices,
    showBatchModal,
    projectId,
    imageMode,
    imageWorkflow,
    videoWorkflow,
    queryClient,
    batchSkipImages,
    batchBackgroundStyle,
    backgroundStyleOptions,
  ]);

  // Remove shots from queued status once the backend confirms they started generating
  useEffect(() => {
    if (Object.keys(shotProgress).length > 0) {
      setQueuedIndices((prev) => {
        const next = new Set(prev);
        let changed = false;
        // shotProgress is keyed by shot_id, so we need to iterate all shots to find matches
        shots.forEach((shot) => {
          const key = shot.id || shot.index.toString();
          if (shotProgress[key] !== undefined && next.has(shot.index)) {
            next.delete(shot.index);
            changed = true;
          }
        });
        return changed ? next : prev;
      });
    }
  }, [shotProgress, shots]);

  // Request the backend queue status on initial load/mount to hydrate the UI after a page refresh
  useEffect(() => {
    const fetchQueueStatus = async () => {
      try {
        const data = await api.getQueueStatus(projectId);
        if (data.queued_items) {
          const indices = data.queued_items
            .map((i: any) => i.shot_index)
            .filter((idx: any) => idx !== undefined && idx !== null);
          setQueuedIndices((prev) => new Set([...prev, ...indices]));
        }
        if (data.active_items) {
          const indices = data.active_items
            .map((i: any) => i.shot_index)
            .filter((idx: any) => idx !== undefined && idx !== null);
          setGeneratingIndices((prev) => new Set([...prev, ...indices]));
        }
      } catch (err) {
        console.error("Failed to fetch queue status:", err);
      }
    };
    fetchQueueStatus();
  }, [projectId]);

  const handleCancelAll = useCallback(async () => {
    try {
      await api.cancelGeneration(projectId);
      setGeneratingIndices(new Set());
      setQueuedIndices(new Set());
      queryClient.invalidateQueries({ queryKey: ["shots", projectId] });
      queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    } catch (error) {
      console.error("Failed to cancel generation:", error);
    }
  }, [projectId, queryClient]);

  const handleCancelShot = useCallback(
    async (shotIndex: number) => {
      try {
        await api.cancelShotGeneration(projectId, shotIndex);
      } catch (error) {
        console.error(`Failed to cancel shot ${shotIndex}:`, error);
      } finally {
        // Unconditionally clear local state when cancelling
        setGeneratingIndices((prev) => {
          const next = new Set(prev);
          next.delete(shotIndex);
          return next;
        });
        setQueuedIndices((prev) => {
          const next = new Set(prev);
          next.delete(shotIndex);
          return next;
        });

        queryClient.invalidateQueries({ queryKey: ["shots", projectId] });
      }
    },
    [projectId, queryClient],
  );

  const handleBatchMoveToScene = async () => {
    if (selectedIndices.length === 0 || targetMoveScene === null) return;

    try {
      // Create a map of updates
      const updatedShots = shots.map(shot => {
        if (selectedIndices.includes(shot.index)) {
          return { ...shot, scene_id: targetMoveScene };
        }
        return shot;
      });

      await updateShotsMutation.mutateAsync(updatedShots);
      setShowSceneMoveModal(false);
      setSelectedIndices([]);
      setTargetMoveScene(null);
    } catch (error) {
      console.error("Failed to batch move shots to scene:", error);
      toast.error("Failed to move shots. Please try again.");
    }
  };

  const handleDeleteShot = async (indexToRemove: number) => {
    if (
      !confirm(
        "Are you sure you want to delete this shot? This cannot be undone.",
      )
    )
      return;

    // Filter out the deleted shot
    const updatedShots = shots.filter((s) => s.index !== indexToRemove);

    // Re-index remaining shots cleanly 1..N
    const reindexedShots = updatedShots.map((s, idx) => ({
      ...s,
      index: idx + 1,
    }));

    try {
      await updateShotsMutation.mutateAsync(reindexedShots);
      toast.success("Shot deleted successfully", {
        description: `Shot ${indexToRemove} has been removed.`,
      });
    } catch (error) {
      console.error("Failed to delete shot:", error);
      toast.error("Failed to delete shot", {
        description: "Please try again.",
      });
    }
  };

  const handleInsertShot = async () => {
    if (!insertModalConfig) return;

    // Check if this is an FLFI2V project
    const isFlfi2vProject = shots.length > 0 && shots.some(s => s.is_flfi2v);

    // Build a clean default shot
    const defaultShot: Shot = {
      index: 0, // Temporarily 0, will be overwritten by re-indexing below
      image_prompt: newShotData.image_prompt || "",
      motion_prompt: newShotData.motion_prompt || "",
      video_prompt: newShotData.video_prompt || null,
      prompt_type: newShotData.prompt_type || undefined,
      camera: newShotData.camera || "static",
      narration: newShotData.narration || "",
      soundfx_prompt: newShotData.soundfx_prompt || undefined,
      duration: newShotData.duration ?? null,
      scene_id: newShotData.scene_id ?? null,
      batch_number: 1,
      image_generated: false,
      video_rendered: false,
      image_path: null,
      image_paths: [],
      video_path: null,
      video_paths: [],
      // FLFI2V fields - include if this is an FLFI2V project
      ...(isFlfi2vProject ? {
        is_flfi2v: true,
        character_id: newShotData.character_id || undefined,
        then_image_prompt: newShotData.then_image_prompt || undefined,
        now_image_prompt: newShotData.now_image_prompt || undefined,
        then_image_generated: false,
        now_image_generated: false,
        then_image_path: undefined,
        now_image_path: undefined,
        meeting_video_prompt: newShotData.meeting_video_prompt || undefined,
        departure_video_prompt: newShotData.departure_video_prompt || undefined,
        meeting_video_rendered: false,
        departure_video_rendered: false,
        meeting_video_path: undefined,
        departure_video_path: undefined,
      } : {}),
    };

    // Slice the array and insert exactly at position
    const pos = insertModalConfig.position;
    const newShotsList = [
      ...shots.slice(0, pos),
      defaultShot,
      ...shots.slice(pos),
    ];

    // Re-index cleanly 1..N
    const reindexedShots = newShotsList.map((s, idx) => ({
      ...s,
      index: idx + 1,
    }));

    try {
      await updateShotsMutation.mutateAsync(reindexedShots);
      setInsertModalConfig(null);
      setNewShotData({
        image_prompt: "",
        motion_prompt: "",
        video_prompt: "",
        prompt_type: undefined,
        camera: "static",
        narration: "",
        soundfx_prompt: "",
        duration: 5,
        scene_id: undefined,
        character_id: undefined,
        then_image_prompt: undefined,
        now_image_prompt: undefined,
        meeting_video_prompt: undefined,
        departure_video_prompt: undefined,
      });
      toast.success("Shot added successfully", {
        description: `New shot has been inserted at position ${pos + 1}.`,
      });
    } catch (error) {
      console.error("Failed to insert shot:", error);
      toast.error("Failed to insert shot", {
        description: "Please try again.",
      });
    }
  };

  return (
    <div className="relative">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 mb-4">
        {/* Bulk Selection Toggle */}
        <div className="flex items-center gap-2">
          <button
            onClick={toggleSelectAll}
            className={cn(
              "flex items-center gap-1.5 text-sm px-3 py-1.5 border rounded-md transition-colors shadow-sm",
              selectedIndices.length === filteredShots.length && filteredShots.length > 0
               ? "bg-primary text-primary-foreground border-primary hover:bg-primary/90"
               : "bg-background hover:bg-muted text-foreground"
            )}
            title={selectedIndices.length === filteredShots.length ? "Deselect All" : "Select All"}
          >
            {selectedIndices.length === filteredShots.length && filteredShots.length > 0 ? (
              <CheckSquare className="w-4 h-4" />
            ) : (
              <Square className="w-4 h-4 text-muted-foreground" />
            )}
            <span className="font-medium whitespace-nowrap">
               Select All
            </span>
          </button>
          
          {selectedIndices.length > 0 && (
            <span className="text-xs text-muted-foreground font-medium bg-muted px-2 py-1 rounded-md">
              {selectedIndices.length} Selected
            </span>
          )}
        </div>

        {/* View Switchers */}
        <div className="flex items-center gap-1 bg-muted/40 p-1 border rounded-lg shadow-sm">
          <button
            onClick={() => setViewModeOverride("image")}
            className={cn("flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-md transition-all", viewModeOverride === "image" ? "bg-background text-blue-600 shadow-sm ring-1 ring-border" : "text-muted-foreground hover:text-foreground")}
            title="Switch all shots to image gallery view"
          >
            <ImageIcon className="w-4 h-4" />
            Images
          </button>
          <button
            onClick={() => setViewModeOverride("video")}
             className={cn("flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-md transition-all", viewModeOverride === "video" ? "bg-background text-purple-600 shadow-sm ring-1 ring-border" : "text-muted-foreground hover:text-foreground")}
            title="Switch all shots to video gallery view"
          >
            <Video className="w-4 h-4" />
            Videos
          </button>
          {viewModeOverride && (
             <button
               onClick={() => setViewModeOverride(null)}
               className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground px-2 py-1.5 ml-1"
               title="Clear view override"
             >
               <X className="w-3.5 h-3.5" />
             </button>
          )}
        </div>

        {/* Preview button when scene tabs are hidden (ungrouped / no scenes) */}
        {(!isGroupingEnabled || !scenes || scenes.length === 0) && (
          <button
            onClick={openPreviewForCurrentTab}
            disabled={activeTabVideoCount === 0}
            className="flex items-center gap-1.5 text-sm px-3 py-1.5 border border-purple-500/40 text-purple-600 dark:text-purple-400 bg-purple-500/5 rounded-md hover:bg-purple-500/15 transition-colors shadow-sm disabled:opacity-40 disabled:pointer-events-none"
            title={
              activeTabVideoCount > 0
                ? `Play ${activeTabVideoCount} rendered shot video${activeTabVideoCount === 1 ? "" : "s"} continuously`
                : "No rendered shot videos to preview yet"
            }
          >
            <Play className="w-4 h-4 fill-current" />
            Preview{activeTabVideoCount > 0 ? ` (${activeTabVideoCount})` : ""}
          </button>
        )}

        {/* Add Shot */}
        <button
          onClick={() => openInsertModal(shots.length)}
          className="flex items-center gap-1.5 text-sm px-3 py-1.5 border border-primary/40 text-primary bg-primary/5 rounded-md hover:bg-primary/10 transition-colors shadow-sm ml-auto"
          title="Add a new shot at the end"
        >
          <Plus className="w-4 h-4" />
          Add Shot
        </button>

        {(generatingIndices.size > 0 ||
          Object.keys(shotProgress).length > 0) && (
            <button
              onClick={handleCancelAll}
              className="flex items-center gap-1.5 text-sm px-3 py-1.5 border border-red-300 text-red-600 rounded-md hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors ml-auto"
            >
              <XCircle className="w-4 h-4" />
              Cancel All Generation
            </button>
          )}
      </div>

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center gap-2 mb-4 p-3 bg-muted/40 rounded-lg border">
        <Filter className="w-4 h-4 text-muted-foreground shrink-0" />

        <button
          onClick={() => setFilterNoImages((v) => !v)}
          className={cn(
            "flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-full border transition-colors",
            filterNoImages
              ? "bg-orange-100 border-orange-300 text-orange-700 dark:bg-orange-900/30 dark:border-orange-700 dark:text-orange-400"
              : "hover:bg-muted",
          )}
        >
          <ImageIcon className="w-3 h-3" />
          No Images
        </button>

        <button
          onClick={() => setFilterNoVideos((v) => !v)}
          className={cn(
            "flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-full border transition-colors",
            filterNoVideos
              ? "bg-purple-100 border-purple-300 text-purple-700 dark:bg-purple-900/30 dark:border-purple-700 dark:text-purple-400"
              : "hover:bg-muted",
          )}
        >
          <Video className="w-3 h-3" />
          No Videos
        </button>

        <Select
          value={filterCamera}
          onValueChange={(val) => setFilterCamera(val === "all" ? "" : val)}
        >
          <SelectTrigger className="w-[140px] h-8 text-xs rounded-full bg-background border">
            <SelectValue placeholder="All Cameras" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Cameras</SelectItem>
            {cameraOptions.map((cam) => (
              <SelectItem key={cam} value={cam}>
                {cam}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <div className="relative flex-1 min-w-[180px]">
          <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-muted-foreground" />
          <Input
            type="text"
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
            placeholder="Search prompts & narration..."
            className="pl-8 h-8 text-xs rounded-full"
          />
        </div>

        {hasActiveFilters && (
          <button
            onClick={() => {
              setFilterNoImages(false);
              setFilterNoVideos(false);
              setFilterCamera("");
              setFilterText("");
            }}
            className="flex items-center gap-1 text-xs px-2.5 py-1.5 rounded-full border text-red-600 hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors"
          >
            <X className="w-3 h-3" />
            Clear
          </button>
        )}

        <span className="text-xs text-muted-foreground ml-auto">
          {filteredShots.length} of {shots.length} shots
        </span>
      </div>

      {/* Floating Bulk Actions Bar */}
      <div
        className={cn(
          "fixed bottom-6 left-1/2 -translate-x-1/2 z-50 bg-background border shadow-lg rounded-full px-6 py-3 flex items-center gap-4 transition-all duration-300",
          selectedIndices.length > 0
            ? "translate-y-0 opacity-100"
            : "translate-y-16 opacity-0 pointer-events-none",
        )}
      >
        <span className="text-sm font-medium border-r pr-4">
          {selectedIndices.length} shots selected
        </span>
        <button
          onClick={() => setShowBatchModal("image")}
          className="flex items-center gap-2 text-sm px-3 py-1.5 hover:bg-muted rounded-md transition-colors"
        >
          <ImageIcon className="w-4 h-4 text-blue-500" />
          Generate Images
        </button>
        <button
          onClick={() => setShowBatchModal("video")}
          className="flex items-center gap-2 text-sm px-3 py-1.5 hover:bg-muted rounded-md transition-colors"
        >
          <Video className="w-4 h-4 text-purple-500" />
          Generate Videos
        </button>
        <button
          onClick={() => setShowBatchModal("both")}
          className="flex items-center gap-2 text-sm px-3 py-1.5 hover:bg-muted rounded-md transition-colors"
        >
          <RotateCw className="w-4 h-4 text-green-500" />
          Both (Images + Videos)
        </button>
        <button
          onClick={() => setShowSceneMoveModal(true)}
          className="flex items-center gap-2 text-sm px-3 py-1.5 hover:bg-muted rounded-md transition-colors"
        >
          <Layers className="w-4 h-4 text-orange-500" />
          Move to Scene
        </button>
        <button
          onClick={() => setShowBatchModal("narration")}
          className="flex items-center gap-2 text-sm px-3 py-1.5 hover:bg-muted rounded-md transition-colors"
        >
          <Mic className="w-4 h-4 text-pink-500" />
          Generate Narration
        </button>
        <button
          onClick={() => setSelectedIndices([])}
          className="ml-2 p-1.5 hover:bg-muted rounded-full text-muted-foreground"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Scene Tabs (only if grouping enabled) */}
      {isGroupingEnabled && scenes && (
        <div className="flex flex-wrap items-center gap-1 mb-6 p-1 bg-muted/30 rounded-lg border">
          <button
            onClick={() => setActiveSceneTab("all")}
            className={cn(
              "px-4 py-1.5 text-sm rounded-md transition-all font-medium border",
              activeSceneTab === "all"
                ? "bg-white dark:bg-muted shadow-sm text-primary border-border"
                : "text-muted-foreground hover:bg-muted/50 border-transparent"
            )}
          >
            All Scenes
          </button>
          {scenes.map((scene, idx) => {
            const tabKey = String(scene.scene_id ?? `idx${idx}`);
            return (
              <button
                key={tabKey}
                onClick={() => setActiveSceneTab(tabKey)}
                className={cn(
                  "px-4 py-1.5 text-sm rounded-md transition-all font-medium border",
                  activeSceneTab === tabKey
                    ? "bg-white dark:bg-muted shadow-sm text-primary border-border"
                    : "text-muted-foreground hover:bg-muted/50 border-transparent"
                )}
              >
                Scene {idx + 1}
              </button>
            );
          })}
          <button
            onClick={openPreviewForCurrentTab}
            disabled={activeTabVideoCount === 0}
            className="ml-auto flex items-center gap-1.5 px-3.5 py-1.5 text-sm font-semibold rounded-md bg-purple-600 hover:bg-purple-500 text-white shadow-sm transition-colors disabled:opacity-40 disabled:pointer-events-none"
            title={
              activeTabVideoCount > 0
                ? activeSceneTab === "all"
                  ? `Play all ${activeTabVideoCount} rendered shot videos continuously`
                  : `Play Scene ${activeSceneTab}'s ${activeTabVideoCount} rendered shot video${activeTabVideoCount === 1 ? "" : "s"} continuously`
                : "No rendered shot videos in this selection yet"
            }
          >
            <Play className="w-3.5 h-3.5 fill-current" />
            {activeSceneTab === "all"
              ? `Preview All (${activeTabVideoCount})`
              : `Preview Scene ${activeSceneTab} (${activeTabVideoCount})`}
          </button>
        </div>
      )}

      {/* Grid */}
      <DndContext
        sensors={sensors}
        collisionDetection={closestCenter}
        onDragEnd={handleDragEnd}
        modifiers={[restrictToParentElement]}
      >
        <div className="space-y-8">
          {Object.entries(groupedShots).map(([sceneIdxStr, groupShots]) => {
            const isUnassigned = sceneIdxStr === "unassigned" || sceneIdxStr === "all" || sceneIdxStr === "null";
            const scene =
              !isUnassigned && scenes
                ? scenes.find((sc) => String(sc.scene_id) === sceneIdxStr) ?? null
                : null;
            const sceneNum = scene && scenes ? sceneDisplayNumber(scenes, scene.scene_id) : null;

            return (
              <div key={sceneIdxStr} className="space-y-4">
                {isGroupingEnabled && (
                  <div className="flex flex-col gap-3 pb-4 border-b">
                    <div className="flex items-start justify-between">
                      <div className="flex items-start gap-3">
                        <button
                          onClick={() => toggleSelectScene(groupShots, isSceneSelected(groupShots))}
                          className={cn(
                            "flex items-center gap-1.5 text-sm p-1 hover:bg-muted rounded transition-colors mt-0.5",
                            isSceneSelected(groupShots) ? "text-primary" : "text-muted-foreground"
                          )}
                          title={isSceneSelected(groupShots) ? "Deselect Scene" : "Select Scene"}
                        >
                          {isSceneSelected(groupShots) ? (
                            <CheckSquare className="w-4 h-4" />
                          ) : isSceneIndeterminate(groupShots) ? (
                            <div className="w-4 h-4 border border-input rounded flex items-center justify-center">
                              <div className="w-2 h-0.5 bg-primary" />
                            </div>
                          ) : (
                            <Square className="w-4 h-4" />
                          )}
                        </button>
                        <span className="bg-purple-100 dark:bg-purple-900/40 text-purple-700 dark:text-purple-300 px-2.5 py-1 rounded text-xs font-bold uppercase tracking-wider whitespace-nowrap shrink-0">
                          {sceneNum !== null ? `Scene ${sceneNum}` : "Unmatched Shots"}
                        </span>

                        {scene && (
                          <div className="flex flex-col gap-1">
                            <h3 className="text-xl font-bold tracking-tight">
                              {scene.location}
                            </h3>
                            {sceneNum !== null && sceneProgress[sceneIdxStr] !== undefined && (
                              <div className="flex items-center gap-2 mt-1">
                                <div className="w-24 h-1 bg-pink-100 rounded-full overflow-hidden">
                                  <div
                                    className="h-full bg-pink-500 transition-all"
                                    style={{ width: `${sceneProgress[sceneIdxStr]}%` }}
                                  />
                                </div>
                                <span className="text-[10px] text-pink-600 font-medium">
                                  Narration: {Math.round(sceneProgress[sceneIdxStr])}%
                                </span>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                      {scene && (
                        <div className="flex items-center gap-1.5 shrink-0">
                          {(() => {
                            const sceneVideoCount = extractPreviewClips(groupShots, scenes).length;
                            return (
                              <Button
                                variant="outline"
                                size="sm"
                                disabled={sceneVideoCount === 0}
                                onClick={() =>
                                  scene !== null && openPreviewForScene(sceneNum, scene, groupShots)
                                }
                                className="h-8 gap-1.5 text-xs border-purple-500/30 text-purple-600 dark:text-purple-400 hover:bg-purple-500/10"
                                title={
                                  sceneVideoCount > 0
                                    ? `Preview ${sceneVideoCount} rendered video${sceneVideoCount === 1 ? "" : "s"} in Scene ${sceneNum ?? ""}`
                                    : "No rendered videos in this scene yet"
                                }
                              >
                                <Play className="w-3.5 h-3.5 fill-current" />
                                Preview ({sceneVideoCount})
                              </Button>
                            );
                          })()}
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => scene !== null && toggleSceneExpansion(sceneIdxStr)}
                            className="h-8 gap-1.5 text-muted-foreground hover:text-primary"
                          >
                            {scene !== null && expandedScenes[sceneIdxStr] ? (
                              <>
                                <ChevronDown className="w-4 h-4" />
                                <span className="text-xs">Less Detail</span>
                              </>
                            ) : (
                              <>
                                <ChevronRight className="w-4 h-4" />
                                <span className="text-xs">More Detail</span>
                              </>
                            )}
                          </Button>
                        </div>
                      )}
                    </div>

                    {scene && (
                      <div className="space-y-3">
                        <p className={cn(
                          "text-sm text-muted-foreground italic leading-relaxed",
                          !expandedScenes[sceneIdxStr] && "line-clamp-1"
                        )}>
                          {scene.action}
                        </p>

                        {scene !== null && expandedScenes[sceneIdxStr] && (
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-4 p-4 bg-muted/20 rounded-xl border border-border/50 animate-in fade-in slide-in-from-top-2 duration-300">
                            <div className="space-y-1">
                              <span className="text-[10px] font-bold uppercase text-muted-foreground tracking-widest flex items-center gap-1.5">
                                <Info className="w-3 h-3" /> Characters
                              </span>
                              <p className="text-sm font-medium">{scene.characters || "None specified"}</p>
                            </div>
                            <div className="space-y-1">
                              <span className="text-[10px] font-bold uppercase text-muted-foreground tracking-widest flex items-center gap-1.5">
                                <Info className="w-3 h-3" /> Emotion
                              </span>
                              <p className="text-sm font-medium capitalize">{scene.emotion || "Neutral"}</p>
                            </div>
                            <div className="col-span-full space-y-1">
                              <span className="text-[10px] font-bold uppercase text-muted-foreground tracking-widest flex items-center gap-1.5">
                                <Info className="w-3 h-3" /> Narration
                              </span>
                              <p className="text-sm leading-relaxed bg-background/50 p-2.5 rounded-lg border italic">
                                "{scene.narration || "No narration for this scene."}"
                              </p>
                            </div>
                            {scene.scene_duration && (
                              <div className="col-span-full pt-2 flex items-center gap-2 text-xs text-muted-foreground">
                                <Clock className="w-3.5 h-3.5" />
                                <span>Estimated Duration: <strong>{scene.scene_duration}s</strong></span>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}

                <SortableContext
                  items={groupShots.map(s => s.index)}
                  strategy={rectSortingStrategy}
                >
                  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                    {groupShots.map((shot) => {
                      const progressKey = shot.id || shot.index.toString();
                      const isCurrentlyGenerating =
                        generatingIndices.has(shot.index) ||
                        shotProgress[progressKey] !== undefined;
                      const isCurrentlyQueued =
                        queuedIndices.has(shot.index) && !isCurrentlyGenerating;
                      return (
                        <ShotCard
                          key={progressKey}
                          shot={shot}
                          projectId={projectId}
                          aspectRatio={aspectRatio}
                          selectable={true}
                          selected={selectedIndices.includes(shot.index)}
                          onSelectChange={(selected: boolean) =>
                            toggleSelectShot(shot.index, selected)
                          }
                          isGenerating={isCurrentlyGenerating}
                          isQueued={isCurrentlyQueued}
                          progress={shotProgress[progressKey]}
                          onCancel={
                            isCurrentlyGenerating || isCurrentlyQueued
                              ? () => handleCancelShot(shot.index)
                              : undefined
                          }
                          onInsertBefore={() =>
                            openInsertModal(shot.index - 1, shot.scene_id)
                          }
                          onInsertAfter={() =>
                            openInsertModal(shot.index, shot.scene_id)
                          }
                          onDelete={() => handleDeleteShot(shot.index)}
                          viewModeOverride={viewModeOverride}
                          scenes={scenes}
                          characters={characters}
                          props={storyProps}
                        />
                      );
                    })}
                  </div>
                </SortableContext>
              </div>
            );
          })}
        </div>
      </DndContext>

      {shots.length === 0 && (
        <div className="text-center py-12 text-muted-foreground">
          No shots yet. Add your first shot manually, or use "Re-plan Shots" to
          generate them from the story.
        </div>
      )}

      <div className="mt-8 flex justify-center">
        <button
          onClick={() => openInsertModal(shots.length)}
          className="flex items-center gap-2 px-6 py-3 border-2 border-dashed rounded-lg hover:border-primary/50 hover:bg-muted/50 transition-colors text-muted-foreground hover:text-foreground"
        >
          <Plus className="w-5 h-5" />
          Add Shot to End
        </button>
      </div>

      {/* Insert Shot Modal Overlay */}
      {
        insertModalConfig && (
          <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4">
            <div className="bg-background rounded-lg shadow-xl max-w-2xl w-full p-6 relative max-h-[90vh] overflow-y-auto">
              <button
                onClick={() => setInsertModalConfig(null)}
                className="absolute top-4 right-4 text-muted-foreground hover:text-foreground"
              >
                <X className="w-5 h-5" />
              </button>

              <h2 className="text-xl font-semibold mb-6">
                Insert New Shot at Position {insertModalConfig.position + 1}
              </h2>

              <div className="space-y-4">
                {/* FLFI2V Indicator */}
                {shots.length > 0 && shots.some(s => s.is_flfi2v) && (
                  <div className="bg-purple-50 dark:bg-purple-900/20 border border-purple-200 dark:border-purple-800 rounded-lg p-3 mb-4">
                    <div className="flex items-center gap-2">
                      <span className="text-[10px] bg-gradient-to-r from-purple-500 to-pink-500 text-white px-2 py-0.5 rounded-full font-bold">
                        FLFI2V MODE
                      </span>
                      <span className="text-sm text-purple-700 dark:text-purple-300">
                        This is a ThenVsNow project - FLFI2V fields will be included
                      </span>
                    </div>
                  </div>
                )}

                <div>
                  <label className="block text-sm font-medium mb-1">
                    Image Prompt
                  </label>
                  <Textarea
                    value={newShotData.image_prompt}
                    onChange={(e) =>
                      setNewShotData({
                        ...newShotData,
                        image_prompt: e.target.value,
                      })
                    }
                    className="min-h-[120px]"
                    placeholder="Describe the initial visual frame of the shot..."
                  />
                </div>

                {/* FLFI2V: THEN Image Prompt */}
                {shots.length > 0 && shots.some(s => s.is_flfi2v) && (
                  <div>
                    <label className="block text-sm font-medium mb-1 text-purple-700 dark:text-purple-300">
                      THEN Image Prompt (Original Appearance)
                    </label>
                    <Textarea
                      value={newShotData.then_image_prompt || ""}
                      onChange={(e) =>
                        setNewShotData({
                          ...newShotData,
                          then_image_prompt: e.target.value,
                        })
                      }
                      className="min-h-[80px]"
                      placeholder="Describe the character's original/THEN appearance..."
                    />
                  </div>
                )}

                {/* FLFI2V: NOW Image Prompt */}
                {shots.length > 0 && shots.some(s => s.is_flfi2v) && (
                  <div>
                    <label className="block text-sm font-medium mb-1 text-pink-700 dark:text-pink-300">
                      NOW Image Prompt (Current Appearance)
                    </label>
                    <Textarea
                      value={newShotData.now_image_prompt || ""}
                      onChange={(e) =>
                        setNewShotData({
                          ...newShotData,
                          now_image_prompt: e.target.value,
                        })
                      }
                      className="min-h-[80px]"
                      placeholder="Describe the character's current/NOW appearance..."
                    />
                  </div>
                )}

                <div>
                  <label className="block text-sm font-medium mb-1">
                    Motion Prompt
                  </label>
                  <Textarea
                    value={newShotData.motion_prompt}
                    onChange={(e) =>
                      setNewShotData({
                        ...newShotData,
                        motion_prompt: e.target.value,
                      })
                    }
                    className="min-h-[80px]"
                    placeholder="Describe the motion/video prompt..."
                  />
                </div>

                {/* FLFI2V: Meeting Video Prompt */}
                {shots.length > 0 && shots.some(s => s.is_flfi2v) && (
                  <div>
                    <label className="block text-sm font-medium mb-1 text-purple-700 dark:text-purple-300">
                      Meeting Video Prompt
                    </label>
                    <Textarea
                      value={newShotData.meeting_video_prompt || ""}
                      onChange={(e) =>
                        setNewShotData({
                          ...newShotData,
                          meeting_video_prompt: e.target.value,
                        })
                      }
                      className="min-h-[80px]"
                      placeholder="Describe the meeting video motion..."
                    />
                  </div>
                )}

                {/* FLFI2V: Departure Video Prompt */}
                {shots.length > 0 && shots.some(s => s.is_flfi2v) && (
                  <div>
                    <label className="block text-sm font-medium mb-1 text-pink-700 dark:text-pink-300">
                      Departure Video Prompt
                    </label>
                    <Textarea
                      value={newShotData.departure_video_prompt || ""}
                      onChange={(e) =>
                        setNewShotData({
                          ...newShotData,
                          departure_video_prompt: e.target.value,
                        })
                      }
                      className="min-h-[80px]"
                      placeholder="Describe the departure/transitional video motion..."
                    />
                  </div>
                )}

                {/* FLFI2V: Character ID */}
                {shots.length > 0 && shots.some(s => s.is_flfi2v) && (
                  <div>
                    <label className="block text-sm font-medium mb-1">
                      Character ID (Optional)
                    </label>
                    <Input
                      type="text"
                      value={newShotData.character_id || ""}
                      onChange={(e) =>
                        setNewShotData({
                          ...newShotData,
                          character_id: e.target.value,
                        })
                      }
                      placeholder="e.g., char_000, char_001..."
                    />
                    <p className="text-xs text-muted-foreground mt-1">
                      Assign this shot to a character (leave empty to auto-assign)
                    </p>
                  </div>
                )}

                {/* Scene + Duration */}
                <div className="grid grid-cols-2 gap-4">
                  {scenes && scenes.length > 0 && (
                    <div>
                      <label className="block text-sm font-medium mb-1">
                        Scene
                      </label>
                      <Select
                        value={
                          newShotData.scene_id !== undefined &&
                          newShotData.scene_id !== null
                            ? newShotData.scene_id.toString()
                            : "null"
                        }
                        onValueChange={(val) =>
                          setNewShotData({
                            ...newShotData,
                            scene_id: val === "null" ? null : val,
                          })
                        }
                      >
                        <SelectTrigger>
                          <SelectValue placeholder="Select Scene" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="null">None (Unassigned)</SelectItem>
                          {scenes.map((scene, idx) => (
                            <SelectItem
                              key={String(scene.scene_id ?? `idx${idx}`)}
                              value={String(scene.scene_id ?? `idx${idx}`)}
                            >
                              Scene {idx + 1}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                  )}
                  <div>
                    <label className="block text-sm font-medium mb-1">
                      Clip Duration (1-15s)
                    </label>
                    <Input
                      type="number"
                      value={newShotData.duration ?? ""}
                      onChange={(e) =>
                        setNewShotData({
                          ...newShotData,
                          duration: e.target.value
                            ? parseFloat(e.target.value)
                            : null,
                        })
                      }
                      min="1"
                      max="15"
                      step="0.5"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-sm font-medium mb-1">
                    Video Prompt (MiniMax H3 - timestamped)
                  </label>
                  <Textarea
                    value={newShotData.video_prompt || ""}
                    onChange={(e) =>
                      setNewShotData({
                        ...newShotData,
                        video_prompt: e.target.value,
                      })
                    }
                    placeholder="Detailed timestamped video prompt (integrated_multimodal_description / overall_soundscape / non_diegetic_music)"
                    className="min-h-[120px] font-mono text-xs"
                  />
                  <label className="block text-xs text-muted-foreground mt-2 mb-1">
                    Prompt Override
                  </label>
                  <select
                    value={newShotData.prompt_type ?? ""}
                    onChange={(e) =>
                      setNewShotData({
                        ...newShotData,
                        prompt_type: (e.target.value || null) as
                          | "motion"
                          | "video"
                          | null,
                      })
                    }
                    className="w-full text-sm border rounded-md px-2 py-1.5 bg-background"
                  >
                    <option value="">Project default</option>
                    <option value="video">Video Prompt</option>
                    <option value="motion">Motion Prompt</option>
                  </select>
                </div>

                <div>
                  <label className="block text-sm font-medium mb-1">
                    Camera Movement
                  </label>
                  <Input
                    type="text"
                    value={newShotData.camera}
                    onChange={(e) =>
                      setNewShotData({ ...newShotData, camera: e.target.value })
                    }
                    placeholder="e.g. static, pan right, zoom in..."
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium mb-1">
                    Narration (Optional)
                  </label>
                  <Textarea
                    value={newShotData.narration}
                    onChange={(e) =>
                      setNewShotData({
                        ...newShotData,
                        narration: e.target.value,
                      })
                    }
                    className="min-h-[60px]"
                    placeholder="Voiceover narration for this section..."
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium mb-1">
                    Sound FX Prompt (Optional)
                  </label>
                  <Textarea
                    value={newShotData.soundfx_prompt || ""}
                    onChange={(e) =>
                      setNewShotData({
                        ...newShotData,
                        soundfx_prompt: e.target.value,
                      })
                    }
                    className="min-h-[60px]"
                    placeholder="Describe sounds: wind, footsteps, crowd..."
                  />
                  <p className="text-xs text-muted-foreground mt-1">
                    Visible cues from motion prompt will be used if left blank.
                  </p>
                </div>
              </div>

              <div className="mt-8 flex justify-end gap-3">
                <Button
                  variant="outline"
                  onClick={() => setInsertModalConfig(null)}
                >
                  Cancel
                </Button>
                <Button
                  onClick={handleInsertShot}
                  disabled={
                    updateShotsMutation.isPending ||
                    (!newShotData.image_prompt && !newShotData.motion_prompt)
                  }
                >
                  {updateShotsMutation.isPending ? "Inserting..." : "Insert Shot"}
                </Button>
              </div>
            </div>
          </div>
        )
      }

      {/* Batch Modal Overlay */}
      {
        showBatchModal && (
          <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4">
            <div className="bg-background rounded-lg shadow-xl max-w-md w-full p-6 relative">
              <button
                onClick={() => setShowBatchModal(null)}
                className="absolute top-4 right-4 text-muted-foreground hover:text-foreground"
              >
                <X className="w-5 h-5" />
              </button>

              <h2 className="text-xl font-semibold mb-6">
                Batch Generate{" "}
                {showBatchModal === "image"
                  ? "Images"
                  : showBatchModal === "video"
                    ? "Videos"
                    : "Images + Videos"}{" "}
                ({selectedIndices.length} shots)
              </h2>

              {(showBatchModal === "image" || showBatchModal === "both") && (
                <div className="space-y-4">
                  {(showBatchModal === "both" || showBatchModal === "image") && (
                    <div className="flex items-center gap-2 p-3 bg-muted/50 rounded-md border text-sm mb-3">
                      <input
                        type="checkbox"
                        id="skip-existing"
                        checked={batchSkipImages}
                        onChange={(e) => setBatchSkipImages(e.target.checked)}
                        className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer accent-primary"
                      />
                      <label
                        htmlFor="skip-existing"
                        className="font-medium cursor-pointer"
                      >
                        Skip generating images if they already exist
                      </label>
                    </div>
                  )}

                  {isR2V && (
                    <div className="mb-3">
                      <label className="block text-sm font-medium mb-1">
                        Background Style
                      </label>
                      <Select
                        value={batchBackgroundStyle}
                        onValueChange={(val) => setBatchBackgroundStyle(val)}
                      >
                        <SelectTrigger className="w-full">
                          <SelectValue placeholder="None (story default)" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="none">None (story default)</SelectItem>
                          {backgroundStyleOptions.map((s) => (
                            <SelectItem key={s.name} value={s.name}>
                              {s.name}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                      <p className="text-xs text-muted-foreground mt-1">
                        Appended to the end of missing background-sheet prompts
                      </p>
                    </div>
                  )}

                  {showBatchModal === "both" && (
                    <div className="mt-3">
                      <label className="block text-sm font-medium mb-1">
                        Queue Setting
                      </label>
                      <Select
                        value={queueSetting}
                        onValueChange={(val) => setQueueSetting(val)}
                      >
                        <SelectTrigger className="w-full">
                          <SelectValue placeholder="Select Queue Setting" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="all_images_then_videos">
                            All Images then Videos
                          </SelectItem>
                          <SelectItem value="image_then_video">
                            Image then Video
                          </SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  )}

                  <div>
                    <label className="block text-sm font-medium mb-1">
                      Image Generation Mode
                    </label>
                    <Select
                      value={imageMode}
                      onValueChange={(val) => setImageMode(val)}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Select Mode" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="comfyui">ComfyUI (Local)</SelectItem>
                        <SelectItem value="gemini">Gemini (Cloud)</SelectItem>
                        <SelectItem value="geminiweb">
                          GeminiWeb - Gemini Web (Browser)
                        </SelectItem>
                        <SelectItem value="flow">
                          Flow - Google Flow (Browser)
                        </SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  {imageMode === "flow" && (
                    <div className="rounded-md border border-border/50 p-3 space-y-1.5 text-xs">
                      <div>
                        <label className="block text-xs font-medium text-muted-foreground mb-1">
                          Flow Model
                        </label>
                        <Select
                          value={flowModel}
                          onValueChange={(val) => setFlowModel(val)}
                        >
                          <SelectTrigger>
                            <SelectValue placeholder="Select Flow Model" />
                          </SelectTrigger>
                          <SelectContent>
                            {FLOW_MODELS.map((m) => (
                              <SelectItem key={m.value} value={m.value}>{m.label}</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-muted-foreground">Outputs</span>
                        <span className="font-medium">
                          {globalConfig?.flow_image_outputs || "x1"}
                        </span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-muted-foreground">Director Mode</span>
                        <span className="font-medium">Off (default)</span>
                      </div>
                      <p className="text-[10px] text-muted-foreground pt-1">
                        Runs on flow.google.com in your browser. Defaults to{" "}
                        {DEFAULT_FLOW_MODEL}; the Configuration page sets the
                        fallback.
                      </p>
                    </div>
                  )}

                  {imageMode === "geminiweb" && (
                    <>
                      <div>
                        <label className="block text-sm font-medium mb-1">
                          Gemini Model
                        </label>
                        <Select
                          value={geminiModel}
                          onValueChange={(val) => {
                            setGeminiModel(val);
                            localStorage.setItem(`gemini_model_${projectId}`, val);
                          }}
                        >
                          <SelectTrigger>
                            <SelectValue placeholder="Select Gemini Model" />
                          </SelectTrigger>
                          <SelectContent>
                            {GEMINI_MODELS.map((m) => (
                              <SelectItem key={m.value} value={m.value}>{m.label}</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                      <div>
                        <label className="block text-sm font-medium mb-1">
                          Extended Thinking
                        </label>
                        <Select
                          value={geminiThinking}
                          onValueChange={(val) => {
                            setGeminiThinking(val);
                            localStorage.setItem(`gemini_thinking_${projectId}`, val);
                          }}
                        >
                          <SelectTrigger>
                            <SelectValue placeholder="Select Thinking Level" />
                          </SelectTrigger>
                          <SelectContent>
                            {GEMINI_THINKING.map((t) => (
                              <SelectItem key={t.value} value={t.value}>{t.label}</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                    </>
                  )}

                  {imageMode === "comfyui" && (
                    <div>
                      <label className="block text-sm font-medium mb-1">
                        ComfyUI Workflow
                      </label>
                      <Select
                        value={imageWorkflow}
                        onValueChange={(val) => setImageWorkflow(val)}
                      >
                        <SelectTrigger>
                          <SelectValue placeholder="Select Workflow" />
                        </SelectTrigger>
                        <SelectContent>
                          {globalConfig?.available_image_workflows?.map((wf) => (
                            <SelectItem key={wf} value={wf}>
                              {wf.replace(/_/g, " ").replace(/\b\w/g, (l) => l.toUpperCase())}
                            </SelectItem>
                          )) || (
                              <>
                                <SelectItem value="flux2">Flux 2</SelectItem>
                                <SelectItem value="flux">Flux</SelectItem>
                                <SelectItem value="sdxl">SDXL</SelectItem>
                                <SelectItem value="default">Default</SelectItem>
                              </>
                            )}
                        </SelectContent>
                      </Select>
                    </div>
                  )}

                  {/* Then Prompt Override Section — ONLY for FLFI2V projects */}
                  {shots.some(s => s.is_flfi2v) && (
                    <div className="space-y-4 pt-4 border-t">
                      <div className="flex items-center gap-2">
                        <input
                          type="checkbox"
                          id="batch-then-override"
                          checked={batchUseThenOverride}
                          onChange={(e) => {
                            const checked = e.target.checked;
                            setBatchUseThenOverride(checked);
                            if (checked && (!batchThenPrompt || batchThenPrompt === "")) {
                              setBatchThenPrompt(DEFAULT_THEN_PROMPT);
                            }
                            // Keep any previously typed prompt when unchecking,
                            // so the persisted text isn't lost.
                          }}
                          className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer accent-primary"
                        />
                        <label htmlFor="batch-then-override" className="text-sm font-semibold">
                          Override Then Prompt for all shots
                        </label>
                      </div>

                      {batchUseThenOverride && (
                        <div className="space-y-1">
                          <label className="text-[10px] font-medium text-muted-foreground">
                            Custom Then Prompt
                          </label>
                          <Textarea
                            className="text-xs min-h-[80px]"
                            value={batchThenPrompt}
                            onChange={(e) => setBatchThenPrompt(e.target.value)}
                            placeholder="Enter custom then prompt..."
                          />
                          <p className="text-[10px] text-muted-foreground italic">
                            Used for all selected shots when rendering THEN images.
                          </p>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}

              {(showBatchModal === "video" || showBatchModal === "both") && (
                <div className="space-y-4">
                  {showBatchModal === "both" && <hr className="my-3" />}
                  <div>
                    <label className="block text-sm font-medium mb-1">
                      Video Generation Mode
                    </label>
                    <Select
                      value={videoMode}
                      onValueChange={(val) => setVideoMode(val)}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Select Video Mode" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="comfyui">ComfyUI (Local)</SelectItem>
                        <SelectItem value="geminiweb">
                          GeminiWeb - Gemini Web (Browser)
                        </SelectItem>
                        <SelectItem value="flowweb">FlowWeb (Experimental)</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  {videoMode === "geminiweb" && (
                    <>
                      <div>
                        <label className="block text-sm font-medium mb-1">
                          Gemini Model
                        </label>
                        <Select
                          value={geminiModel}
                          onValueChange={(val) => {
                            setGeminiModel(val);
                            localStorage.setItem(`gemini_model_${projectId}`, val);
                          }}
                        >
                          <SelectTrigger>
                            <SelectValue placeholder="Select Gemini Model" />
                          </SelectTrigger>
                          <SelectContent>
                            {GEMINI_MODELS.map((m) => (
                              <SelectItem key={m.value} value={m.value}>{m.label}</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                      <div>
                        <label className="block text-sm font-medium mb-1">
                          Extended Thinking
                        </label>
                        <Select
                          value={geminiThinking}
                          onValueChange={(val) => {
                            setGeminiThinking(val);
                            localStorage.setItem(`gemini_thinking_${projectId}`, val);
                          }}
                        >
                          <SelectTrigger>
                            <SelectValue placeholder="Select Thinking Level" />
                          </SelectTrigger>
                          <SelectContent>
                            {GEMINI_THINKING.map((t) => (
                              <SelectItem key={t.value} value={t.value}>{t.label}</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                    </>
                  )}

                  <div>
                    <label className="block text-sm font-medium mb-1">
                      Video Workflow
                    </label>
                    <Select
                      value={videoWorkflow}
                      onValueChange={(val) => setVideoWorkflow(val)}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Select Video Workflow" />
                      </SelectTrigger>
                      <SelectContent>
                        {globalConfig?.available_video_workflows?.map((wf) => (
                          <SelectItem key={wf} value={wf}>
                            {wf}
                          </SelectItem>
                        )) || (
                            <SelectItem value="wan22">Wan 2.2</SelectItem>
                          )}
                      </SelectContent>
                    </Select>
                    <p className="text-xs text-muted-foreground mt-1">
                      Pre-configured ComfyUI video workflow.
                    </p>
                  </div>

                  <div>
                    <label className="block text-sm font-medium mb-1">
                      Append Image Prompt to Motion Prompt
                    </label>
                    <Select
                      value={appendImagePrompt}
                      onValueChange={(val) => setAppendImagePrompt(val)}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Select Position" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="default">Use Config Default</SelectItem>
                        <SelectItem value="none">None (Do Not Append)</SelectItem>
                        <SelectItem value="start">Start (Image + Motion)</SelectItem>
                        <SelectItem value="end">End (Motion + Image)</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  <div>
                    <label className="block text-sm font-medium mb-1">
                      Video Resolution
                    </label>
                    <Select
                      value={resolution}
                      onValueChange={(val) => setResolution(val)}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Select Resolution" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="120p">120p (Ultra Fast)</SelectItem>
                        <SelectItem value="240p">240p (Very Fast)</SelectItem>
                        <SelectItem value="480p">480p (Fast)</SelectItem>
                        <SelectItem value="720p">720p (HD)</SelectItem>
                        <SelectItem value="1080p">1080p (Full HD)</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="space-y-4 pt-4 border-t">
                    <div className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        id="batch-no-music"
                        checked={batchNoMusic}
                        onChange={(e) => setBatchNoMusic(e.target.checked)}
                        className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer accent-primary"
                      />
                      <label htmlFor="batch-no-music" className="text-sm font-semibold">
                        🚫🎵 No H3 Music (remove music prompt section)
                      </label>
                    </div>
                    <p className="text-[10px] text-muted-foreground italic -mt-2 ml-6">
                      Removes the non_diegetic_music section from every selected shot's H3 video prompt.
                    </p>

                    <div className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        id="batch-generate-soundfx"
                        checked={generateSoundFX}
                        onChange={(e) => setGenerateSoundFX(e.target.checked)}
                        className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer accent-primary"
                      />
                      <label htmlFor="batch-generate-soundfx" className="text-sm font-semibold">
                        🔊 Generate Sound FX after video
                      </label>
                    </div>

                    {generateSoundFX && (
                      <div className="ml-6 space-y-3 border-l-2 pl-3 py-1">
                        {globalConfig?.available_soundfx_workflows && globalConfig.available_soundfx_workflows.length > 1 && (
                          <div>
                            <label className="block text-xs font-medium text-muted-foreground mb-1 uppercase tracking-wider">
                              Sound FX Workflow
                            </label>
                            <Select
                              value={soundfxWorkflow}
                              onValueChange={(val) => setSoundfxWorkflow(val)}
                            >
                              <SelectTrigger className="h-8 text-xs">
                                <SelectValue placeholder="Select Sound FX Workflow" />
                              </SelectTrigger>
                              <SelectContent>
                                {globalConfig.available_soundfx_workflows.map((wf) => (
                                  <SelectItem key={wf} value={wf} className="text-xs">
                                    {wf.replace(/_/g, " ").replace(/\b\w/g, (l) => l.toUpperCase())}
                                  </SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                          </div>
                        )}

                        <div>
                          <label className="block text-xs font-medium text-muted-foreground mb-1 uppercase tracking-wider">
                            Global Sound FX Prompt Override
                          </label>
                          <Textarea
                            value={batchSoundfxPrompt}
                            onChange={(e) => setBatchSoundfxPrompt(e.target.value)}
                            rows={2}
                            placeholder="Describe sounds for all selected shots: wind, explosion..."
                            className="text-xs min-h-[60px] bg-muted/20"
                          />
                          <p className="text-[10px] text-muted-foreground italic">
                            If left blank, each shot's specific SFX prompt (or motion prompt) will be used.
                          </p>
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Music Generation Section */}
                  <div className="space-y-4 pt-4 border-t">
                    <div className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        id="batch-generate-music"
                        checked={generateMusic}
                        onChange={(e) => setGenerateMusic(e.target.checked)}
                        className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer accent-primary"
                      />
                      <label htmlFor="batch-generate-music" className="text-sm font-semibold">
                        🎵 Generate Music
                      </label>
                    </div>

                    {generateMusic && (
                      <div className="ml-6 space-y-3 border-l-2 pl-3 py-1">
                        <div>
                          <label className="block text-xs font-medium text-muted-foreground mb-1 uppercase tracking-wider">
                            Music Generation Mode
                          </label>
                          <Select
                            value={musicMode}
                            onValueChange={(val) => setMusicMode(val)}
                          >
                            <SelectTrigger className="h-8 text-xs">
                              <SelectValue placeholder="Select Mode" />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="comfyui" className="text-xs">ComfyUI</SelectItem>
                              <SelectItem value="geminiweb" className="text-xs">Gemini Web</SelectItem>
                            </SelectContent>
                          </Select>
                        </div>

                        {musicMode === "comfyui" && globalConfig?.available_music_workflows && globalConfig.available_music_workflows.length > 0 && (
                          <div>
                            <label className="block text-xs font-medium text-muted-foreground mb-1 uppercase tracking-wider">
                              Music Workflow
                            </label>
                            <Select
                              value={musicWorkflow}
                              onValueChange={(val) => setMusicWorkflow(val)}
                            >
                              <SelectTrigger className="h-8 text-xs">
                                <SelectValue placeholder="Select Music Workflow" />
                              </SelectTrigger>
                              <SelectContent>
                                {globalConfig.available_music_workflows.map((wf) => (
                                  <SelectItem key={wf} value={wf} className="text-xs">
                                    {wf.replace(/_/g, " ").replace(/\b\w/g, (l) => l.toUpperCase())}
                                  </SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                          </div>
                        )}

                        <div>
                          <label className="block text-xs font-medium text-muted-foreground mb-1 uppercase tracking-wider">
                            Global Music Prompt Override
                          </label>
                          <Textarea
                            value={batchMusicPrompt}
                            onChange={(e) => setBatchMusicPrompt(e.target.value)}
                            rows={2}
                            placeholder="Describe the music for all selected shots: epic orchestral, ambient pads..."
                            className="text-xs min-h-[60px] bg-muted/20"
                          />
                          <p className="text-[10px] text-muted-foreground italic">
                            If left blank, each shot's specific music prompt will be used.
                          </p>
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Departure Prompt Override Section — ONLY for FLFI2V projects */}
                  {shots.some(s => s.is_flfi2v) && (
                    <div className="space-y-4 pt-4 border-t">
                      <div className="flex items-center gap-2">
                        <input
                          type="checkbox"
                          id="batch-departure-override"
                          checked={batchUseDepartureOverride}
                          onChange={(e) => setBatchUseDepartureOverride(e.target.checked)}
                          className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer accent-primary"
                        />
                        <label htmlFor="batch-departure-override" className="text-sm font-semibold">
                          Override Departure Prompt for all shots
                        </label>
                      </div>

                      {batchUseDepartureOverride && (
                        <div className="space-y-1">
                          <label className="text-[10px] font-medium text-muted-foreground">
                            Custom Departure Prompt
                          </label>
                          <Textarea
                            className="text-xs min-h-[80px]"
                            value={batchDeparturePrompt}
                            onChange={(e) => setBatchDeparturePrompt(e.target.value)}
                            placeholder="Enter custom departure/motion prompt..."
                          />
                          <p className="text-[10px] text-muted-foreground italic">
                            Used for all selected shots when rendering departure videos.
                          </p>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}

              {showBatchModal === "narration" && (
                <div className="space-y-4">
                  <div>
                    <label className="block text-sm font-medium mb-1">
                      TTS Method
                    </label>
                    <Select
                      value={ttsMethod}
                      onValueChange={(val) => setTtsMethod(val)}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Select TTS Method" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="local">Local (Edge-TTS)</SelectItem>
                        <SelectItem value="elevenlabs">ElevenLabs (High Quality)</SelectItem>
                        <SelectItem value="comfyui">ComfyUI TTS</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  <div>
                    <label className="block text-sm font-medium mb-1">
                      Voice
                    </label>
                    <Select
                      value={ttsVoice}
                      onValueChange={(val) => setTtsVoice(val)}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Select Voice" />
                      </SelectTrigger>
                      <SelectContent>
                        {ttsMethod === "local" ? (
                          <>
                            <SelectItem value="en-US-AriaNeural">Aria (Female)</SelectItem>
                            <SelectItem value="en-US-GuyNeural">Guy (Male)</SelectItem>
                            <SelectItem value="en-GB-SoniaNeural">Sonia (UK Female)</SelectItem>
                            <SelectItem value="en-GB-RyanNeural">Ryan (UK Male)</SelectItem>
                            <SelectItem value="ur-PK-UzmaNeural">Uzma (Urdu Female)</SelectItem>
                            <SelectItem value="ur-PK-AsadNeural">Asad (Urdu Male)</SelectItem>
                            <SelectItem value="ur-IN-GulNeural">Gul (Urdu India Female)</SelectItem>
                            <SelectItem value="ur-IN-SalmanNeural">Salman (Urdu India Male)</SelectItem>
                          </>
                        ) : ttsMethod === "elevenlabs" ? (
                          <>
                            <SelectItem value="premade/adam">Adam (Deep Engine)</SelectItem>
                            <SelectItem value="premade/antoni">Antoni (Soothing)</SelectItem>
                            <SelectItem value="premade/bella">Bella (Soft)</SelectItem>
                          </>
                        ) : (
                          <>
                            <SelectItem value="default_female.wav">Default Female</SelectItem>
                            <SelectItem value="default_male.wav">Default Male</SelectItem>
                          </>
                        )}
                      </SelectContent>
                    </Select>
                  </div>
                </div>
              )}

              <div className="mt-8 flex justify-end gap-3">
                <Button variant="outline" onClick={() => setShowBatchModal(null)}>
                  Cancel
                </Button>
                <Button onClick={handleBatchSubmit}>Start Generation</Button>
              </div>
            </div>
          </div>
        )
      }

      {/* Bulk Move Scene Modal Overlay */}
      {showSceneMoveModal && (
        <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4">
          <div className="bg-background rounded-lg shadow-xl max-w-md w-full p-6 relative">
            <button
              onClick={() => {
                setShowSceneMoveModal(false);
                setTargetMoveScene(null);
              }}
              className="absolute top-4 right-4 text-muted-foreground hover:text-foreground"
            >
              <X className="w-5 h-5" />
            </button>

            <h2 className="text-xl font-semibold mb-6">
              Move Selected to Scene
            </h2>
            <p className="text-sm text-muted-foreground mb-4">
              Moving {selectedIndices.length} selected shots to a new scene.
            </p>

            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1">
                  Target Scene
                </label>
                <Select
                  value={targetMoveScene !== null ? targetMoveScene.toString() : "null"}
                  onValueChange={(val) => setTargetMoveScene(val === "null" ? null : val)}
                >
                  <SelectTrigger className="w-full">
                    <SelectValue placeholder="Select target scene" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="null">None (Unassigned)</SelectItem>
                    {scenes?.map((scene, idx) => (
                      <SelectItem
                        key={String(scene.scene_id ?? `idx${idx}`)}
                        value={String(scene.scene_id ?? `idx${idx}`)}
                      >
                        Scene {idx + 1}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="mt-8 flex justify-end gap-3">
              <Button
                variant="outline"
                onClick={() => {
                  setShowSceneMoveModal(false);
                  setTargetMoveScene(null);
                }}
              >
                Cancel
              </Button>
              <Button
                onClick={handleBatchMoveToScene}
                disabled={targetMoveScene === null || updateShotsMutation.isPending}
              >
                {updateShotsMutation.isPending ? "Moving..." : "Move Selected"}
              </Button>
            </div>
          </div>
        </div>
      )}
      {/* Continuous Scene Video Preview Popup */}
      <SceneVideoPreviewModal
        open={previewConfig !== null}
        onClose={() => setPreviewConfig(null)}
        title={previewConfig?.title || "Scene Preview"}
        subtitle={previewConfig?.subtitle}
        shots={previewConfig?.shots || []}
        scenes={scenes}
      />
    </div>
  );
}
