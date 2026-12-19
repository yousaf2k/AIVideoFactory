/**
 * Project detail page
 */
"use client";

import { useParams } from "next/navigation";
import Link from "next/link";
import { useProject } from "@/hooks/useProjects";
import { useProgress } from "@/hooks/useProgress";
import { formatDistanceToNow } from "date-fns";
import { getMediaUrl } from "@/lib/utils";
import { useCallback, useState } from "react";
import { api, getApiErrorMessage } from "@/services/api";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { RefreshCw, ImageIcon, X, Copy, Globe, Search, MessageSquare, Tag, Upload } from "lucide-react";
import { toast } from "sonner";
import { GenerationDialog, GenerationConfig } from "@/components/shots/GenerationDialog";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { 
  Tabs, 
  TabsContent, 
  TabsList, 
  TabsTrigger 
} from "@/components/ui/tabs";
import {
  Film,
  Image as LucideImage,
  Clock,
  Video,
  CheckCircle2,
  AlertCircle,
  Settings,
  Edit,
  ArrowLeft,
  BookOpen,
  LayoutDashboard,
  Layers,
  Music2
} from "lucide-react";

export default function ProjectDetailPage() {
  const params = useParams();
  const projectId = params.id as string;
  const { data: project, isLoading, error } = useProject(projectId);
  const queryClient = useQueryClient();

  // Live story status: while the AI Agent (or backend) generates the story,
  // show it in the banner and refresh automatically when it lands.
  const onStoryUpdated = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    queryClient.invalidateQueries({ queryKey: ["projects"] });
  }, [queryClient, projectId]);
  const { storyGenerating } = useProgress(
    projectId,
    useCallback(() => {
      // Any queued generation (image/video/soundfx/music) finished — refresh
      // so status badges and music players appear without a manual reload
      queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    }, [queryClient, projectId]),
    onStoryUpdated
  );
  const [generatingThumbnails, setGeneratingThumbnails] = useState<
    Record<string, boolean>
  >({});
  const [imageVersion, setImageVersion] = useState<number>(Date.now());
  const [isUpdatingAspectRatio, setIsUpdatingAspectRatio] = useState(false);
  const [isUpdatingVideoGeneration, setIsUpdatingVideoGeneration] = useState(false);
  const [fullscreenImageUrl, setFullscreenImageUrl] = useState<string | null>(null);
  const [isGeneratingStory, setIsGeneratingStory] = useState(false);
  const [isGeneratingShots, setIsGeneratingShots] = useState(false);

  // Regeneration Modal State
  const [showRegenModal, setShowRegenModal] = useState<{
    aspect: "16:9" | "9:16" | "21:8";
    isPoster: boolean;
  } | null>(null);

  const handleUpdateAspectRatio = async (newAspectRatio: "16:9" | "9:16" | "21:8") => {
    try {
      setIsUpdatingAspectRatio(true);
      await api.updateProject(projectId, {
        aspect_ratio: newAspectRatio
      });
      queryClient.invalidateQueries({ queryKey: ["project", projectId] });
      queryClient.invalidateQueries({ queryKey: ["projects"] });
    } catch (error) {
      console.error("Failed to update aspect ratio:", error);
      toast.error("Failed to update aspect ratio. Please try again.");
    } finally {
      setIsUpdatingAspectRatio(false);
    }
  };

  const handleUpdateVideoGeneration = async (
    vgt: "i2v" | "t2v" | "r2v",
    r2vMode?: "standard" | "singularity"
  ) => {
    try {
      setIsUpdatingVideoGeneration(true);
      await api.updateProject(projectId, {
        video_generation_type: vgt,
        r2v_mode: vgt === "r2v" ? (r2vMode || "singularity") : undefined,
      });
      queryClient.invalidateQueries({ queryKey: ["project", projectId] });
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      toast.success(
        vgt === "r2v"
          ? "Reference to Video enabled — character sheets, scene backgrounds and prop sheets now attach to shots as references."
          : "Video generation updated."
      );
    } catch (error) {
      console.error("Failed to update video generation type:", error);
      toast.error("Failed to update video generation. Please try again.");
    } finally {
      setIsUpdatingVideoGeneration(false);
    }
  };

  const handleGenerateThumbnail = async (
    aspectRatio: "16:9" | "9:16" | "21:8",
    config: GenerationConfig,
    isPoster: boolean = false
  ) => {
    const key = `${aspectRatio}${isPoster ? "-poster" : ""}`;
    try {
      setGeneratingThumbnails((prev) => ({ ...prev, [key]: true }));
      setShowRegenModal(null);
      await api.generateThumbnail(
        projectId,
        aspectRatio,
        config.force || false,
        config.mode || "comfyui",
        config.workflow || "flux2",
        config.seed === "" ? undefined : config.seed,
        isPoster,
        config.mode === "flow" ? config.flow_model : undefined
      );
      setImageVersion(Date.now());
      queryClient.invalidateQueries({ queryKey: ["project", projectId] });
      queryClient.invalidateQueries({ queryKey: ["projects"] });
    } catch (error) {
      console.error(`Failed to generate ${aspectRatio} thumbnail:`, error);
      toast.error("Failed to generate thumbnail. Please check the logs.");
    } finally {
      setGeneratingThumbnails((prev) => ({ ...prev, [key]: false }));
    }
  };

  const handleUploadThumbnail = async (
    aspectRatio: "16:9" | "9:16" | "21:8",
    file: File,
    isPoster: boolean = false
  ) => {
    const key = `${aspectRatio}${isPoster ? "-poster" : ""}`;
    try {
      setGeneratingThumbnails((prev) => ({ ...prev, [key]: true }));
      await api.uploadThumbnail(projectId, file, aspectRatio, isPoster);
      setImageVersion(Date.now());
      queryClient.invalidateQueries({ queryKey: ["project", projectId] });
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      toast.success("Thumbnail uploaded successfully!");
    } catch (error) {
      console.error(`Failed to upload ${aspectRatio} thumbnail:`, error);
      toast.error("Failed to upload thumbnail. Please try again.");
    } finally {
      setGeneratingThumbnails((prev) => ({ ...prev, [key]: false }));
    }
  };

  const handleGenerateStory = async () => {
    try {
      setIsGeneratingStory(true);
      await api.generateStory(projectId, project?.story_director || "default");
      queryClient.invalidateQueries({ queryKey: ["project", projectId] });
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      toast.success("Story generated successfully!");
    } catch (error) {
      console.error("Failed to generate story:", error);
      toast.error(getApiErrorMessage(error, "Failed to generate story. Please try again."));
    } finally {
      setIsGeneratingStory(false);
    }
  };

  const handleGenerateShots = async () => {
    try {
      setIsGeneratingShots(true);
      await api.replanShots(projectId, {
        shots_director: project?.shots_director || "default",
        max_shot_duration: project?.max_shot_duration || undefined,
      });
      queryClient.invalidateQueries({ queryKey: ["project", projectId] });
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      toast.success("Shots generated successfully!");
    } catch (error) {
      console.error("Failed to generate shots:", error);
      toast.error(getApiErrorMessage(error, "Failed to generate shots. Please try again."));
    } finally {
      setIsGeneratingShots(false);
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

  // Calculate progress percentages
  const imageProgress =
    project.stats.total_shots > 0
      ? (project.stats.images_generated / project.stats.total_shots) * 100
      : 0;
  const videoProgress =
    project.stats.total_shots > 0
      ? (project.stats.videos_rendered / project.stats.total_shots) * 100
      : 0;

  // Calculate counts for stats
  const totalShotsCount = project.shots?.length || project.stats?.total_shots || 0;
  const imagesDoneCount = project.stats?.images_generated || 0;
  const videosDoneCount = project.stats?.videos_rendered || 0;

  return (
    <div className="container mx-auto px-4 py-8 max-w-7xl">
      {/* Header */}
      <div className="mb-8">
        <Link
          href="/projects"
          className="inline-flex items-center gap-1 text-sm font-medium text-muted-foreground hover:text-primary mb-4 transition-colors"
        >
          <ArrowLeft className="w-4 h-4" />
          Back to Projects
        </Link>
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="flex-1">
            <div className="flex items-center gap-3 mb-2">
              <h1 className="text-3xl font-extrabold tracking-tight">
                {project.story?.title || project.idea || project.project_id}
              </h1>
              <span
                className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold backdrop-blur-md ${
                  project.completed
                    ? "bg-green-500/10 text-green-500 border border-green-500/20"
                    : "bg-blue-500/10 text-blue-500 border border-blue-500/20"
                }`}
              >
                {project.completed ? (
                  <CheckCircle2 className="w-3.5 h-3.5" />
                ) : (
                  <AlertCircle className="w-3.5 h-3.5" />
                )}
                {project.completed ? "Completed" : "In Progress"}
              </span>
            </div>
            <p className="text-sm text-muted-foreground">
              Started{" "}
              {project.started_at
                ? (() => {
                  try {
                    return formatDistanceToNow(new Date(project.started_at), {
                      addSuffix: true,
                    });
                  } catch (e) {
                    return "Unknown date";
                  }
                })()
                : "Unknown date"}
            </p>
          </div>
          <div className="flex gap-2">
            <Link
              href={`/editor/${projectId}`}
              className="inline-flex items-center gap-1 px-4 py-2 text-sm font-medium bg-indigo-600 text-white rounded-md hover:bg-indigo-500 transition-all shadow-sm"
            >
              <Video className="w-4 h-4" />
              Open in Editor
            </Link>
            <Link
              href={`/projects/${projectId}/settings`}
              className="inline-flex items-center gap-1 px-4 py-2 text-sm font-medium border rounded-md hover:bg-muted hover:text-primary transition-all shadow-sm"
            >
              <Settings className="w-4 h-4" />
              Settings
            </Link>
            <Link
              href={`/projects/${projectId}/edit`}
              className="inline-flex items-center gap-1 px-4 py-2 text-sm font-medium bg-primary text-primary-foreground rounded-md hover:bg-primary/90 transition-all shadow-sm"
            >
              <Edit className="w-4 h-4" />
              Edit Project
            </Link>
          </div>
        </div>

        {/* Quick Stats Banner (Synced with Edit Page) */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
          <div className="bg-card/50 border border-border/50 rounded-xl p-4 flex items-center gap-4 shadow-sm backdrop-blur-md">
            <div className="w-10 h-10 bg-primary/10 rounded-lg flex items-center justify-center text-primary">
              <BookOpen className="w-5 h-5" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Total Scenes</p>
              <p className="text-xl font-bold">{project.story?.scenes?.length || 0}</p>
            </div>
          </div>
          <div className="bg-card/50 border border-border/50 rounded-xl p-4 flex items-center gap-4 shadow-sm backdrop-blur-md">
            <div className="w-10 h-10 bg-accent/10 rounded-lg flex items-center justify-center text-accent">
              <Clock className="w-5 h-5" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Total Duration</p>
              <p className="text-xl font-bold">
                {project.story?.total_duration ? (
                  `${Math.floor(project.story.total_duration / 60)}:${(project.story.total_duration % 60).toString().padStart(2, "0")}`
                ) : '0:00'}
              </p>
            </div>
          </div>
          <div className="bg-card/50 border border-border/50 rounded-xl p-4 flex items-center gap-4 shadow-sm backdrop-blur-md">
            <div className="w-10 h-10 bg-purple-500/10 rounded-lg flex items-center justify-center text-purple-500">
              <Film className="w-5 h-5" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Planned Shots</p>
              <p className="text-xl font-bold">{totalShotsCount}</p>
            </div>
          </div>
          <div className="bg-card/50 border border-border/50 rounded-xl p-4 flex items-center gap-4 shadow-sm backdrop-blur-md">
            <div className={`w-10 h-10 rounded-lg flex items-center justify-center ${
              project.completed ? "bg-green-500/10 text-green-500" : "bg-blue-500/10 text-blue-500"
            }`}>
              {project.completed ? <CheckCircle2 className="w-5 h-5" /> : <AlertCircle className="w-5 h-5" />}
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Status</p>
              <p className={`text-xl font-bold ${project.completed ? "text-green-500" : "text-blue-500"}`}>
                {project.completed ? "Completed" : "In Progress"}
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Story missing / failed banner — without a story the pipeline is stuck
          here, so offer an explicit (re)try instead of a perpetual "In Progress" */}
      {!project.completed && project.steps && !project.steps.story && (
        <div className="mb-8 rounded-xl border border-amber-500/30 bg-amber-500/5 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 mb-1">
              {storyGenerating ? (
                <RefreshCw className="w-4 h-4 shrink-0 animate-spin text-amber-500" />
              ) : (
                <AlertCircle className="w-4 h-4 text-amber-500 shrink-0" />
              )}
              <p className="text-sm font-semibold text-amber-500">
                {storyGenerating
                  ? "Generating story…"
                  : project.errors?.story
                    ? "Story generation failed"
                    : "Story not generated yet"}
              </p>
            </div>
            {storyGenerating ? (
              <p className="text-xs text-muted-foreground">
                The AI Agent is writing the story (10–60s) — this page updates
                automatically when it's ready.
              </p>
            ) : project.errors?.story ? (
              <p className="text-xs text-muted-foreground break-words">
                {project.errors.story}
              </p>
            ) : (
              <p className="text-xs text-muted-foreground">
                Generate the story to unlock scenes, shots, and rendering.
              </p>
            )}
          </div>
          <Button
            onClick={handleGenerateStory}
            disabled={isGeneratingStory || storyGenerating}
            className="shrink-0"
          >
            <RefreshCw className={`w-4 h-4 mr-2 ${isGeneratingStory ? "animate-spin" : ""}`} />
            {isGeneratingStory
              ? "Generating Story..."
              : project.errors?.story
                ? "Retry Story Generation"
                : "Generate Story"}
          </Button>
          {!storyGenerating && (
            <Link
              href={`/projects/${projectId}/edit`}
              className="shrink-0 inline-flex items-center justify-center rounded-md text-sm font-medium border border-input bg-background hover:bg-accent hover:text-accent-foreground h-9 px-4 py-2"
            >
              Write Manually
            </Link>
          )}
        </div>
      )}

      {/* Shots missing banner — the story is ready but shots were never planned,
          so offer one-click shot planning instead of an empty Shots Board */}
      {!project.completed && !project.errors?.story && !storyGenerating &&
        (project.steps?.story || !!project.story) && totalShotsCount === 0 && (
        <div className="mb-8 rounded-xl border border-indigo-500/30 bg-indigo-500/5 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 mb-1">
              {isGeneratingShots ? (
                <RefreshCw className="w-4 h-4 shrink-0 animate-spin text-indigo-500" />
              ) : (
                <Layers className="w-4 h-4 text-indigo-500 shrink-0" />
              )}
              <p className="text-sm font-semibold text-indigo-500">
                {isGeneratingShots ? "Generating shots…" : "Shots not generated yet"}
              </p>
            </div>
            <p className="text-xs text-muted-foreground">
              {isGeneratingShots
                ? "The AI is planning the shots from your story — this page updates when they're ready."
                : "Plan the shots from your story to unlock the Shots Board, images, and rendering."}
            </p>
          </div>
          <Button
            onClick={handleGenerateShots}
            disabled={isGeneratingShots || storyGenerating}
            className="shrink-0"
          >
            <RefreshCw className={`w-4 h-4 mr-2 ${isGeneratingShots ? "animate-spin" : ""}`} />
            {isGeneratingShots ? "Generating Shots..." : "Generate Shots"}
          </Button>
        </div>
      )}

      <Tabs defaultValue="workspace" className="space-y-6">
        <TabsList className="bg-muted p-1 border rounded-lg">
          <TabsTrigger value="workspace" className="gap-1.5">
            <LayoutDashboard className="w-4 h-4" />
            Workspace
          </TabsTrigger>
          <TabsTrigger value="shots" className="gap-1.5">
            <Layers className="w-4 h-4" />
            Shots Board ({totalShotsCount})
          </TabsTrigger>
        </TabsList>

        <TabsContent value="workspace" className="space-y-6">
          <div className="flex flex-col lg:flex-row gap-6">
        {/* Left Sidebar (LumeFlow Style "Model/Prompt" area) */}
        <div className="w-full lg:w-1/3 space-y-6">
          <div className="bg-card border border-border rounded-xl p-5 shadow-lg">
            <h2 className="text-sm font-semibold text-foreground mb-3 flex items-center gap-2">
              <span className="w-4 h-4 rounded-full bg-primary flex items-center justify-center text-[10px] text-primary-foreground">
                💡
              </span>
              Idea
            </h2>
            <div className="bg-input/50 border border-border/50 rounded-lg p-3 min-h-[120px]">
              <p className="text-sm text-foreground/90 whitespace-pre-wrap">
                {project.idea}
              </p>
            </div>

            <div className="mt-6">
              <h2 className="text-sm font-semibold text-foreground mb-3 flex items-center gap-2">
                <span className="w-4 h-4 rounded-full bg-accent flex items-center justify-center text-[10px]">
                  📐
                </span>
                Aspect Ratio
              </h2>
              <div className="bg-background/50 rounded-lg p-4 border border-border/30">
                <Select
                  value={project.aspect_ratio || "16:9"}
                  onValueChange={(val) => handleUpdateAspectRatio(val as "16:9" | "9:16" | "21:8")}
                  disabled={isUpdatingAspectRatio}
                >
                  <SelectTrigger>
                    <SelectValue placeholder="Select Aspect Ratio" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="16:9">
                      <div className="flex items-center gap-2">
                        <span className="text-sm">16:9 Landscape</span>
                        <span className="text-xs text-muted-foreground">(YouTube, Desktop)</span>
                      </div>
                    </SelectItem>
                    <SelectItem value="21:8">
                      <div className="flex items-center gap-2">
                        <span className="text-sm">21:8 Ultrawide</span>
                        <span className="text-xs text-muted-foreground">(Cinematic)</span>
                      </div>
                    </SelectItem>
                    <SelectItem value="9:16">
                      <div className="flex items-center gap-2">
                        <span className="text-sm">9:16 Portrait</span>
                        <span className="text-xs text-muted-foreground">(TikTok, Reels, Shorts)</span>
                      </div>
                    </SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-[10px] text-muted-foreground mt-2">
                  Current: <span className="font-semibold">{project.aspect_ratio || "16:9"}</span>
                  {isUpdatingAspectRatio && " (Updating...)"}
                </p>
              </div>
            </div>

            <div className="mt-6">
              <h2 className="text-sm font-semibold text-foreground mb-3 flex items-center gap-2">
                <span className="w-4 h-4 rounded-full bg-accent flex items-center justify-center text-[10px]">
                  🎬
                </span>
                Video Generation
              </h2>
              <div className="bg-background/50 rounded-lg p-4 border border-border/30 space-y-3">
                <Select
                  value={project.video_generation_type || "i2v"}
                  onValueChange={(val) =>
                    handleUpdateVideoGeneration(val as "i2v" | "t2v" | "r2v", project.r2v_mode || "singularity")
                  }
                  disabled={isUpdatingVideoGeneration}
                >
                  <SelectTrigger>
                    <SelectValue placeholder="Select Video Generation" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="i2v">
                      <div className="flex items-center gap-2">
                        <span className="text-sm">Image to Video</span>
                        <span className="text-xs text-muted-foreground">(default — first-frame image per shot)</span>
                      </div>
                    </SelectItem>
                    <SelectItem value="t2v">
                      <div className="flex items-center gap-2">
                        <span className="text-sm">Text to Video</span>
                        <span className="text-xs text-muted-foreground">(prompt only, no reference images)</span>
                      </div>
                    </SelectItem>
                    <SelectItem value="r2v">
                      <div className="flex items-center gap-2">
                        <span className="text-sm">Reference to Video</span>
                        <span className="text-xs text-muted-foreground">(character sheets, backgrounds & props attach to shots)</span>
                      </div>
                    </SelectItem>
                  </SelectContent>
                </Select>

                {(project.video_generation_type || "i2v") === "r2v" && (
                  <div>
                    <label className="block text-xs font-medium text-muted-foreground mb-1">
                      Reference Mode
                    </label>
                    <Select
                      value={project.r2v_mode || "singularity"}
                      onValueChange={(val) => handleUpdateVideoGeneration("r2v", val as "standard" | "singularity")}
                      disabled={isUpdatingVideoGeneration}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Select Reference Mode" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="singularity">Singularity (default)</SelectItem>
                        <SelectItem value="standard">Standard</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                )}

                <p className="text-[10px] text-muted-foreground mt-2">
                  Current: <span className="font-semibold">
                    {(project.video_generation_type || "i2v") === "r2v"
                      ? `Reference to Video (${project.r2v_mode || "singularity"})`
                      : (project.video_generation_type || "i2v") === "t2v"
                        ? "Text to Video"
                        : "Image to Video"}
                  </span>
                  {isUpdatingVideoGeneration && " (Updating...)"}
                  {(project.video_generation_type || "i2v") === "i2v" &&
                    " — switch to Reference to Video to use character sheets, scene backgrounds and prop sheets as generation references."}
                </p>
              </div>
            </div>

            <div className="mt-6">
              <h2 className="text-sm font-semibold text-foreground mb-3 flex items-center gap-2">
                <span className="w-4 h-4 rounded-full bg-secondary flex items-center justify-center text-[10px]">
                  ⚙️
                </span>
                Generation Progress
              </h2>

              {/* Progress Bars styled heavily */}
              <div className="space-y-4 bg-background/50 rounded-lg p-4 border border-border/30">
                {/* Story */}
                <div>
                  <div className="flex justify-between text-xs mb-2">
                    <span className="text-muted-foreground">
                      Story Generation
                    </span>
                    <span className="text-foreground">
                      {project.steps.story ? "Complete" : "Pending"}
                    </span>
                  </div>
                  <div className="w-full bg-input rounded-full h-1.5 overflow-hidden">
                    <div
                      className={`h-full transition-all ${project.steps.story ? "bg-primary" : "bg-transparent"}`}
                      style={{ width: project.steps.story ? "100%" : "0%" }}
                    />
                  </div>
                </div>

                {/* Images */}
                <div>
                  <div className="flex justify-between text-xs mb-2">
                    <span className="text-muted-foreground">
                      Images ({project.stats.images_generated}/
                      {project.stats.total_shots || "-"})
                    </span>
                    <span className="text-foreground">
                      {Math.round(imageProgress)}%
                    </span>
                  </div>
                  <div className="w-full bg-input rounded-full h-1.5 overflow-hidden">
                    <div
                      className="bg-blue-500 h-full transition-all shadow-[0_0_10px_rgba(59,130,246,0.5)]"
                      style={{ width: `${imageProgress}%` }}
                    />
                  </div>
                </div>

                {/* Videos */}
                <div>
                  <div className="flex justify-between text-xs mb-2">
                    <span className="text-muted-foreground">
                      Videos ({project.stats.videos_rendered}/
                      {project.stats.total_shots || "-"})
                    </span>
                    <span className="text-foreground">
                      {Math.round(videoProgress)}%
                    </span>
                  </div>
                  <div className="w-full bg-input rounded-full h-1.5 overflow-hidden">
                    <div
                      className="bg-purple-500 h-full transition-all shadow-[0_0_10px_rgba(168,85,247,0.5)]"
                      style={{ width: `${videoProgress}%` }}
                    />
                  </div>
                </div>
              </div>
            </div>

            {/* 9:16 Portrait Thumbnail moved to main canvas */}
          </div>
        </div>

        {/* Right Main Canvas (LumeFlow Style "Output" area) */}
        <div className="w-full lg:w-2/3 space-y-6">
          {/* Main Thumbnail Banner */}
          {(project.thumbnail_url || project.thumbnail_url_9_16) && (
            <div className="flex flex-col sm:flex-row shadow-lg mb-6 gap-2">
              {project.thumbnail_url_9_16 && (
                <div
                  className={`bg-card border border-border rounded-xl relative ${project.thumbnail_url ? "sm:w-1/4" : "w-full max-w-sm mx-auto"} aspect-[9/16] overflow-hidden`}
                >
                  <img
                    src={getMediaUrl(project.thumbnail_url_9_16, imageVersion)}
                    alt="9:16 Thumbnail"
                    className="w-full h-full object-contain bg-black cursor-pointer hover:opacity-90 transition-opacity"
                    onClick={() => {
                      const url = project.thumbnail_url_9_16 ? getMediaUrl(project.thumbnail_url_9_16, imageVersion) : null;
                      if (url) setFullscreenImageUrl(url);
                    }}
                  />
                </div>
              )}
              {project.thumbnail_url && (
                <div
                  className={`bg-card border border-border rounded-xl overflow-hidden relative ${project.thumbnail_url_9_16 ? "sm:w-3/4" : "w-full"} aspect-video`}
                >
                  <img
                    src={getMediaUrl(project.thumbnail_url, imageVersion)}
                    alt="16:9 Thumbnail"
                    className="w-full h-full object-cover cursor-pointer hover:opacity-90 transition-opacity"
                    onClick={() => {
                      const url = project.thumbnail_url ? getMediaUrl(project.thumbnail_url, imageVersion) : null;
                      if (url) setFullscreenImageUrl(url);
                    }}
                  />
                </div>
              )}
            </div>
          )}

          {project.story && (
            <div className="bg-card border border-border rounded-xl p-6 shadow-lg">
              <div className="mb-6 pb-4 border-b border-border/50">
                <h3 className="text-xl font-bold text-foreground mb-1">
                  {project.story.title}
                </h3>
                <div className="flex flex-wrap gap-2 mt-2">
                  <span className="inline-block px-2.5 py-0.5 rounded text-xs font-medium bg-secondary text-secondary-foreground">
                    {project.story.style}
                  </span>
                  {project.story.tags?.map((tag, idx) => (
                    <span
                      key={idx}
                      className="inline-block px-2.5 py-0.5 rounded text-xs font-medium bg-primary/20 text-primary"
                    >
                      #{tag}
                    </span>
                  ))}
                </div>
                {project.story.description && (
                  <p className="mt-3 text-sm text-muted-foreground leading-relaxed">
                    {project.story.description}
                  </p>
                )}
              </div>

              {project.story.master_script && (
                <div className="bg-background/80 p-5 rounded-lg border border-border/50 mb-6">
                  <h4 className="text-xs font-bold text-muted-foreground uppercase tracking-wider mb-3">
                    Master Script
                  </h4>
                  <p className="text-sm text-foreground/90 whitespace-pre-wrap leading-relaxed">
                    {project.story.master_script}
                  </p>
                </div>
              )}

              {/* Thumbnails Section */}
              {(project.story.thumbnail_prompt_16_9 ||
                project.story.thumbnail_prompt_9_16 ||
                project.story.thumbnail_prompt_21_8) && (
                  <div className="bg-background/80 p-5 rounded-lg border border-border/50 mb-6">
                    <div className="flex items-center justify-between mb-4">
                      <h4 className="text-xs font-bold text-muted-foreground uppercase tracking-wider mb-0">
                        Thumbnail Prompts & Assets
                      </h4>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                      {/* 16:9 Youtube-Style Card */}
                      <div className="flex flex-col gap-3 group">
                        <div 
                          className={`relative aspect-video w-full overflow-hidden rounded-xl bg-card border border-border/80 shadow-sm transition-all group-hover:border-primary/50 flex flex-col justify-center items-center ${project.thumbnail_url ? 'cursor-pointer' : ''}`}
                          onClick={() => {
                            const url = project.thumbnail_url ? getMediaUrl(project.thumbnail_url, imageVersion) : null;
                            if (url) setFullscreenImageUrl(url);
                          }}
                        >
                          {project.thumbnail_url ? (
                            <img
                              src={getMediaUrl(
                                project.thumbnail_url,
                                imageVersion,
                              )}
                              alt="16:9 Thumbnail"
                              className="w-full h-full object-cover transition-opacity group-hover:opacity-90"
                            />
                          ) : (
                            <div className="flex flex-col items-center justify-center p-6 text-muted-foreground">
                              <ImageIcon className="w-8 h-8 opacity-40 mb-2" />
                              <span className="text-sm font-medium">
                                Coming Soon
                              </span>
                            </div>
                          )}

                          <div className="absolute inset-0 bg-black/40 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity z-20 gap-2">
                            <Button
                              variant="secondary"
                              size="sm"
                              className="gap-2 shadow-lg"
                              onClick={(e) => {
                                e.stopPropagation();
                                setShowRegenModal({ aspect: "16:9", isPoster: false });
                              }}
                              disabled={generatingThumbnails["16:9"]}
                            >
                              {generatingThumbnails["16:9"] ? (
                                <RefreshCw className="w-4 h-4 animate-spin" />
                              ) : (
                                <ImageIcon className="w-4 h-4" />
                              )}
                              {project.thumbnail_url ? "Regenerate" : "Generate"}
                            </Button>
                            
                            <div className="relative">
                              <input
                                type="file"
                                accept="image/*"
                                className="absolute inset-0 opacity-0 cursor-pointer"
                                onChange={(e) => {
                                  const file = e.target.files?.[0];
                                  if (file) handleUploadThumbnail("16:9", file, false);
                                }}
                                disabled={generatingThumbnails["16:9"]}
                              />
                              <Button
                                variant="outline"
                                size="sm"
                                className="gap-2 bg-background/80 hover:bg-background shadow-lg pr-4 pl-4"
                                disabled={generatingThumbnails["16:9"]}
                              >
                                <Upload className="w-4 h-4 text-primary" />
                                {project.thumbnail_url ? "Upload New" : "Upload"}
                              </Button>
                            </div>
                          </div>
                        </div>

                        <div className="flex flex-col px-1">
                          <div className="flex items-center justify-between mb-1.5">
                            <div className="flex items-center gap-2">
                              <span className="w-2 h-2 rounded-full bg-blue-500 flex-shrink-0"></span>
                              <h3 className="text-sm font-semibold text-foreground line-clamp-1">
                                Landscape (16:9)
                              </h3>
                            </div>
                            {project.story?.thumbnail_prompt_16_9 && (
                              <Button
                                variant="ghost"
                                size="icon"
                                className="h-6 w-6 text-muted-foreground hover:text-primary"
                                onClick={() => {
                                  if (project.story?.thumbnail_prompt_16_9) {
                                    navigator.clipboard.writeText(project.story.thumbnail_prompt_16_9);
                                    toast.success("Prompt copied!");
                                  }
                                }}
                              >
                                <Copy className="w-3.5 h-3.5" />
                              </Button>
                            )}
                          </div>
                          <p
                            className="text-xs text-muted-foreground line-clamp-3 leading-relaxed"
                            title={project.story.thumbnail_prompt_16_9 || ""}
                          >
                            {project.story.thumbnail_prompt_16_9 ||
                              "No prompt available"}
                          </p>
                        </div>
                      </div>

                      {/* 9:16 Youtube-Style Card (forced into 16:9 container scale) */}
                      <div className="flex flex-col gap-3 group">
                        <div 
                          className={`relative aspect-video w-full overflow-hidden rounded-xl bg-muted/80 border border-border/80 shadow-sm transition-all group-hover:border-primary/50 flex justify-center items-center ${project.thumbnail_url_9_16 ? 'cursor-pointer' : ''}`}
                          onClick={() => {
                            const url = project.thumbnail_url_9_16 ? getMediaUrl(project.thumbnail_url_9_16, imageVersion) : null;
                            if (url) setFullscreenImageUrl(url);
                          }}
                        >
                          {project.thumbnail_url_9_16 ? (
                            <img
                              src={getMediaUrl(
                                project.thumbnail_url_9_16,
                                imageVersion,
                              )}
                              alt="9:16 Thumbnail"
                              className="w-full h-full object-contain max-w-[56.25%] mx-auto bg-black transition-opacity group-hover:opacity-90"
                            />
                          ) : (
                            <div className="flex flex-col items-center justify-center p-6 text-muted-foreground">
                              <ImageIcon className="w-8 h-8 opacity-40 mb-2" />
                              <span className="text-sm font-medium">
                                Coming Soon
                              </span>
                            </div>
                          )}

                          <div className="absolute inset-0 bg-black/40 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity z-20 gap-2">
                            <Button
                              variant="secondary"
                              size="sm"
                              className="gap-2 shadow-lg"
                              onClick={(e) => {
                                e.stopPropagation();
                                setShowRegenModal({ aspect: "9:16", isPoster: false });
                              }}
                              disabled={generatingThumbnails["9:16"]}
                            >
                              {generatingThumbnails["9:16"] ? (
                                <RefreshCw className="w-4 h-4 animate-spin" />
                              ) : (
                                <ImageIcon className="w-4 h-4" />
                              )}
                              {project.thumbnail_url_9_16
                                ? "Regenerate"
                                : "Generate"}
                            </Button>
                            
                            <div className="relative">
                              <input
                                type="file"
                                accept="image/*"
                                className="absolute inset-0 opacity-0 cursor-pointer"
                                onChange={(e) => {
                                  const file = e.target.files?.[0];
                                  if (file) handleUploadThumbnail("9:16", file, false);
                                }}
                                disabled={generatingThumbnails["9:16"]}
                              />
                              <Button
                                variant="outline"
                                size="sm"
                                className="gap-2 bg-background/80 hover:bg-background shadow-lg pr-4 pl-4"
                                disabled={generatingThumbnails["9:16"]}
                              >
                                <Upload className="w-4 h-4 text-primary" />
                                {project.thumbnail_url_9_16 ? "Upload New" : "Upload"}
                              </Button>
                            </div>
                          </div>
                        </div>

                        <div className="flex flex-col px-1">
                          <div className="flex items-center justify-between mb-1.5">
                            <div className="flex items-center gap-2">
                              <span className="w-2 h-2 rounded-full bg-purple-500 flex-shrink-0"></span>
                              <h3 className="text-sm font-semibold text-foreground line-clamp-1">
                                Portrait (9:16)
                              </h3>
                            </div>
                            {project.story?.thumbnail_prompt_9_16 && (
                              <Button
                                variant="ghost"
                                size="icon"
                                className="h-6 w-6 text-muted-foreground hover:text-primary"
                                onClick={() => {
                                  if (project.story?.thumbnail_prompt_9_16) {
                                    navigator.clipboard.writeText(project.story.thumbnail_prompt_9_16);
                                    toast.success("Prompt copied!");
                                  }
                                }}
                              >
                                <Copy className="w-3.5 h-3.5" />
                              </Button>
                            )}
                          </div>
                          <p
                            className="text-xs text-muted-foreground line-clamp-3 leading-relaxed"
                            title={project.story.thumbnail_prompt_9_16 || ""}
                          >
                            {project.story.thumbnail_prompt_9_16 ||
                              "No prompt available"}
                          </p>
                        </div>
                      </div>

                    </div>

                    {/* Movie Poster style Thumbnails */}
                    {(project.story.poster_thumbnail_prompt_16_9 || project.story.poster_thumbnail_prompt_9_16) && (
                      <div className="mt-6 pt-6 border-t border-border/50">
                        <h4 className="text-xs font-bold text-muted-foreground uppercase tracking-wider mb-4">
                          Movie Poster Style Assets
                        </h4>
                        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                            {/* 16:9 Poster */}
                            <div className="flex flex-col gap-3 group">
                              <div 
                                className={`relative aspect-video w-full overflow-hidden rounded-xl bg-card border border-border/80 shadow-sm transition-all group-hover:border-primary/50 flex flex-col justify-center items-center ${project.poster_thumbnail_url ? 'cursor-pointer' : ''}`}
                                onClick={() => {
                                  const url = project.poster_thumbnail_url ? getMediaUrl(project.poster_thumbnail_url, imageVersion) : null;
                                  if (url) setFullscreenImageUrl(url);
                                }}
                              >
                                {project.poster_thumbnail_url ? (
                                  <img
                                    src={getMediaUrl(project.poster_thumbnail_url, imageVersion)}
                                    alt="16:9 Poster"
                                    className="w-full h-full object-cover transition-opacity group-hover:opacity-90"
                                  />
                                ) : (
                                  <div className="flex flex-col items-center justify-center p-6 text-muted-foreground">
                                    <ImageIcon className="w-8 h-8 opacity-40 mb-2" />
                                    <span className="text-sm font-medium">Coming Soon</span>
                                  </div>
                                )}
                                <div className="absolute inset-0 bg-black/40 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity z-20 gap-2">
                                  <Button
                                    variant="secondary"
                                    size="sm"
                                    className="gap-2 shadow-lg"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      setShowRegenModal({ aspect: "16:9", isPoster: true });
                                    }}
                                    disabled={generatingThumbnails["16:9-poster"]}
                                  >
                                    {generatingThumbnails["16:9-poster"] ? <RefreshCw className="w-4 h-4 animate-spin" /> : <ImageIcon className="w-4 h-4" />} Generate
                                  </Button>
                                  <div className="relative">
                                    <input
                                      type="file"
                                      accept="image/*"
                                      className="absolute inset-0 opacity-0 cursor-pointer"
                                      onChange={(e) => {
                                        const file = e.target.files?.[0];
                                        if (file) handleUploadThumbnail("16:9", file, true);
                                      }}
                                      disabled={generatingThumbnails["16:9-poster"]}
                                    />
                                    <Button
                                      variant="outline"
                                      size="sm"
                                      className="gap-2 bg-background/80 hover:bg-background shadow-lg pr-4 pl-4"
                                      disabled={generatingThumbnails["16:9-poster"]}
                                    >
                                      <Upload className="w-4 h-4 text-primary" />
                                      {project.poster_thumbnail_url ? "Upload New" : "Upload"}
                                    </Button>
                                  </div>
                                </div>
                              </div>
                              <div className="flex items-center justify-between mb-1.5 px-1 mt-2">
                                <div className="flex items-center gap-2">
                                  <span className="w-2 h-2 rounded-full bg-blue-500 flex-shrink-0"></span>
                                  <h3 className="text-sm font-semibold text-foreground line-clamp-1">
                                    Poster (16:9)
                                  </h3>
                                </div>
                                {project.story?.poster_thumbnail_prompt_16_9 && (
                                  <Button
                                    variant="ghost"
                                    size="icon"
                                    className="h-6 w-6 text-muted-foreground hover:text-primary"
                                    onClick={() => {
                                      if (project.story?.poster_thumbnail_prompt_16_9) {
                                        navigator.clipboard.writeText(project.story.poster_thumbnail_prompt_16_9);
                                        toast.success("Prompt copied!");
                                      }
                                    }}
                                  >
                                    <Copy className="w-3.5 h-3.5" />
                                  </Button>
                                )}
                              </div>
                              <p className="text-xs text-muted-foreground line-clamp-3 leading-relaxed px-1">{project.story.poster_thumbnail_prompt_16_9}</p>
                            </div>

                            {/* 9:16 Poster */}
                            <div className="flex flex-col gap-3 group">
                              <div 
                                className={`relative aspect-video w-full overflow-hidden rounded-xl bg-card border border-border/80 shadow-sm transition-all group-hover:border-primary/50 flex flex-col justify-center items-center ${project.poster_thumbnail_url_9_16 ? 'cursor-pointer' : ''}`}
                                onClick={() => {
                                  const url = project.poster_thumbnail_url_9_16 ? getMediaUrl(project.poster_thumbnail_url_9_16, imageVersion) : null;
                                  if (url) setFullscreenImageUrl(url);
                                }}
                              >
                                {project.poster_thumbnail_url_9_16 ? (
                                  <img
                                    src={getMediaUrl(project.poster_thumbnail_url_9_16, imageVersion)}
                                    alt="9:16 Poster"
                                    className="w-full h-full object-contain max-w-[56.25%] mx-auto bg-black transition-opacity group-hover:opacity-90"
                                  />
                                ) : (
                                  <div className="flex flex-col items-center justify-center p-6 text-muted-foreground">
                                    <ImageIcon className="w-8 h-8 opacity-40 mb-2" />
                                    <span className="text-sm font-medium">Coming Soon</span>
                                  </div>
                                )}
                                <div className="absolute inset-0 bg-black/40 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity z-20 gap-2">
                                  <Button
                                    variant="secondary"
                                    size="sm"
                                    className="gap-2 shadow-lg"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      setShowRegenModal({ aspect: "9:16", isPoster: true });
                                    }}
                                    disabled={generatingThumbnails["9:16-poster"]}
                                  >
                                    {generatingThumbnails["9:16-poster"] ? <RefreshCw className="w-4 h-4 animate-spin" /> : <ImageIcon className="w-4 h-4" />} Generate
                                  </Button>
                                  <div className="relative">
                                    <input
                                      type="file"
                                      accept="image/*"
                                      className="absolute inset-0 opacity-0 cursor-pointer"
                                      onChange={(e) => {
                                        const file = e.target.files?.[0];
                                        if (file) handleUploadThumbnail("9:16", file, true);
                                      }}
                                      disabled={generatingThumbnails["9:16-poster"]}
                                    />
                                    <Button
                                      variant="outline"
                                      size="sm"
                                      className="gap-2 bg-background/80 hover:bg-background shadow-lg pr-4 pl-4"
                                      disabled={generatingThumbnails["9:16-poster"]}
                                    >
                                      <Upload className="w-4 h-4 text-primary" />
                                      {project.poster_thumbnail_url_9_16 ? "Upload New" : "Upload"}
                                    </Button>
                                  </div>
                                </div>
                              </div>
                              <div className="flex items-center justify-between mb-1.5 px-1 mt-2">
                                <div className="flex items-center gap-2">
                                  <span className="w-2 h-2 rounded-full bg-purple-500 flex-shrink-0"></span>
                                  <h3 className="text-sm font-semibold text-foreground line-clamp-1">
                                    Poster (9:16)
                                  </h3>
                                </div>
                                {project.story?.poster_thumbnail_prompt_9_16 && (
                                  <Button
                                    variant="ghost"
                                    size="icon"
                                    className="h-6 w-6 text-muted-foreground hover:text-primary"
                                    onClick={() => {
                                      if (project.story?.poster_thumbnail_prompt_9_16) {
                                        navigator.clipboard.writeText(project.story.poster_thumbnail_prompt_9_16);
                                        toast.success("Prompt copied!");
                                      }
                                    }}
                                  >
                                    <Copy className="w-3.5 h-3.5" />
                                  </Button>
                                )}
                              </div>
                              <p className="text-xs text-muted-foreground line-clamp-3 leading-relaxed px-1">{project.story.poster_thumbnail_prompt_9_16}</p>
                            </div>

                        </div>
                      </div>
                    )}
                  </div>
                )}

              {project.story.scenes && project.story.scenes.length > 0 && (
                <div className="space-y-4">
                  <h3 className="text-sm font-semibold text-foreground mb-4">
                    Scene Breakdown
                  </h3>
                  <div className="grid grid-cols-1 gap-3">
                    {project.story.scenes.map((scene, idx) => (
                      <div
                        key={idx}
                        className="bg-input/30 border border-border/50 rounded-lg p-4 hover:border-primary/50 transition-colors"
                      >
                        <div className="flex gap-4 items-start">
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center justify-between mb-2">
                              <span className="text-xs font-bold text-primary bg-primary/10 px-2 py-1 rounded">
                                Scene {idx + 1}
                              </span>
                              {scene.scene_duration && (
                                <span className="text-xs text-muted-foreground">
                                  {scene.scene_duration}s
                                </span>
                              )}
                            </div>
                            <p className="text-sm font-medium text-foreground mb-1">
                              {scene.action}
                            </p>
                            <p className="text-xs text-muted-foreground">
                              {scene.location} • {scene.characters}
                            </p>
                            {scene.background_image_path && (
                              <div 
                                className="w-full aspect-video max-h-[300px] relative rounded-xl overflow-hidden bg-muted border border-border flex-shrink-0 shadow-md my-3 transition-all hover:scale-[1.01] cursor-pointer"
                                onClick={() => {
                                  const url = scene.background_image_path ? getMediaUrl(scene.background_image_path, imageVersion) : null;
                                  if (url) setFullscreenImageUrl(url);
                                }}
                              >
                                <img
                                  src={getMediaUrl(scene.background_image_path || null, imageVersion)}
                                  alt={`Scene ${idx + 1} Background`}
                                  className="w-full h-full object-cover transition-opacity hover:opacity-90"
                                />
                              </div>
                            )}
                            {scene.set_prompt && (
                              <p className="text-xs text-muted-foreground mt-1 bg-secondary/10 p-1.5 rounded border border-border/20">
                                <span className="font-semibold text-foreground/80">Set Prompt:</span> {scene.set_prompt}
                              </p>
                            )}
                            {scene.narration && (
                              <div className="mt-3 p-3 bg-background/50 rounded border-l-2 border-secondary/50 text-sm italic text-foreground/80">
                                "{scene.narration}"
                              </div>
                            )}
                            {(scene.dialogue?.length ?? 0) > 0 && (
                              <div className="mt-3 p-3 bg-primary/5 rounded border-l-2 border-primary/50">
                                <p className="mb-1 text-xs font-semibold text-primary">
                                  Dialogue · {scene.dialogue?.length} line{scene.dialogue?.length === 1 ? "" : "s"}
                                </p>
                                <ol className="space-y-1">
                                  {scene.dialogue?.map((entry, i) => (
                                    <li key={i} className="text-sm text-foreground/85">
                                      <span className="font-semibold">{entry.speaker}</span>
                                      {entry.delivery && <span className="text-muted-foreground"> ({entry.delivery})</span>}
                                      <span className="italic" dir="auto">: “{entry.line}”</span>
                                    </li>
                                  ))}
                                </ol>
                              </div>
                            )}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* SEO & metadata Section */}
          {project.story && (
            <div className="bg-card border border-border rounded-xl p-6 shadow-lg">
              <div className="flex items-center justify-between mb-6 border-b border-border/50 pb-4">
                <div className="flex items-center gap-2">
                  <div className="w-8 h-8 rounded-lg bg-primary/10 flex items-center justify-center text-primary">
                    <Globe className="w-4 h-4" />
                  </div>
                  <div>
                    <h3 className="text-lg font-bold text-foreground">SEO & Metadata</h3>
                    <p className="text-xs text-muted-foreground">Optimized for YouTube & Social Media</p>
                  </div>
                </div>
              </div>

              <div className="space-y-6">
                {/* Title and Description */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <label className="text-xs font-bold text-muted-foreground uppercase tracking-wider">Video Title</label>
                      <Button 
                        variant="ghost" 
                        size="icon" 
                        className="h-6 w-6" 
                        onClick={() => {
                          navigator.clipboard.writeText(project.story?.title || "");
                          toast.success("Title copied!");
                        }}
                      >
                        <Copy className="h-3 w-3" />
                      </Button>
                    </div>
                    <div className="p-3 bg-muted/30 rounded-lg border border-border/50 text-sm font-medium">
                      {project.story?.title}
                    </div>
                  </div>

                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <label className="text-xs font-bold text-muted-foreground uppercase tracking-wider">Tags / Keywords</label>
                      <Button 
                        variant="ghost" 
                        size="icon" 
                        className="h-6 w-6" 
                        onClick={() => {
                          navigator.clipboard.writeText(project.story?.tags?.join(", ") || "");
                          toast.success("Tags copied!");
                        }}
                      >
                        <Copy className="h-3 w-3" />
                      </Button>
                    </div>
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {project.story?.tags?.map((tag, idx) => (
                        <span key={idx} className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-primary/10 text-primary text-[10px] font-medium border border-primary/20">
                          <Tag className="w-2.5 h-2.5" />
                          {tag}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>

                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-bold text-muted-foreground uppercase tracking-wider">Video Description</label>
                    <Button 
                      variant="ghost" 
                      size="icon" 
                      className="h-6 w-6" 
                      onClick={() => {
                        navigator.clipboard.writeText(project.story?.description || "");
                        toast.success("Description copied!");
                      }}
                    >
                      <Copy className="h-3 w-3" />
                    </Button>
                  </div>
                  <div className="p-3 bg-muted/30 rounded-lg border border-border/50 text-sm text-muted-foreground leading-relaxed italic">
                    "{project.story?.description}"
                  </div>
                </div>

                {/* YouTube Specific Metadata */}
                {project.story?.youtube_metadata && (
                  <div className="pt-6 border-t border-border/50 space-y-6">
                    <h4 className="text-xs font-bold text-muted-foreground uppercase tracking-wider flex items-center gap-2">
                      <Search className="w-3.5 h-3.5" />
                      YouTube Optimization
                    </h4>

                    {project.story.youtube_metadata.title_options && project.story.youtube_metadata.title_options.length > 0 && (
                      <div className="space-y-3">
                        <label className="text-[10px] font-bold text-muted-foreground uppercase tracking-wider">Catchy Title Options</label>
                        <div className="space-y-2">
                          {project.story.youtube_metadata.title_options.map((option, idx) => (
                            <div key={idx} className="group flex items-center justify-between p-2.5 bg-background border border-border/50 rounded-lg hover:border-primary/50 transition-colors">
                              <span className="text-sm font-medium">{option}</span>
                              <Button 
                                variant="ghost" 
                                size="icon" 
                                className="h-7 w-7 opacity-0 group-hover:opacity-100 transition-opacity" 
                                onClick={() => {
                                  navigator.clipboard.writeText(option);
                                  toast.success("Title option copied!");
                                }}
                              >
                                <Copy className="h-3.5 w-3.5" />
                              </Button>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {project.story.youtube_metadata.chapters && project.story.youtube_metadata.chapters.length > 0 && (
                      <div className="space-y-3">
                        <div className="flex items-center justify-between">
                          <label className="text-[10px] font-bold text-muted-foreground uppercase tracking-wider flex items-center gap-1.5">
                            <Clock className="w-3 h-3" />
                            Chapters
                          </label>
                          <Button 
                            variant="outline" 
                            size="sm" 
                            className="h-7 text-[10px] uppercase tracking-wider font-bold gap-1.5"
                            onClick={() => {
                              const chaptersText = project.story?.youtube_metadata?.chapters
                                ?.map(c => `${c.timestamp} - ${c.title}`)
                                .join("\n");
                              if (chaptersText) {
                                navigator.clipboard.writeText(chaptersText);
                                toast.success("All chapters copied!");
                              }
                            }}
                          >
                            <Copy className="h-3 w-3" />
                            Copy All
                          </Button>
                        </div>
                        <div className="bg-background border border-border/50 rounded-lg divide-y divide-border/30 overflow-hidden">
                          {project.story.youtube_metadata.chapters.map((chapter, idx) => (
                            <div key={idx} className="flex items-center gap-3 p-2.5 hover:bg-muted/30 transition-colors group">
                              <span className="text-[10px] font-mono font-bold bg-muted px-1.5 py-0.5 rounded text-muted-foreground">{chapter.timestamp}</span>
                              <span className="text-sm flex-1">{chapter.title}</span>
                              <Button 
                                variant="ghost" 
                                size="icon" 
                                className="h-6 w-6 opacity-0 group-hover:opacity-100 transition-opacity" 
                                onClick={() => {
                                  navigator.clipboard.writeText(`${chapter.timestamp} - ${chapter.title}`);
                                  toast.success("Chapter copied!");
                                }}
                              >
                                <Copy className="h-3 w-3" />
                              </Button>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </TabsContent>

    <TabsContent value="shots" className="space-y-6">
      {project.shots && project.shots.length > 0 ? (
        <div className="bg-card border border-border rounded-xl p-6 shadow-sm">
          <h2 className="text-xl font-bold mb-6 flex items-center gap-2">
            <Film className="w-5 h-5 text-primary" />
            Storyboard ({project.shots.length})
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-6">
            {project.shots.map((shot) => (
              <div key={shot.index} className="group relative flex flex-col gap-3 transition-all duration-300 rounded-xl bg-card border shadow-sm hover:shadow-md hover:-translate-y-1 overflow-hidden">
                <div className="relative aspect-video w-full overflow-hidden bg-muted">
                  {shot.video_rendered && shot.video_path ? (
                    <video
                      src={getMediaUrl(shot.video_path)}
                      poster={shot.image_path ? getMediaUrl(shot.image_path) : undefined}
                      className="w-full h-full object-cover transition-all"
                      controls
                    />
                  ) : shot.image_path ? (
                    <img
                      src={getMediaUrl(shot.image_path)}
                      alt={`Shot ${shot.index}`}
                      className="w-full h-full object-cover transition-transform duration-500 group-hover:scale-105"
                    />
                  ) : (
                    <div className="flex w-full h-full flex-col items-center justify-center bg-muted text-muted-foreground">
                      <LucideImage className="w-10 h-10 mb-2 opacity-30" />
                      <span className="text-xs">No media</span>
                    </div>
                  )}

                  {/* Badges */}
                  <div className="absolute top-2 left-2 z-10 flex gap-1.5 flex-wrap">
                    <span className={`px-2 py-0.5 text-xs font-semibold rounded-md shadow-sm backdrop-blur-md ${
                      shot.image_generated ? "bg-green-500/80 text-white" : "bg-neutral-500/80 text-white"
                    }`}>
                      IMG {shot.image_generated ? "✓" : "○"}
                    </span>
                    <span className={`px-2 py-0.5 text-xs font-semibold rounded-md shadow-sm backdrop-blur-md ${
                      shot.video_rendered ? "bg-purple-500/80 text-white" : "bg-neutral-500/80 text-white"
                    }`}>
                      VID {shot.video_rendered ? "✓" : "○"}
                    </span>
                  </div>

                  <div className="absolute bottom-2 right-2 px-2 py-1 text-xs font-medium text-white bg-black/70 backdrop-blur-sm rounded-md z-10">
                    Shot {shot.index}
                  </div>
                </div>

                <div className="flex flex-col p-4 flex-grow">
                  <div className="flex justify-between text-xs font-medium text-muted-foreground mb-2">
                    <span>{shot.camera || "No Camera Info"}</span>
                  </div>

                  {shot.music_path && (
                    <div className="flex items-center gap-2 px-2 py-1.5 mb-2 bg-fuchsia-500/5 border border-fuchsia-500/20 rounded">
                      <Music2 className="w-3.5 h-3.5 text-fuchsia-600 shrink-0" />
                      <audio
                        key={shot.music_path}
                        src={getMediaUrl(shot.music_path)}
                        controls
                        className="h-7 w-full"
                      />
                    </div>
                  )}

                  <p className="text-xs text-card-foreground line-clamp-3 leading-relaxed mt-auto" title={shot.image_prompt}>
                    {shot.image_prompt}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="text-center py-20 border-2 border-dashed rounded-2xl bg-card/30">
          <Film className="w-12 h-12 text-muted-foreground mx-auto mb-4 opacity-40" />
          <h3 className="text-lg font-medium mb-1">No shots planned yet</h3>
          <p className="text-muted-foreground text-sm max-w-sm mx-auto">
            Once you generate a story, shots will appear here for orchestrating the assets.
          </p>
          {(project.steps?.story || !!project.story) && !isGeneratingShots && (
            <Button
              onClick={handleGenerateShots}
              className="mt-6"
            >
              <RefreshCw className="w-4 h-4 mr-2" />
              Generate Shots
            </Button>
          )}
          {isGeneratingShots && (
            <p className="mt-6 text-sm text-muted-foreground flex items-center justify-center gap-2">
              <RefreshCw className="w-4 h-4 animate-spin" />
              Generating shots…
            </p>
          )}
        </div>
      )}
    </TabsContent>
  </Tabs>
      {/* Fullscreen Image Modal */}
      {fullscreenImageUrl && (
        <div
          className="fixed inset-0 bg-black/92 z-[70] flex items-center justify-center p-4 animate-in fade-in duration-200"
          onClick={() => setFullscreenImageUrl(null)}
        >
          <div className="relative max-w-7xl w-full h-full flex flex-col items-center justify-center">
            <button
              onClick={(e) => { e.stopPropagation(); setFullscreenImageUrl(null); }}
              className="absolute top-0 right-0 text-white/70 hover:text-white p-2 transition-colors z-[80]"
              title="Close (Esc)"
            >
              <X className="w-8 h-8" />
            </button>
            <img
              src={fullscreenImageUrl}
              alt="Fullscreen View"
              className="max-w-full max-h-full object-contain select-none"
              onClick={(e) => e.stopPropagation()}
            />
          </div>
        </div>
      )}

      {/* Regeneration Modal */}
      <GenerationDialog
        isOpen={showRegenModal !== null}
        onClose={() => setShowRegenModal(null)}
        type="image"
        projectId={projectId}
        isPending={showRegenModal ? generatingThumbnails[`${showRegenModal.aspect}${showRegenModal.isPoster ? "-poster" : ""}`] : false}
        onSubmit={(config) => {
          if (showRegenModal) handleGenerateThumbnail(showRegenModal.aspect, config, showRegenModal.isPoster);
        }}
        title={`Generate ${showRegenModal?.isPoster ? "Poster" : "Selfie"} Thumbnail (${showRegenModal?.aspect === "16:9" ? "Landscape" : "Portrait"})`}
        hidePrompt={true}
      />
    </div>
  );
}
