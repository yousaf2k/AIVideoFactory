/**
 * Project editor page - Story and shot editing
 */
"use client";

import { useState, useEffect, useRef, useMemo } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { getMediaUrl, cn } from "@/lib/utils";
import { Image as ImageIcon, Video as VideoIcon } from "lucide-react";
import { useProject } from "@/hooks/useProjects";
import { useUpdateStory, useGenerateStory } from "@/hooks/useStory";
import { useShots, useReplanShots } from "@/hooks/useShots";
import { useDirectors, useDirectorTree } from "@/hooks/useDirectors";
import { SceneList } from "@/components/scenes/SceneList";
import { AddSceneDialog } from "@/components/scenes/AddSceneDialog";
import { ShotGrid } from "@/components/shots/ShotGrid";
import { Scene, Story, Shot, ProjectType, Character, Prop } from "@/types";
import { api, getApiErrorMessage } from "@/services/api";
import { useQueryClient } from "@tanstack/react-query";
import CharacterReferenceUpload from "@/components/characters/CharacterReferenceUpload";
import PropReferenceUpload from "@/components/props/PropReferenceUpload";
import BatchGenerateDialog from "@/components/scenes/BatchGenerateDialog";
import { useProgress } from "@/hooks/useProgress";
import { Save, RefreshCw, X, BookOpen, Film, ChevronLeft, ChevronRight, Play, ArrowLeft, Clock, Video, ListMusic, Settings, CheckCircle2, UserCircle, Package, ListChecks, Plus, Trash2 } from "lucide-react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { MultiDirectorSelector } from "@/components/directors/MultiDirectorSelector";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useConfirmDialog, ConfirmDialog } from "@/components/ui/confirm-dialog";
import { toast } from "sonner";
import { useCallback } from "react";

export default function ProjectEditPage() {
  const params = useParams();
  const projectId = params.id as string;
  const { data: project, isLoading, error } = useProject(projectId);
  const { data: shots } = useShots(projectId);
  const { data: directors } = useDirectors();
  const { data: directorTree } = useDirectorTree();
  const queryClient = useQueryClient();

  // Component libraries (cameras/styles/contexts/soundfx) for the custom
  // shots-director composer. These live in the director tree, not the flat
  // runnable-directors list.
  const shotComponents = useMemo(() => {
    const cats = directorTree?.shots ?? [];
    const byCat = (id: string) =>
      (cats.find((c: any) => c.id === id)?.base_files ?? []) as any[];
    return {
      cameras: byCat("cameras"),
      styles: byCat("styles"),
      contexts: byCat("contexts"),
      soundfx: byCat("soundfx"),
    };
  }, [directorTree]);
  
  // Filter story directors based on project type
  const filteredStoryDirectors = directors?.story?.filter((director: any) => {
    // story.project_type is only stamped for ThenVsNow/ASMR — fall back to
    // the metadata value saved at creation time.
    const projectType = project?.story?.project_type ?? project?.project_type;
    if (projectType === ProjectType.ThenVsNow) {
      return director.category === "then_vs_now";
    } else if (projectType === ProjectType.AsmrGlassCutting) {
      return director.category === "asmr" || director.id.startsWith("asmr/");
    } else if (projectType === ProjectType.Movie) {
      return director.category === "movie";
    } else {
      return director.category === "documentary" || !director.category;
    }
  }) || [];

  // Keep WebSocket invalidation connected top-level for both tabs. The
  // story_updated hook picks up finished character/prop reference sheets so
  // their new image paths show without a manual reload.
  useProgress(
    projectId,
    useCallback(
      (id: string | number, type: 'shot' | 'scene') => {
        queryClient.invalidateQueries({ queryKey: ["project", projectId] });
        queryClient.invalidateQueries({ queryKey: ["shots", projectId] });
      },
      [queryClient, projectId]
    ),
    useCallback(() => {
      queryClient.invalidateQueries({ queryKey: ["project", projectId] });
      queryClient.invalidateQueries({ queryKey: ["shots", projectId] });
      queryClient.invalidateQueries({ queryKey: ["shot-refs", projectId] });
    }, [queryClient, projectId])
  );

  const updateStoryMutation = useUpdateStory(projectId);
  const generateStoryMutation = useGenerateStory(projectId);
  const replanShotsMutation = useReplanShots(projectId);
  const confirmDialog = useConfirmDialog();

  // Local state for story editing
  const [story, setStory] = useState<Story | null>(null);
  const [hasChanges, setHasChanges] = useState(false);
  const [activeTab, setActiveTab] = useState("shots");
  // Media dialog states
  const [showGalleryDialog, setShowGalleryDialog] = useState(false);
  const [galleryTab, setGalleryTab] = useState<"images" | "videos">("images");
  const [selectedImageIndex, setSelectedImageIndex] = useState<number | null>(null);
  const [selectedVideoIndex, setSelectedVideoIndex] = useState<number | null>(null);

  // Modal states
  const [showRegenStoryModal, setShowRegenStoryModal] = useState(false);
  const [showBatchGenerate, setShowBatchGenerate] = useState(false);
  const [showReplanShotsModal, setShowReplanShotsModal] = useState(false);
  const [showAddSceneDialog, setShowAddSceneDialog] = useState(false);

  // Selection states
  const [selectedStoryDirector, setSelectedStoryDirector] = useState("default");
  const [selectedShotsDirector, setSelectedShotsDirector] = useState("default");
  const [shotsDirectorMode, setShotsDirectorMode] = useState<"predefined" | "custom">("predefined");
  const [selectedCamera, setSelectedCamera] = useState<string>("none");
  const [selectedStyle, setSelectedStyle] = useState<string>("none");
  const [selectedContext, setSelectedContext] = useState<string>("none");
  const [selectedSoundFX, setSelectedSoundFX] = useState<string>("none");
  const [maxShots, setMaxShots] = useState(0);
  const [replanMaxShotDuration, setReplanMaxShotDuration] = useState<number>(5);
  // Component values last filled from the selected predefined director's own
  // includes; null once the user builds a custom composition
  const [predefinedComposition, setPredefinedComposition] = useState<{
    camera: string;
    style: string;
    context: string;
    soundfx: string;
  } | null>(null);

  // Initialize and sync story when project loads. A project created "blank"
  // has no story yet — start a minimal editable skeleton instead of showing
  // the old "No Story Found" dead end, so the user can author it manually.
  const storyInitRef = useRef(false);
  const hasChangesRef = useRef(false);
  useEffect(() => {
    hasChangesRef.current = hasChanges;
  });

  useEffect(() => {
    if (!project) return;
    if (project.story) {
      // Don't clobber unsaved local edits when the query refetches.
      if (!hasChangesRef.current) {
        setStory(project.story);
      }
      storyInitRef.current = true;
    } else if (!storyInitRef.current) {
      storyInitRef.current = true;
      setStory({
        title: project.idea || "Untitled Project",
        style: "",
        project_type: project.project_type ?? ProjectType.Documentary,
        scenes: [],
        characters: [],
        props: [],
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project?.story, project?.idea, project?.project_type]);

  // Load backend config for replan shots dialog default values
  useEffect(() => {
    api
      .getConfig()
      .then((cfg) => {
        setMaxShots(cfg.default_max_shots ?? 0);
      })
      .catch(console.error);
  }, []);

  // Pre-fill the Re-plan Shots dialog from the project's saved shots director
  // (the value chosen at project creation / in project settings)
  const shotsDirectorInitialized = useRef(false);
  useEffect(() => {
    if (!project || !directors || !directorTree || shotsDirectorInitialized.current) return;
    shotsDirectorInitialized.current = true;

    const saved = (project.shots_director ?? "").trim();
    if (!saved || saved === "default") return;

    if (saved.includes(",")) {
      // Custom composition saved by this dialog: base + category-prefixed ids
      const known = new Set<string>((directors.shots ?? []).map((a: any) => a.id));
      (directorTree.shots ?? []).forEach((c: any) =>
        (c.base_files ?? []).forEach((f: any) => known.add(f.id))
      );
      const byPrefix = (prefix: string) => {
        const part = saved
          .split(",")
          .map((p) => p.trim())
          .find((p) => p.startsWith(`${prefix}/`) && known.has(p));
        return part ?? "none";
      };
      setShotsDirectorMode("custom");
      setSelectedCamera(byPrefix("cameras"));
      setSelectedStyle(byPrefix("styles"));
      setSelectedContext(byPrefix("contexts"));
      setSelectedSoundFX(byPrefix("soundfx"));
    } else if ((directors.shots ?? []).some((a: any) => !a.category && a.id === saved)) {
      setSelectedShotsDirector(saved);
      setShotsDirectorMode("predefined");
    }
    // Unknown saved values fall back to the dialog defaults
  }, [project, directors, directorTree]);

  // Fill the component dropdowns from the selected predefined director's includes
  useEffect(() => {
    if (shotsDirectorMode !== "predefined" || !selectedShotsDirector) return;
    let cancelled = false;
    api
      .getDirectorFileRaw("shots", selectedShotsDirector)
      .then((raw) => {
        if (cancelled) return;
        const includes = (raw.includes ?? []).map((i: string) => i.trim());
        const pick = (cat: keyof typeof shotComponents, prefix: string) => {
          const inc = includes.find((i: string) => i.startsWith(`${prefix}/`));
          if (!inc) return "none";
          return shotComponents[cat].some((a: any) => a.id === inc) ? inc : "none";
        };
        const composition = {
          camera: pick("cameras", "cameras"),
          style: pick("styles", "styles"),
          context: pick("contexts", "contexts"),
          soundfx: pick("soundfx", "soundfx"),
        };
        setSelectedCamera(composition.camera);
        setSelectedStyle(composition.style);
        setSelectedContext(composition.context);
        setSelectedSoundFX(composition.soundfx);
        setPredefinedComposition(composition);
      })
      .catch(console.error);
    return () => {
      cancelled = true;
    };
  }, [shotsDirectorMode, selectedShotsDirector, shotComponents]);

  const handleUpdateScene = async (index: number, updatedScene: Scene) => {
    if (!story || !story.scenes) {
      toast.error("Cannot edit scenes", {
        description: "This project type does not support scene editing.",
      });
      return;
    }

    const confirmed = await confirmDialog.showDialog({
      title: "Save Scene Changes",
      description: `Do you want to save changes to "${updatedScene.location || 'this scene'}"?`,
      type: "update",
    });

    if (!confirmed) return;

    const newScenes = [...story.scenes];
    newScenes[index] = updatedScene;
    const updatedStory = {
      ...story,
      scenes: newScenes,
    };

    // Update local state immediately for responsive UI
    setStory(updatedStory);
    setHasChanges(false); // Clear hasChanges since we're saving immediately

    // Automatically save to backend
    try {
      await updateStoryMutation.mutateAsync(updatedStory);
      toast.success("Scene updated successfully", {
        description: `"${updatedScene.location || 'Scene ' + (index + 1)}" has been saved.`,

      });
    } catch (error) {
      console.error("Failed to update scene:", error);
      await confirmDialog.showDialog({
        title: "Error",
        description: "Failed to update scene. Please try again.",
        type: "warning",
      });
      // Revert local state on error
      setStory(story);
      setHasChanges(true);
    }
  };

  const handleDeleteScene = async (index: number) => {
    if (!story || !story.scenes) {
      toast.error("Cannot delete scenes", {
        description: "This project type does not support scene editing.",
      });
      return;
    }

    const sceneToDelete = story.scenes[index];
    const confirmed = await confirmDialog.showDialog({
      title: "Delete Scene",
      description: `Are you sure you want to delete "${sceneToDelete?.location || 'this scene'}"? This action cannot be undone.`,
      type: "delete",
      confirmText: "Delete Scene",
    });

    if (!confirmed) return;

    const newScenes = story.scenes.filter((_, i) => i !== index);
    const updatedStory = {
      ...story,
      scenes: newScenes,
    };

    // Update local state immediately for responsive UI
    setStory(updatedStory);
    setHasChanges(false); // Clear hasChanges since we're saving immediately

    // Automatically save to backend
    try {
      await updateStoryMutation.mutateAsync(updatedStory);
      toast.success("Scene deleted successfully", {
        description: `"${sceneToDelete?.location || 'Scene ' + (index + 1)}" has been removed.`,
      });
    } catch (error) {
      console.error("Failed to delete scene:", error);
      await confirmDialog.showDialog({
        title: "Error",
        description: "Failed to delete scene. Please try again.",
        type: "warning",
      });
      // Revert local state on error
      setStory(story);
      setHasChanges(true);
    }
  };

  const handleReorderScenes = async (newScenes: Scene[]) => {
    if (!story || !story.scenes) {
      toast.error("Cannot reorder scenes", {
        description: "This project type does not support scene editing.",
      });
      return;
    }

    const confirmed = await confirmDialog.showDialog({
      title: "Reorder Scenes",
      description: "Do you want to save the new scene order?",
      type: "reorder",
    });

    if (!confirmed) return;

    const updatedStory = {
      ...story,
      scenes: newScenes,
    };

    // Update local state immediately for responsive UI
    setStory(updatedStory);
    setHasChanges(false); // Clear hasChanges since we're saving immediately

    // Automatically save to backend
    try {
      await updateStoryMutation.mutateAsync(updatedStory);
      toast.success("Scenes reordered successfully", {
        description: "The scene order has been updated.",
      });
    } catch (error) {
      console.error("Failed to reorder scenes:", error);
      await confirmDialog.showDialog({
        title: "Error",
        description: "Failed to reorder scenes. Please try again.",
        type: "warning",
      });
      // Revert local state on error
      setStory(story);
      setHasChanges(true);
    }
  };

  // Appends a user-built scene from the AddSceneDialog form and saves the
  // story. Returns whether the save succeeded so the dialog knows to close.
  const handleAddScene = async (newScene: Scene): Promise<boolean> => {
    if (!story) {
      toast.error("Cannot add scenes", {
        description: "The story has not loaded yet. Please try again.",
      });
      return false;
    }

    const updatedStory = {
      ...story,
      scenes: [...(story.scenes || []), newScene],
    };

    // Update local state immediately for responsive UI
    setStory(updatedStory);
    setHasChanges(false); // Clear hasChanges since we're saving immediately

    // Automatically save to backend
    try {
      await updateStoryMutation.mutateAsync(updatedStory);
      toast.success("Scene added successfully", {
        description: `"${newScene.location}" has been added to the story. Run "Re-plan Shots" to generate shots for it.`,
      });
      return true;
    } catch (error) {
      console.error("Failed to add scene:", error);
      toast.error(getApiErrorMessage(error, "Failed to add scene. Please try again."));
      // Revert local state on error
      setStory(story);
      setHasChanges(true);
      return false;
    }
  };

  const openAddSceneDialog = () => {
    if (!story) {
      toast.error("Cannot add scenes", {
        description: "The story has not loaded yet. Please try again.",
      });
      return;
    }
    setShowAddSceneDialog(true);
  };

  const handleAddCharacter = async () => {
    if (!story) return;
    const isThenVsNow = story.project_type === ProjectType.ThenVsNow;
    const newCharacters = [...(story.characters || [])];
    const newChar: Character = {
      name: `New Character ${newCharacters.length + 1}`,
      then_prompt: isThenVsNow ? "" : undefined,
      now_prompt: isThenVsNow ? "" : undefined,
      image_prompt: !isThenVsNow ? "" : undefined,
    };
    newCharacters.push(newChar);
    const updatedStory = { ...story, characters: newCharacters };

    // Update local state optimistically
    setStory(updatedStory);
    setHasChanges(false);

    try {
      await updateStoryMutation.mutateAsync(updatedStory);
      toast.success("Character added successfully", {
        description: `"${newChar.name}" has been added to the story.`,
      });
    } catch (error) {
      console.error("Failed to add character:", error);
      toast.error("Failed to add character. Please try again.");
      setStory(story);
    }
  };

  const handleRemoveCharacter = async (idx: number) => {
    if (!story || !story.characters) return;
    const charToDelete = story.characters[idx];
    const confirmed = await confirmDialog.showDialog({
      title: "Remove Character",
      description: `Are you sure you want to remove "${charToDelete.name || 'this character'}"? This action cannot be undone.`,
      type: "delete",
      confirmText: "Remove Character",
    });

    if (!confirmed) return;

    const newCharacters = story.characters.filter((_, i) => i !== idx);
    const updatedStory = { ...story, characters: newCharacters };

    // Update local state optimistically
    setStory(updatedStory);
    setHasChanges(false);

    try {
      await updateStoryMutation.mutateAsync(updatedStory);
      toast.success("Character removed successfully", {
        description: `"${charToDelete.name || 'Character'}" has been removed.`,
      });
    } catch (error) {
      console.error("Failed to remove character:", error);
      toast.error("Failed to remove character. Please try again.");
      setStory(story);
    }
  };

  const handleAddProp = async () => {
    if (!story) return;
    const newProps = [...(story.props || [])];
    const newProp: Prop = {
      name: `New Prop ${newProps.length + 1}`,
      image_prompt: "",
    };
    newProps.push(newProp);
    const updatedStory = { ...story, props: newProps };

    // Update local state optimistically
    setStory(updatedStory);
    setHasChanges(false);

    try {
      await updateStoryMutation.mutateAsync(updatedStory);
      toast.success("Prop added successfully", {
        description: `"${newProp.name}" has been added to the story.`,
      });
    } catch (error) {
      console.error("Failed to add prop:", error);
      toast.error("Failed to add prop. Please try again.");
      setStory(story);
    }
  };

  const handleRemoveProp = async (idx: number) => {
    if (!story || !story.props) return;
    const propToDelete = story.props[idx];
    const confirmed = await confirmDialog.showDialog({
      title: "Remove Prop",
      description: `Are you sure you want to remove "${propToDelete.name || 'this prop'}"? This action cannot be undone.`,
      type: "delete",
      confirmText: "Remove Prop",
    });

    if (!confirmed) return;

    const newProps = story.props.filter((_, i) => i !== idx);
    const updatedStory = { ...story, props: newProps };

    // Update local state optimistically
    setStory(updatedStory);
    setHasChanges(false);

    try {
      await updateStoryMutation.mutateAsync(updatedStory);
      toast.success("Prop removed successfully", {
        description: `"${propToDelete.name || 'Prop'}" has been removed.`,
      });
    } catch (error) {
      console.error("Failed to remove prop:", error);
      toast.error("Failed to remove prop. Please try again.");
      setStory(story);
    }
  };

  const handleSaveStory = async () => {
    if (!story) return;

    try {
      await updateStoryMutation.mutateAsync(story);
      setHasChanges(false);
      toast.success("Story updated successfully!");
    } catch (error) {
      console.error("Failed to update story:", error);
      toast.error("Failed to update story. Please try again.");
    }
  };

  const handleSaveStoryBeforeUpload = async () => {
    if (!story) return;
    if (!hasChanges) return;

    try {
      await updateStoryMutation.mutateAsync(story);
      setHasChanges(false);
      toast.success("Story changes saved");
    } catch (error) {
      console.error("Failed to auto-save story before upload:", error);
      toast.error("Failed to save changes before uploading. Please try again.");
      throw error; // Reject upload
    }
  };

  const handleRegenStory = async () => {
    try {
      await generateStoryMutation.mutateAsync(selectedStoryDirector);
      setShowRegenStoryModal(false);
      toast.success("Story regenerated successfully.");
    } catch (error) {
      console.error("Failed to generate story:", error);
      toast.error(getApiErrorMessage(error, "Failed to generate story. Please try again."));
    }
  };

  // Reflect the project's stored max shot duration cap in the replan form
  useEffect(() => {
    if (project?.max_shot_duration != null) {
      setReplanMaxShotDuration(project.max_shot_duration);
    }
  }, [project?.max_shot_duration]);

  const handleReplanShots = async () => {
    try {
      // Send the predefined director id when its components are untouched so its
      // full include set (possibly several contexts/styles) is preserved;
      // send an explicit composition once the dropdowns are overridden.
      const untouched =
        shotsDirectorMode === "predefined" &&
        predefinedComposition !== null &&
        selectedCamera === predefinedComposition.camera &&
        selectedStyle === predefinedComposition.style &&
        selectedContext === predefinedComposition.context &&
        selectedSoundFX === predefinedComposition.soundfx;

      const finalDirector = untouched
        ? selectedShotsDirector
        : [
            "base/base_shots_standard",
            selectedCamera === "none" ? "" : selectedCamera,
            selectedStyle === "none" ? "" : selectedStyle,
            selectedContext === "none" ? "" : selectedContext,
            selectedSoundFX === "none" ? "" : selectedSoundFX,
          ]
            .filter(Boolean)
            .join(", ");

      await replanShotsMutation.mutateAsync({
        max_shots: maxShots,
        shots_director: finalDirector,
        max_shot_duration: replanMaxShotDuration,
      });
      setShowReplanShotsModal(false);
      toast.success("Shots re-planned successfully.");
    } catch (error) {
      console.error("Failed to re-plan shots:", error);
      toast.error("Failed to re-plan shots. Please try again.");
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="text-lg">Loading project...</div>
      </div>
    );
  }

  if (error || !project) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="text-red-500">Error loading project</div>
      </div>
    );
  }

  if (!story) {
    return (
      <div className="container mx-auto px-4 py-8">
        <div className="text-center py-12">
          <h2 className="text-xl font-semibold mb-4">No Story Found</h2>
          <p className="text-muted-foreground mb-6">
            This project doesn't have a story yet. Generate a story first.
          </p>
          <Link
            href={`/projects/${projectId}`}
            className="px-4 py-2 bg-primary text-primary-foreground rounded-md hover:bg-primary/90 transition-colors"
          >
            Back to Project
          </Link>
        </div>
      </div>
    );
  }

  // Calculate total duration
  // ASMR and ThenVsNow projects use total_duration from story, others calculate from scenes
  const totalDuration = story.total_duration ||
    (story.scenes?.reduce((sum, scene) => sum + (scene.scene_duration || 0), 0)) ||
    0;

  // Flat media lists for Dialogs
  const allImages = shots?.flatMap(shot => {
    const images = [];
    if (shot.image_path) images.push({ path: shot.image_path, label: `Shot ${shot.index}` });
    if (shot.then_image_path) images.push({ path: shot.then_image_path, label: `Shot ${shot.index} (Then)` });
    if (shot.now_image_path) images.push({ path: shot.now_image_path, label: `Shot ${shot.index} (Now)` });
    return images;
  }) || [];

  const allVideos = shots?.flatMap(shot => {
    const vids = [];
    const poster = shot.image_path || shot.then_image_path || shot.now_image_path || null;
    if (shot.video_path) vids.push({ path: shot.video_path, label: `Shot ${shot.index}`, poster });
    if (shot.meeting_video_path) vids.push({ path: shot.meeting_video_path, label: `Shot ${shot.index} (Meeting)`, poster });
    if (shot.departure_video_path) vids.push({ path: shot.departure_video_path, label: `Shot ${shot.index} (Departure)`, poster });
    return vids;
  }) || [];

  return (
    <div className="container mx-auto px-4 py-8 max-w-7xl">
      {/* Header */}
      <div className="mb-8">
        <Link
          href={`/projects/${projectId}`}
          className="inline-flex items-center gap-1 text-sm font-medium text-muted-foreground hover:text-primary mb-4 transition-colors"
        >
          <ArrowLeft className="w-4 h-4" />
          Back to Project
        </Link>
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <h1 className="text-3xl font-extrabold tracking-tight">
              {story.title}
            </h1>
            <p className="text-sm text-muted-foreground mt-1">
              Project ID: <span className="font-mono text-xs">{projectId}</span>
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {activeTab === "story" && (
              <>
                <Link
                  href={`/projects/${projectId}/settings`}
                  className="inline-flex items-center gap-1 px-3 py-1.5 text-sm font-medium border rounded-md hover:bg-muted transition-all shadow-sm"
                >
                  <Settings className="w-4 h-4" />
                  Settings
                </Link>
                {hasChanges && (
                  <Button
                    onClick={handleSaveStory}
                    size="sm"
                    disabled={updateStoryMutation.isPending}
                    className="flex items-center gap-1.5 shadow-sm font-medium"
                  >
                    <Save className="w-4 h-4" />
                    {updateStoryMutation.isPending ? "Saving..." : "Save Changes"}
                  </Button>
                )}
              </>
            )}
          </div>
        </div>
      </div>

      {/* Story Stats */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
        <div className="bg-card/50 border border-border/50 rounded-xl p-4 flex items-center gap-4 shadow-sm backdrop-blur-md">
          <div className="w-10 h-10 bg-primary/10 rounded-lg flex items-center justify-center text-primary">
            <BookOpen className="w-5 h-5" />
          </div>
          <div>
            <p className="text-xs text-muted-foreground">Total Scenes</p>
            <p className="text-xl font-bold">{story.scenes?.length || story.shots?.length || 0}</p>
          </div>
        </div>
        <div className="bg-card/50 border border-border/50 rounded-xl p-4 flex items-center gap-4 shadow-sm backdrop-blur-md">
          <div className="w-10 h-10 bg-accent/10 rounded-lg flex items-center justify-center text-accent">
            <Clock className="w-5 h-5" />
          </div>
          <div>
            <p className="text-xs text-muted-foreground">Total Duration</p>
            <p className="text-xl font-bold">
              {Math.floor(totalDuration / 60)}:
              {(totalDuration % 60).toString().padStart(2, "0")}
            </p>
          </div>
        </div>
        <div className="bg-card/50 border border-border/50 rounded-xl p-4 flex items-center gap-4 shadow-sm backdrop-blur-md">
          <div className="w-10 h-10 bg-purple-500/10 rounded-lg flex items-center justify-center text-purple-500">
            <Film className="w-5 h-5" />
          </div>
          <div>
            <p className="text-xs text-muted-foreground">Planned Shots</p>
            <p className="text-xl font-bold">{shots ? shots.length : 0}</p>
          </div>
        </div>
        <div className="bg-card/50 border border-border/50 rounded-xl p-4 flex items-center gap-4 shadow-sm backdrop-blur-md">
          <div className={`w-10 h-10 rounded-lg flex items-center justify-center ${hasChanges ? "bg-amber-500/10 text-amber-500" : "bg-green-500/10 text-green-500"
            }`}>
            {hasChanges ? <RefreshCw className="w-5 h-5 animate-spin-slow" /> : <CheckCircle2 className="w-5 h-5" />}
          </div>
          <div>
            <p className="text-xs text-muted-foreground">Status</p>
            <p className={`text-xl font-bold ${hasChanges ? "text-amber-500" : "text-green-500"}`}>
              {hasChanges ? "Unsaved" : "Saved"}
            </p>
          </div>
        </div>
      </div>

      {/* Tabs for Story and Shots */}
      <Tabs
        value={activeTab}
        onValueChange={(v) => setActiveTab(v as any)}
        className="w-full"
      >
        <TabsList className="grid w-full max-w-md grid-cols-2">
          <TabsTrigger value="story" className="flex items-center gap-2">
            <BookOpen className="w-4 h-4" />
            Story
          </TabsTrigger>
          <TabsTrigger value="shots" className="flex items-center gap-2">
            <Film className="w-4 h-4" />
            Shots
          </TabsTrigger>
        </TabsList>

        <TabsContent value="story" className="mt-6">
          {/* Characters Section */}
          <div className="bg-card border border-border rounded-xl p-6 shadow-sm mb-6">
            <div className="flex items-center justify-between mb-6 pb-4 border-b border-border/50">
              <h2 className="text-xl font-bold flex items-center gap-2">
                <UserCircle className="w-5 h-5 text-primary" />
                Character References
              </h2>
              <div className="flex items-center gap-2">
                {hasChanges && (
                  <Button
                    onClick={handleSaveStory}
                    size="sm"
                    disabled={updateStoryMutation.isPending}
                    className="flex items-center gap-1.5 shadow-sm"
                  >
                    <Save className="w-4 h-4" />
                    {updateStoryMutation.isPending ? "Saving..." : "Save Changes"}
                  </Button>
                )}
                <Button
                  onClick={handleAddCharacter}
                  size="sm"
                  variant="outline"
                  className="flex items-center gap-1.5"
                >
                  <Plus className="w-4 h-4" />
                  Add Character
                </Button>
              </div>
            </div>
            {story.characters && story.characters.length > 0 ? (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {story.characters.map((character, idx) => (
                  <div key={idx} className="border border-border/50 rounded-xl p-5 bg-background shadow-sm hover:border-primary/30 transition-colors relative group">
                    <div className="flex justify-between items-center mb-4 gap-2">
                      <div className="flex items-center gap-2 flex-grow">
                        <span className="w-6 h-6 rounded-full bg-primary/10 text-primary flex items-center justify-center text-xs shrink-0">{idx + 1}</span>
                        <Input
                          value={character.name}
                          onChange={(e) => {
                            const newCharacters = [...(story.characters || [])];
                            newCharacters[idx] = { ...newCharacters[idx], name: e.target.value };
                            setStory({ ...story, characters: newCharacters });
                            setHasChanges(true);
                          }}
                          className="h-8 text-sm font-semibold py-1 bg-transparent border-transparent hover:border-border focus:border-input focus:bg-background"
                          placeholder="Character name"
                        />
                      </div>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-8 w-8 text-muted-foreground hover:text-red-500 hover:bg-red-500/10 shrink-0"
                        onClick={() => handleRemoveCharacter(idx)}
                        title="Remove character"
                      >
                        <Trash2 className="w-4 h-4" />
                      </Button>
                    </div>
                    <div className="mb-3">
                      <label className="text-xs text-muted-foreground">
                        Voice (speaking voice — copied word for word into every shot this character speaks in)
                      </label>
                      <Textarea
                        value={character.voice_type || ""}
                        onChange={(e) => {
                          const newCharacters = [...(story.characters || [])];
                          newCharacters[idx] = { ...newCharacters[idx], voice_type: e.target.value };
                          setStory({ ...story, characters: newCharacters });
                          setHasChanges(true);
                        }}
                        className="mt-1 min-h-[48px] text-sm"
                        placeholder="e.g. Tired man in his late thirties, low husky voice, slow breathless delivery, rural Punjabi accent"
                      />
                    </div>
                    <CharacterReferenceUpload
                      character={character}
                      characterIndex={idx}
                      projectId={projectId}
                      scenes={story.scenes}
                      onUpdate={() => {
                        queryClient.invalidateQueries({ queryKey: ["project", projectId] });
                        queryClient.invalidateQueries({ queryKey: ["shots", projectId] });
                        queryClient.invalidateQueries({ queryKey: ["shot-refs", projectId] });
                      }}
                      onCharacterChange={(nextCharacter) => {
                        const newCharacters = [...(story.characters || [])];
                        newCharacters[idx] = nextCharacter;
                        setStory({ ...story, characters: newCharacters });
                        setHasChanges(true);
                      }}
                      onSaveCharacter={async (nextCharacter) => {
                        const newCharacters = [...(story.characters || [])];
                        newCharacters[idx] = nextCharacter;
                        const updatedStory = { ...story, characters: newCharacters };
                        setStory(updatedStory);
                        try {
                          await updateStoryMutation.mutateAsync(updatedStory);
                          setHasChanges(false);
                          queryClient.invalidateQueries({ queryKey: ["project", projectId] });
                          queryClient.invalidateQueries({ queryKey: ["shots", projectId] });
                          queryClient.invalidateQueries({ queryKey: ["shot-refs", projectId] });
                        } catch (error) {
                          console.error("Failed to save character:", error);
                          toast.error("Failed to save character. Please try again.");
                          throw error;
                        }
                      }}
                      onPromptChange={(promptKey, newPrompt) => {
                        const newCharacters = [...(story.characters || [])];
                        newCharacters[idx] = { ...newCharacters[idx], [promptKey]: newPrompt };
                        setStory({ ...story, characters: newCharacters });
                        setHasChanges(true);
                      }}
                      onSavePrompt={async (promptKey, newPrompt) => {
                        const newCharacters = [...(story.characters || [])];
                        newCharacters[idx] = { ...newCharacters[idx], [promptKey]: newPrompt };
                        const updatedStory = { ...story, characters: newCharacters };
                        setStory(updatedStory);
                        try {
                          await updateStoryMutation.mutateAsync(updatedStory);
                          setHasChanges(false);
                        } catch (error) {
                          console.error("Failed to save character prompt:", error);
                          toast.error("Failed to save prompt. Please try again.");
                          throw error;
                        }
                      }}
                      onBeforeUpload={handleSaveStoryBeforeUpload}
                    />
                  </div>
                ))}
              </div>
            ) : (
              <div className="p-8 bg-muted/50 rounded-lg border border-dashed border-border text-center">
                <p className="text-muted-foreground mb-4">
                  No characters defined for this project yet.
                </p>
                <Button
                  onClick={handleAddCharacter}
                  size="sm"
                  variant="outline"
                  className="mx-auto flex items-center gap-1.5"
                >
                  <Plus className="w-4 h-4" />
                  Add Your First Character
                </Button>
              </div>
            )}
          </div>

          {/* Prop References Section */}
          <div className="bg-card border border-border rounded-xl p-6 shadow-sm mb-6">
            <div className="flex items-center justify-between mb-6 pb-4 border-b border-border/50">
              <h2 className="text-xl font-bold flex items-center gap-2">
                <Package className="w-5 h-5 text-primary" />
                Prop References
              </h2>
              <div className="flex items-center gap-2">
                {hasChanges && (
                  <Button
                    onClick={handleSaveStory}
                    size="sm"
                    disabled={updateStoryMutation.isPending}
                    className="flex items-center gap-1.5 shadow-sm"
                  >
                    <Save className="w-4 h-4" />
                    {updateStoryMutation.isPending ? "Saving..." : "Save Changes"}
                  </Button>
                )}
                <Button
                  onClick={handleAddProp}
                  size="sm"
                  variant="outline"
                  className="flex items-center gap-1.5"
                >
                  <Plus className="w-4 h-4" />
                  Add Prop
                </Button>
              </div>
            </div>
            <p className="text-xs text-muted-foreground mb-4">
              Recurring objects (vehicles, weapons, tools…) get a product reference sheet.
              Sheets are attached to matching shots as references, after characters and the scene background.
            </p>
            {story.props && story.props.length > 0 ? (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {story.props.map((prop, idx) => (
                  <div key={idx} className="border border-border/50 rounded-xl p-5 bg-background shadow-sm hover:border-primary/30 transition-colors relative group">
                    <div className="flex justify-between items-center mb-4 gap-2">
                      <div className="flex items-center gap-2 flex-grow">
                        <span className="w-6 h-6 rounded-full bg-primary/10 text-primary flex items-center justify-center text-xs shrink-0">{idx + 1}</span>
                        <Input
                          value={prop.name}
                          onChange={(e) => {
                            const newProps = [...(story.props || [])];
                            newProps[idx] = { ...newProps[idx], name: e.target.value };
                            setStory({ ...story, props: newProps });
                            setHasChanges(true);
                          }}
                          className="h-8 text-sm font-semibold py-1 bg-transparent border-transparent hover:border-border focus:border-input focus:bg-background"
                          placeholder="Prop name"
                        />
                      </div>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-8 w-8 text-muted-foreground hover:text-red-500 hover:bg-red-500/10 shrink-0"
                        onClick={() => handleRemoveProp(idx)}
                        title="Remove prop"
                      >
                        <Trash2 className="w-4 h-4" />
                      </Button>
                    </div>
                    <PropReferenceUpload
                      prop={prop}
                      propIndex={idx}
                      projectId={projectId}
                      onUpdate={() => {
                        queryClient.invalidateQueries({ queryKey: ["project", projectId] });
                        queryClient.invalidateQueries({ queryKey: ["shots", projectId] });
                        queryClient.invalidateQueries({ queryKey: ["shot-refs", projectId] });
                      }}
                      onPromptChange={(promptKey, newPrompt) => {
                        const newProps = [...(story.props || [])];
                        newProps[idx] = { ...newProps[idx], [promptKey]: newPrompt };
                        setStory({ ...story, props: newProps });
                        setHasChanges(true);
                      }}
                      onSavePrompt={async (promptKey, newPrompt) => {
                        const newProps = [...(story.props || [])];
                        newProps[idx] = { ...newProps[idx], [promptKey]: newPrompt };
                        const updatedStory = { ...story, props: newProps };
                        setStory(updatedStory);
                        try {
                          await updateStoryMutation.mutateAsync(updatedStory);
                          setHasChanges(false);
                        } catch (error) {
                          console.error("Failed to save prop prompt:", error);
                          toast.error("Failed to save prompt. Please try again.");
                          throw error;
                        }
                      }}
                      onBeforeUpload={handleSaveStoryBeforeUpload}
                    />
                  </div>
                ))}
              </div>
            ) : (
              <div className="p-8 bg-muted/50 rounded-lg border border-dashed border-border text-center">
                <p className="text-muted-foreground mb-4">
                  No props defined for this project yet.
                </p>
                <Button
                  onClick={handleAddProp}
                  size="sm"
                  variant="outline"
                  className="mx-auto flex items-center gap-1.5"
                >
                  <Plus className="w-4 h-4" />
                  Add Your First Prop
                </Button>
              </div>
            )}
          </div>

          {/* Scenes Editor */}
          <div className="bg-card border border-border rounded-xl p-6 shadow-sm">
            <div className="flex items-center justify-between mb-6 pb-4 border-b border-border/50">
              <h2 className="text-xl font-bold flex items-center gap-2">
                <ListMusic className="w-5 h-5 text-primary" />
                Scenes Breakdown
              </h2>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setShowBatchGenerate(true)}
                  className="flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 border border-emerald-500/20 rounded-md hover:bg-emerald-500/10 transition-colors text-emerald-600 shadow-sm"
                  title="Batch generate references, backgrounds, music and narration"
                >
                  <ListChecks className="w-3.5 h-3.5" />
                  Batch Generate
                </button>
                <button
                  onClick={() => setShowRegenStoryModal(true)}
                  className="flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 border border-blue-500/20 rounded-md hover:bg-blue-500/10 transition-colors text-blue-500 shadow-sm"
                  title="Generate entire story using an AI director"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  Generate Story
                </button>
              </div>
            </div>
            {story.scenes && story.scenes.length > 0 ? (
              <SceneList
                scenes={story.scenes}
                onUpdate={handleUpdateScene}
                onDelete={handleDeleteScene}
                onReorder={handleReorderScenes}
                onAdd={openAddSceneDialog}
                projectType={story.project_type}
                availableCharacters={(story.characters ?? []).map((c) => c.name)}
              />
            ) : story.project_type === ProjectType.AsmrGlassCutting ? (
              <div className="p-8 bg-muted/50 rounded-lg border border-dashed border-border text-center">
                <p className="text-muted-foreground">
                  This project type does not use scenes. Shots are managed directly.
                </p>
              </div>
            ) : (
              <div className="p-8 bg-muted/50 rounded-lg border border-dashed border-border text-center">
                <p className="text-muted-foreground mb-4">
                  No scenes yet. Add your first scene manually, or use "Generate Story" to build the whole story with an AI director.
                </p>
                <Button onClick={openAddSceneDialog} variant="outline" className="gap-2">
                  <Plus className="w-4 h-4" />
                  Add Scene
                </Button>
              </div>
            )}
          </div>

          {/* Instructions */}
          {story.scenes && story.scenes.length > 0 && (
            <div className="mt-8 p-4 bg-muted rounded-lg">
              <h3 className="font-semibold mb-2">Tips for editing scenes:</h3>
              <ul className="list-disc list-inside space-y-1 text-sm text-muted-foreground">
                <li>Drag scenes to reorder them in the story</li>
                <li>Click the edit icon to modify scene details</li>
                <li>Adjust scene durations to control pacing</li>
                <li>Click "Save Changes" to persist your edits</li>
              </ul>
            </div>
          )}
        </TabsContent>

        <TabsContent value="shots" className="mt-6">
          {/* Shots Grid */}
          <div className="bg-card border border-border rounded-xl p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-4 mb-6 pb-4 border-b border-border/50">
              <h2 className="text-xl font-bold flex items-center gap-2">
                <Film className="w-5 h-5 text-primary" />
                Storyboard
              </h2>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => {
                    setGalleryTab("images");
                    setShowGalleryDialog(true);
                  }}
                  className="flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 border border-border rounded-md hover:bg-muted transition-colors shadow-sm"
                  title="Open Project Media Gallery"
                >
                  <ImageIcon className="w-3.5 h-3.5" />
                  Media Gallery
                </button>
                <button
                  onClick={() => setShowReplanShotsModal(true)}
                  className="flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 border border-purple-500/20 rounded-md hover:bg-purple-500/10 transition-colors text-purple-500 shadow-sm"
                  title="Re-plan all shots from the current story"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  Re-plan Shots
                </button>
              </div>
            </div>
            <ShotGrid
              shots={shots || []}
              projectId={projectId}
              scenes={project?.story?.scenes}
              characters={project?.story?.characters}
              props={project?.story?.props}
              aspectRatio={project?.aspect_ratio || "16:9"}
              projectDirector={project?.story_director}
            />
          </div>

          {/* Instructions */}
          <div className="mt-8 p-4 bg-muted rounded-lg">
            <h3 className="font-semibold mb-2">Tips for editing shots:</h3>
            <ul className="list-disc list-inside space-y-1 text-sm text-muted-foreground">
              <li>Click the edit icon to modify the shot's prompts</li>
              <li>The tabs at the top of a card select both the preview and the prompt shown: Image, Video, Motion, Sound FX and Music</li>
              <li>Each tab shows only its own generate and upload buttons, side by side at the start of the toolbar (Motion shares the video pair)</li>
              <li>Changes are saved immediately</li>
            </ul>
          </div>
        </TabsContent>
      </Tabs>

      {/* Generate Story Modal */}
      {showRegenStoryModal && (
        <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4">
          <div className="bg-background rounded-lg shadow-xl max-w-md w-full p-6 relative">
            <button
              onClick={() => setShowRegenStoryModal(false)}
              className="absolute top-4 right-4 text-muted-foreground hover:text-foreground"
            >
              <X className="w-5 h-5" />
            </button>

            <h2 className="text-xl font-semibold mb-4">Generate Story</h2>
            <p className="text-sm text-muted-foreground mb-6">
              This will overwrite your current story structure. This action
              cannot be undone.
            </p>

            <div className="space-y-4">
              <MultiDirectorSelector
                availableDirectors={filteredStoryDirectors}
                selectedValue={selectedStoryDirector}
                onChange={setSelectedStoryDirector}
                label="Select Story Building Blocks"
              />
            </div>

            <div className="mt-8 flex justify-end gap-3">
              <Button
                variant="outline"
                onClick={() => setShowRegenStoryModal(false)}
              >
                Cancel
              </Button>
              <Button
                onClick={handleRegenStory}
                disabled={generateStoryMutation.isPending}
                className="flex items-center gap-2"
              >
                {generateStoryMutation.isPending ? (
                  <>
                    <RefreshCw className="w-4 h-4 animate-spin" />
                    Regenerating...
                  </>
                ) : (
                  "Start Regeneration"
                )}
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Batch Generate Modal */}
      {showBatchGenerate && story && (
        <BatchGenerateDialog
          open={showBatchGenerate}
          onClose={() => setShowBatchGenerate(false)}
          projectId={projectId}
          story={story}
          isR2V={project?.video_generation_type === "r2v"}
        />
      )}

      {/* Re-plan Shots Modal */}
      {showReplanShotsModal && (
        <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4">
          <div className="bg-background rounded-lg shadow-xl max-w-md w-full p-6 relative">
            <button
              onClick={() => setShowReplanShotsModal(false)}
              className="absolute top-4 right-4 text-muted-foreground hover:text-foreground"
            >
              <X className="w-5 h-5" />
            </button>

            <h2 className="text-xl font-semibold mb-4">Re-plan Shots</h2>
            <p className="text-sm text-muted-foreground mb-6">
              This will re-calculate all shots based on the current story. All
              existing shot prompts will be overwritten.
            </p>

            <div className="space-y-4">
              <div className="grid grid-cols-1 gap-4">
                <div>
                  <label className="block text-sm font-medium mb-1">Predefined Director</label>
                  <Select
                    value={shotsDirectorMode === "custom" ? "custom" : selectedShotsDirector}
                    onValueChange={(val) => {
                      // Clear components immediately; the fetch effect below
                      // refills them from the selected director's includes
                      setPredefinedComposition(null);
                      setSelectedCamera("none");
                      setSelectedStyle("none");
                      setSelectedContext("none");
                      setSelectedSoundFX("none");
                      if (val === "custom") {
                        setShotsDirectorMode("custom");
                      } else {
                        setShotsDirectorMode("predefined");
                        setSelectedShotsDirector(val);
                      }
                    }}
                  >
                    <SelectTrigger>
                      <SelectValue placeholder="Select predefined director" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="custom">Custom (Build your own)</SelectItem>
                      {directors?.shots
                        ?.filter((a: any) => !a.category && a.id === "default")
                        .map((a: any) => (
                          <SelectItem key={a.id} value={a.id}>{a.name}</SelectItem>
                        ))}
                      {directors?.shots
                        ?.filter((a: any) => !a.category && a.id !== "default")
                        .sort((a: any, b: any) => a.name.localeCompare(b.name))
                        .map((a: any) => (
                          <SelectItem key={a.id} value={a.id}>{a.name}</SelectItem>
                        ))}
                    </SelectContent>
                  </Select>
                </div>

                <div className="p-4 border rounded-md bg-muted/30">
                  <p className="text-xs text-muted-foreground mb-3">
                    Components of the selected director. Change any of them to build
                    a custom composition — applied when you re-plan.
                  </p>
                  <div className="space-y-3">
                    <div>
                      <label className="block text-xs font-medium mb-1 text-muted-foreground">Camera Director</label>
                      <Select value={selectedCamera} onValueChange={setSelectedCamera}>
                        <SelectTrigger className="h-8 text-xs"><SelectValue placeholder="Select camera..." /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="none">None</SelectItem>
                          {shotComponents.cameras.map((a: any) => (
                            <SelectItem key={a.id} value={a.id}>{a.name}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <label className="block text-xs font-medium mb-1 text-muted-foreground">Style Director</label>
                      <Select value={selectedStyle} onValueChange={setSelectedStyle}>
                        <SelectTrigger className="h-8 text-xs"><SelectValue placeholder="Select style..." /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="none">None</SelectItem>
                          {shotComponents.styles.map((a: any) => (
                            <SelectItem key={a.id} value={a.id}>{a.name}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <label className="block text-xs font-medium mb-1 text-muted-foreground">Context Director</label>
                      <Select value={selectedContext} onValueChange={setSelectedContext}>
                        <SelectTrigger className="h-8 text-xs"><SelectValue placeholder="Select context..." /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="none">None</SelectItem>
                          {shotComponents.contexts.map((a: any) => (
                            <SelectItem key={a.id} value={a.id}>{a.name}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <label className="block text-xs font-medium mb-1 text-muted-foreground">Sound FX Director</label>
                      <Select value={selectedSoundFX} onValueChange={setSelectedSoundFX}>
                        <SelectTrigger className="h-8 text-xs"><SelectValue placeholder="Select soundfx..." /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="none">None</SelectItem>
                          {shotComponents.soundfx.map((a: any) => (
                            <SelectItem key={a.id} value={a.id}>{a.name}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium mb-1">
                    Max Shots (0 = Auto)
                  </label>
                  <Input
                    type="number"
                    value={maxShots}
                    onChange={(e) => setMaxShots(parseInt(e.target.value) || 0)}
                    min="0"
                    max="100"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium mb-1">
                    Max Shot Duration (sec)
                  </label>
                  <Input
                    type="number"
                    value={replanMaxShotDuration}
                    onChange={(e) => setReplanMaxShotDuration(parseFloat(e.target.value) || 0)}
                    min="1"
                    max="15"
                    step="1"
                  />
                  <p className="text-xs text-muted-foreground mt-1">
                    Longest single clip (1-15s). Use 5 for Wan 2.2.
                  </p>
                </div>
              </div>
            </div>

            <div className="mt-8 flex justify-end gap-3">
              <Button
                variant="outline"
                onClick={() => setShowReplanShotsModal(false)}
              >
                Cancel
              </Button>
              <Button
                onClick={handleReplanShots}
                disabled={replanShotsMutation.isPending}
                className="flex items-center gap-2"
              >
                {replanShotsMutation.isPending ? (
                  <>
                    <RefreshCw className="w-4 h-4 animate-spin" />
                    Re-planning...
                  </>
                ) : (
                  "Start Re-planning"
                )}
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Confirmation Dialog */}

      {/* Combined Media Gallery Modal */}
      <Dialog open={showGalleryDialog} onOpenChange={(open) => {
        setShowGalleryDialog(open);
        if (!open) {
          setSelectedImageIndex(null);
          setSelectedVideoIndex(null);
        }
      }}>
        <DialogContent className="max-w-5xl h-[85vh] flex flex-col p-0 overflow-hidden bg-card border-border">
          <DialogHeader className="p-4 border-b border-border/60 flex flex-row items-center justify-between">
            <DialogTitle>Project Media Gallery</DialogTitle>

            <div className="flex items-center bg-muted/40 p-1 rounded-lg border shadow-sm mr-8">
              <button
                onClick={() => setGalleryTab("images")}
                className={cn("flex items-center gap-1.5 text-xs font-semibold px-4 py-1.5 rounded-md transition-all", galleryTab === "images" ? "bg-background text-blue-600 shadow-sm ring-1 ring-border" : "text-muted-foreground hover:text-foreground")}
              >
                <ImageIcon className="w-4 h-4" />
                Images ({allImages.length})
              </button>
              <button
                onClick={() => setGalleryTab("videos")}
                className={cn("flex items-center gap-1.5 text-xs font-semibold px-4 py-1.5 rounded-md transition-all", galleryTab === "videos" ? "bg-background text-purple-600 shadow-sm ring-1 ring-border" : "text-muted-foreground hover:text-foreground")}
              >
                <VideoIcon className="w-4 h-4" />
                Videos ({allVideos.length})
              </button>
            </div>
          </DialogHeader>

          <div className="flex-1 overflow-y-auto p-4 bg-muted/10">
            {galleryTab === "images" ? (
              <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
                {allImages.length === 0 && (
                  <div className="col-span-full py-12 text-center text-muted-foreground">No images generated yet.</div>
                )}
                {allImages.map((img, i) => (
                    <div
                      key={i}
                      onClick={() => setSelectedImageIndex(i)}
                      className={`relative rounded-lg overflow-hidden border border-border/50 group bg-black/20 cursor-pointer hover:border-primary/50 transition-colors shadow-sm ${project?.aspect_ratio === "9:16" ? "aspect-[9/16]" : "aspect-video"}`}
                    >
                    <img src={getMediaUrl(img.path)} alt={img.label} className="object-cover w-full h-full" loading="lazy" />
                    <div className="absolute inset-0 bg-black/40 opacity-0 group-hover:opacity-100 transition-opacity flex items-end p-2">
                      <span className="text-xs text-white font-medium">{img.label}</span>
                    </div>
                    <div className="absolute bottom-2 left-2 bg-black/60 px-2 py-1 rounded text-xs text-white group-hover:hidden backdrop-blur-sm">
                      {img.label}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
                {allVideos.length === 0 && (
                  <div className="col-span-full py-12 text-center text-muted-foreground">No videos rendered yet.</div>
                )}
                {allVideos.map((vid, i) => (
                  <div
                    key={i}
                    onClick={() => setSelectedVideoIndex(i)}
                    className={`relative rounded-lg overflow-hidden border border-border/50 group bg-black/20 cursor-pointer hover:border-primary/50 transition-colors shadow-sm ${project?.aspect_ratio === "9:16" ? "aspect-[9/16]" : "aspect-video"}`}
                  >
                    {vid.poster ? (
                      <img src={getMediaUrl(vid.poster)} alt={vid.label} className="object-cover w-full h-full" loading="lazy" />
                    ) : (
                      <div className="flex items-center justify-center w-full h-full bg-slate-900/40 text-xs text-muted-foreground">
                        No Poster
                      </div>
                    )}
                    <div className="absolute inset-0 bg-black/40 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center backdrop-blur-[1px]">
                      <div className="bg-primary/90 p-3 rounded-full shadow-lg">
                        <Play className="w-6 h-6 text-primary-foreground fill-current" />
                      </div>
                    </div>
                    <div className="absolute bottom-2 left-2 bg-black/60 px-2 py-1 rounded text-xs text-white group-hover:hidden backdrop-blur-sm">
                      {vid.label}
                    </div>
                    <div className="absolute top-2 right-2 bg-black/60 px-1.5 py-0.5 rounded text-[10px] text-white/80 font-medium tracking-wide">
                      VIDEO
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Fullscreen Video Player */}
          {galleryTab === "videos" && selectedVideoIndex !== null && allVideos[selectedVideoIndex] && (
            <div className="absolute inset-0 z-[100] bg-black/98 flex flex-col items-center justify-center animate-in fade-in-0 duration-200">
              <button
                onClick={(e) => { e.stopPropagation(); setSelectedVideoIndex(null); }}
                className="absolute top-4 right-4 text-white/70 hover:text-white p-2 rounded-full hover:bg-white/10 transition-colors z-10"
              >
                <X className="w-6 h-6" />
              </button>

              {selectedVideoIndex > 0 && (
                <button
                  onClick={(e) => { e.stopPropagation(); setSelectedVideoIndex(selectedVideoIndex - 1); }}
                  className="absolute left-6 text-white/70 hover:text-white p-3 rounded-full hover:bg-white/10 transition-colors z-10"
                >
                  <ChevronLeft className="w-8 h-8" />
                </button>
              )}

              <div className={`relative w-full max-w-5xl max-h-[80vh] flex items-center justify-center bg-black rounded-lg overflow-hidden shadow-2xl ${project?.aspect_ratio === "9:16" ? "aspect-[9/16]" : "aspect-video"}`}>
                <video
                  src={getMediaUrl(allVideos[selectedVideoIndex].path)}
                  controls
                  autoPlay
                  className="w-full h-full object-contain"
                  onClick={(e) => e.stopPropagation()}
                />
              </div>

              <div className="mt-4 text-white text-center">
                <span className="font-semibold">{allVideos[selectedVideoIndex].label}</span>
                <div className="text-xs text-white/60 mt-1">{selectedVideoIndex + 1} of {allVideos.length}</div>
              </div>

              {selectedVideoIndex < allVideos.length - 1 && (
                <button
                  onClick={(e) => { e.stopPropagation(); setSelectedVideoIndex(selectedVideoIndex + 1); }}
                  className="absolute right-6 text-white/70 hover:text-white p-3 rounded-full hover:bg-white/10 transition-colors z-10"
                >
                  <ChevronRight className="w-8 h-8" />
                </button>
              )}
            </div>
          )}

          {/* Lightbox Slideshow */}
          {galleryTab === "images" && selectedImageIndex !== null && allImages[selectedImageIndex] && (
            <div className="absolute inset-0 z-[100] bg-black/95 flex flex-col items-center justify-center animate-in fade-in-0 duration-200">
              <button
                onClick={(e) => { e.stopPropagation(); setSelectedImageIndex(null); }}
                className="absolute top-4 right-4 text-white/70 hover:text-white p-2 rounded-full hover:bg-white/10 transition-colors z-10"
              >
                <X className="w-6 h-6" />
              </button>

              {selectedImageIndex > 0 && (
                <button
                  onClick={(e) => { e.stopPropagation(); setSelectedImageIndex(selectedImageIndex - 1); }}
                  className="absolute left-6 text-white/70 hover:text-white p-3 rounded-full hover:bg-white/10 transition-colors z-10"
                >
                  <ChevronLeft className="w-8 h-8" />
                </button>
              )}

              <div className={`relative w-full max-w-6xl max-h-[80vh] flex items-center justify-center bg-black/40 rounded-lg overflow-hidden border border-border/40 ${project?.aspect_ratio === "9:16" ? "aspect-[9/16]" : "aspect-video"}`}>
                <img
                  src={getMediaUrl(allImages[selectedImageIndex].path)}
                  alt={allImages[selectedImageIndex].label}
                  className="w-full h-full object-contain select-none"
                />
              </div>

              <div className="mt-4 text-white text-center">
                <span className="font-semibold">{allImages[selectedImageIndex].label}</span>
                <div className="text-xs text-white/60 mt-1">{selectedImageIndex + 1} of {allImages.length}</div>
              </div>

              {selectedImageIndex < allImages.length - 1 && (
                <button
                  onClick={(e) => { e.stopPropagation(); setSelectedImageIndex(selectedImageIndex + 1); }}
                  className="absolute right-6 text-white/70 hover:text-white p-3 rounded-full hover:bg-white/10 transition-colors z-10"
                >
                  <ChevronRight className="w-8 h-8" />
                </button>
              )}
            </div>
          )}
        </DialogContent>
      </Dialog>



      <ConfirmDialog {...confirmDialog.dialogProps} />

      <AddSceneDialog
        open={showAddSceneDialog}
        onOpenChange={setShowAddSceneDialog}
        onAdd={handleAddScene}
        nextSceneNumber={(story?.scenes?.length ?? 0) + 1}
        availableCharacters={(story?.characters ?? []).map((c) => c.name)}
      />
    </div>
  );
}
