/**
 * Projects list page
 */
"use client";

import { useState } from "react";
import { toast } from "sonner";
import Link from "next/link";
import { 
  Trash2, 
  Copy, 
  ImageIcon, 
  RefreshCw, 
  PlaySquare,
  Plus,
  Video,
  Clock,
  Layers,
  FolderPlus,
  Sparkles,
  Archive
} from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import {
  useProjects,
  useCreateProject,
  useDeleteProject,
  useDuplicateProject,
} from "@/hooks/useProjects";
import { useDirectors } from "@/hooks/useDirectors";
import { getMediaUrl } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api, getApiErrorMessage } from "@/services/api";
import { type CreateProjectRequest, ProjectType, type R2vMode, type VideoGenerationType } from "@/types";
import { formatDistanceToNow } from "date-fns";

export default function ProjectsPage() {
  const queryClient = useQueryClient();
  const { data: projects, isLoading, error } = useProjects();
  const { data: directors } = useDirectors();
  const createProjectMutation = useCreateProject();
  const deleteProjectMutation = useDeleteProject();
  const duplicateProjectMutation = useDuplicateProject();

  const [showNewDialog, setShowNewDialog] = useState(false);
  const [newIdea, setNewIdea] = useState("");
  const [isGeneratingStory, setIsGeneratingStory] = useState(false);

  // Project type and Director selection state
  const [selectedProjectType, setSelectedProjectType] = useState<number>(ProjectType.Documentary);
  // Video generation type: standalone setting, independent of project type
  const [videoGenerationType, setVideoGenerationType] = useState<VideoGenerationType>("i2v");
  // Prompt mode for r2v projects (MiniMax H3 full-reference format flavor);
  // defaults to the enhanced Singularity format
  const [r2vMode, setR2vMode] = useState<R2vMode>("singularity");
  const [selectedStoryDirector, setSelectedStoryDirector] = useState("choose");
  const [selectedShotsDirector, setSelectedShotsDirector] = useState("default");

  // Filter Story Directors based on selected Project Type
  const filteredStoryDirectors = directors?.story?.filter((director: any) => {
    if ((selectedProjectType as number) === ProjectType.ThenVsNow) {
      return director.category === "then_vs_now";
    } else if ((selectedProjectType as number) === ProjectType.Movie) {
      return director.category === "movie";
    } else if ((selectedProjectType as number) === ProjectType.AsmrGlassCutting) {
      return director.category === "asmr" || director.id.startsWith("asmr/");
    } else {
      return director.category === "documentary" || !director.category;
    }
  }) || [];
  const [totalDuration, setTotalDuration] = useState(600);
  const [maxShotDuration, setMaxShotDuration] = useState(5);
  const [promptsFile, setPromptsFile] = useState("");
  const [usePromptsFile, setUsePromptsFile] = useState(false);
  // Blank mode: create the project without AI story generation — the user
  // writes story/scenes/characters manually in the project editor.
  const [createBlank, setCreateBlank] = useState(false);
  // Auto-shot-planning: run shot planning right after the initial story
  // completes, using the shots director / max shot duration chosen here.
  const [generateShotsAfterStory, setGenerateShotsAfterStory] = useState(false);
  const [selectedAspectRatio, setSelectedAspectRatio] = useState<"16:9" | "9:16" | "21:8">("16:9");
  const [generatingThumbnails, setGeneratingThumbnails] = useState<
    Record<string, boolean>
  >({});

  const handleGenerateThumbnail = async (projectId: string) => {
    try {
      setGeneratingThumbnails((prev) => ({ ...prev, [projectId]: true }));
      await api.generateThumbnail(projectId, "16:9", true);
      queryClient.invalidateQueries({ queryKey: ["projects"] });
    } catch (error) {
      console.error("Failed to generate thumbnail:", error);
    } finally {
      setGeneratingThumbnails((prev) => ({ ...prev, [projectId]: false }));
    }
  };

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    
    if (usePromptsFile) {
      if (!promptsFile.trim()) {
        toast.error("Please enter a prompts file path.");
        return;
      }
    } else {
      if (!newIdea.trim()) return;
    }

    if (selectedStoryDirector === "choose" && !usePromptsFile) {
      toast.error("Please select a story director before creating the project.");
      return;
    }

    const request: CreateProjectRequest = {
      idea: usePromptsFile ? `Prompts File: ${promptsFile}` : newIdea,
      project_type: selectedProjectType,
      story_director: selectedStoryDirector === "choose" ? "default" : selectedStoryDirector,
      shots_director: selectedShotsDirector,
      total_duration: totalDuration,
      max_shot_duration: maxShotDuration,
      prompts_file: promptsFile.trim() || undefined,
      aspect_ratio: selectedAspectRatio,
      video_generation_type: videoGenerationType,
      r2v_mode: videoGenerationType === "r2v" ? r2vMode : undefined,
    };

    try {
      const project = await createProjectMutation.mutateAsync(request);

      if (createBlank) {
        // Blank mode: no AI story generation — open the manual editor directly.
        setShowNewDialog(false);
        setNewIdea("");
        setPromptsFile("");
        setCreateBlank(false);
        window.location.href = `/projects/${project.project_id}/edit`;
        return;
      }

      setIsGeneratingStory(true);

      let storySucceeded = false;
      try {
        // Automatically generate the initial story ONLY if not using a prompts file
        if (!request.prompts_file) {
          await api.generateStory(project.project_id, request.story_director);
          storySucceeded = true;
        }
      } catch (storyError) {
        console.error("Failed to generate initial story:", storyError);
        toast.error(
          `Story generation failed: ${getApiErrorMessage(storyError, "unknown error")}. You can retry it from the project page.`,
          { duration: 10000 }
        );
        // Continue to the project page even if story generation fails
      }

      // Optionally plan shots right after the story, using the options
      // selected in this dialog (saved on the project). Skipped when the
      // story failed — shot planning needs the story.
      if (storySucceeded && generateShotsAfterStory) {
        try {
          await api.replanShots(project.project_id, {
            shots_director: request.shots_director || "default",
            max_shot_duration: request.max_shot_duration,
          });
        } catch (shotsError) {
          console.error("Failed to generate initial shots:", shotsError);
          toast.error(
            `Shot generation failed: ${getApiErrorMessage(shotsError, "unknown error")}. You can retry it from the project page.`,
            { duration: 10000 }
          );
          // Continue to the project page even if shot generation fails
        }
      }

      setShowNewDialog(false);
      setNewIdea("");
      setPromptsFile("");
      setCreateBlank(false);
      setGenerateShotsAfterStory(false);
      // Navigate to the new project
      window.location.href = `/projects/${project.project_id}`;
    } catch (error) {
      console.error("Failed to create project:", error);
      toast.error("Failed to create project. Please try again.");
    } finally {
      setIsGeneratingStory(false);
    }
  };

  const handleDeleteProject = async (projectId: string) => {
    if (
      !confirm(
        "Are you sure you want to delete this project? This action cannot be undone.",
      )
    ) {
      return;
    }

    try {
      await deleteProjectMutation.mutateAsync(projectId);
    } catch (error) {
      console.error("Failed to delete project:", error);
      toast.error("Failed to delete project. Please try again.");
    }
  };

  const handleDuplicateProject = async (projectId: string) => {
    try {
      const project = await duplicateProjectMutation.mutateAsync({ projectId });
      // Navigate to the duplicated project
      window.location.href = `/projects/${project.project_id}`;
    } catch (error) {
      console.error("Failed to duplicate project:", error);
      toast.error("Failed to duplicate project. Please try again.");
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="text-lg">Loading projects...</div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="text-red-500">Error loading projects</div>
      </div>
    );
  }

  return (
    <div className="container mx-auto px-4 py-8 max-w-7xl">
      {/* Hero Header */}
      <div className="relative overflow-hidden bg-card/50 border border-border/50 rounded-2xl p-8 mb-10 shadow-sm">
        <div className="absolute top-0 right-0 p-12 opacity-5 pointer-events-none">
          <Video className="w-64 h-64" />
        </div>
        <div className="relative z-10 flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div>
            <h1 className="text-4xl font-extrabold tracking-tight mb-2">Projects</h1>
            <p className="text-lg text-muted-foreground max-w-xl">
              Create, manage, and generate cinematic videos from your text ideas.
            </p>
          </div>
          <Button 
            size="lg" 
            className="shadow-md hover:shadow-lg transition-all"
            onClick={() => setShowNewDialog(true)}
          >
            <Plus className="w-5 h-5 mr-2" />
            New Project
          </Button>
        </div>
      </div>

      {/* Projects Grid */}
      {projects && projects.length > 0 ? (
        <div className="space-y-12">
          {(() => {
            const isArchived = (dateStr?: string) => {
              if (!dateStr) return false;
              const projectDate = new Date(dateStr).getTime();
              const now = new Date().getTime();
              const thirtyDaysMs = 30 * 24 * 60 * 60 * 1000;
              return (now - projectDate) > thirtyDaysMs;
            };

            const projectTypeNames: Record<number, string> = {
              [ProjectType.Documentary]: "Documentaries",
              [ProjectType.ThenVsNow]: "Then Vs Now",
              [ProjectType.Movie]: "Cinematic Movies",
              [ProjectType.AsmrGlassCutting]: "ASMR Glass Cutting",
            };

            const archivedProjects = projects.filter((p) => isArchived(p.started_at || p.timestamp));
            const activeProjects = projects.filter((p) => !isArchived(p.started_at || p.timestamp));

            const groupedActiveProjects = activeProjects.reduce((acc, project) => {
              // story.project_type is only stamped for ThenVsNow/ASMR — fall
              // back to the metadata value saved at creation time.
              const type = project.story?.project_type ?? project.project_type ?? ProjectType.Documentary;
              if (!acc[type]) acc[type] = [];
              acc[type].push(project);
              return acc;
            }, {} as Record<number, typeof activeProjects>);

            const renderProjectCard = (project: any, isArchive: boolean = false) => (
              <div
                key={project.project_id}
                className={`group relative flex flex-col gap-3 transition-all duration-300 rounded-xl bg-card border shadow-sm hover:shadow-md hover:-translate-y-1 overflow-hidden ${isArchive ? 'opacity-75 hover:opacity-100 grayscale-[0.2]' : ''}`}
              >
                {/* Thumbnail Container */}
                <div className="relative aspect-video w-full overflow-hidden bg-muted">
                  {project.thumbnail_url ? (
                    <img
                      src={getMediaUrl(project.thumbnail_url)}
                      alt={project.idea}
                      className="object-cover w-full h-full transition-transform duration-500 group-hover:scale-105"
                    />
                  ) : (
                    <div className="flex w-full h-full flex-col items-center justify-center bg-muted text-muted-foreground relative">
                      <ImageIcon className="w-10 h-10 mb-2 opacity-30" />
                    </div>
                  )}
                  
                  {/* Generate Button Overlay */}
                  {!project.thumbnail_url && (
                    <div className="absolute inset-0 bg-background/60 backdrop-blur-sm flex items-center justify-center opacity-0 group-hover:opacity-100 transition-all duration-300 z-20">
                      <Button
                        variant="secondary"
                        size="sm"
                        className="gap-2 shadow-lg hover:scale-105 transition-transform"
                        onClick={(e) => {
                          e.preventDefault();
                          handleGenerateThumbnail(project.project_id);
                        }}
                        disabled={generatingThumbnails[project.project_id]}
                      >
                        {generatingThumbnails[project.project_id] ? (
                          <RefreshCw className="w-4 h-4 animate-spin" />
                        ) : (
                          <Sparkles className="w-4 h-4" />
                        )}
                        {generatingThumbnails[project.project_id]
                          ? "Generating..."
                          : "Generate Thumbnail"}
                      </Button>
                    </div>
                  )}

                  {/* Status Badges on Thumbnail */}
                  <div className="absolute top-2 left-2 z-10">
                    <span className={`px-2 py-1 text-xs font-semibold rounded-md shadow-sm backdrop-blur-md ${
                      project.completed 
                        ? "bg-green-500/80 text-white" 
                        : "bg-blue-500/80 text-white"
                    }`}>
                      {project.completed ? "Done" : "In Progress"}
                    </span>
                  </div>
                  
                  {/* Duration Overlay */}
                  <div className="absolute bottom-2 right-2 px-2 py-1 text-xs font-medium text-white bg-black/70 backdrop-blur-sm rounded-md z-10 flex items-center gap-1">
                    <Clock className="w-3 h-3" />
                    {project.started_at
                      ? (() => {
                          try {
                            return formatDistanceToNow(
                              new Date(project.started_at),
                              { addSuffix: true },
                            );
                          } catch (e) {
                            return "Unknown";
                          }
                        })()
                      : "New"}
                  </div>
                </div>

                {/* Details & Actions Section */}
                <div className="flex flex-col p-4 flex-grow">
                  <div className="flex items-start justify-between gap-2 mb-2">
                    <h3
                      className="text-base font-semibold line-clamp-2 leading-tight text-card-foreground group-hover:text-primary transition-colors"
                      title={project.idea}
                    >
                      {project.story?.title || project.idea}
                    </h3>
                  </div>
                  
                  <div className="flex items-center gap-4 text-xs text-muted-foreground mt-auto pt-4 border-t border-border/40">
                    <div className="flex items-center gap-1.5" title="Rendered Videos">
                      <Video className="w-3.5 h-3.5" />
                      <span>{project.videos_rendered || 0}</span>
                    </div>
                    <div className="flex items-center gap-1.5" title="Total Shots">
                      <Layers className="w-3.5 h-3.5" />
                      <span>{project.total_shots || 0}</span>
                    </div>
                  </div>
                </div>

                {/* Clickable Area Overlay */}
                <Link
                  href={`/projects/${project.project_id}`}
                  className="absolute inset-0 z-10"
                >
                  <span className="sr-only">View Project</span>
                </Link>

                {/* Action Menu overlay in corner */}
                <div className="absolute top-2 right-2 z-30 opacity-0 group-hover:opacity-100 transition-opacity flex flex-col gap-2">
                  <Button
                    variant="secondary"
                    size="icon"
                    className="w-8 h-8 rounded-full shadow-md bg-background/90 hover:bg-background hover:scale-110 transition-transform"
                    onClick={(e) => {
                      e.preventDefault();
                      handleDuplicateProject(project.project_id);
                    }}
                    title="Duplicate project"
                  >
                     <Copy className="w-4 h-4" />
                  </Button>
                  <Button
                    variant="destructive"
                    size="icon"
                    className="w-8 h-8 rounded-full shadow-md hover:scale-110 transition-transform"
                    onClick={(e) => {
                      e.preventDefault();
                      handleDeleteProject(project.project_id);
                    }}
                    title="Delete project"
                  >
                    <Trash2 className="w-4 h-4" />
                  </Button>
                </div>
              </div>
            );

            return (
              <>
                {Object.keys(projectTypeNames).map((typeKey) => {
                  const type = parseInt(typeKey);
                  const typeProjects = groupedActiveProjects[type];
                  if (!typeProjects || typeProjects.length === 0) return null;

                  return (
                    <div key={type} className="space-y-4">
                      <h2 className="text-2xl font-bold tracking-tight border-b pb-2">{projectTypeNames[type]}</h2>
                      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-6">
                        {typeProjects.map((p) => renderProjectCard(p, false))}
                      </div>
                    </div>
                  );
                })}

                {archivedProjects.length > 0 && (
                  <div className="space-y-4 mt-16 pt-8 border-t border-dashed">
                    <h2 className="text-2xl font-bold tracking-tight text-muted-foreground flex items-center gap-2 mb-2">
                      <Archive className="w-6 h-6" /> Archived Projects (30+ days)
                    </h2>
                    <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-6">
                      {archivedProjects.map((p) => renderProjectCard(p, true))}
                    </div>
                  </div>
                )}
              </>
            );
          })()}
        </div>
      ) : (
        <div className="flex flex-col items-center justify-center py-20 px-4 text-center border-2 border-dashed rounded-2xl bg-card/30">
          <div className="w-20 h-20 bg-muted rounded-full flex items-center justify-center mb-6 shadow-sm">
            <FolderPlus className="w-10 h-10 text-muted-foreground" />
          </div>
          <h2 className="text-2xl font-bold tracking-tight mb-2">No projects yet</h2>
          <p className="text-muted-foreground max-w-md mx-auto mb-8">
            You don't have any video projects. Create your first project to start generating cinematic videos from your ideas.
          </p>
          <Button size="lg" onClick={() => setShowNewDialog(true)} className="shadow-md">
            <Plus className="w-5 h-5 mr-2" />
            Create First Project
          </Button>
        </div>
      )}

      {/* New Project Dialog */}
      {showNewDialog && (
        <div className="fixed inset-0 bg-background/80 backdrop-blur-sm flex items-center justify-center z-50 p-4 animate-in fade-in duration-200">
          <div className="bg-card border shadow-xl rounded-2xl w-full max-w-2xl max-h-[90vh] flex flex-col">
            <div className="p-6 border-b shrink-0 bg-card/95 z-10 rounded-t-2xl">
              <h2 className="text-2xl font-bold tracking-tight">Create New Project</h2>
              <p className="text-muted-foreground mt-1">
                Configure your new video generation project.
              </p>
            </div>
            
            <form onSubmit={handleCreateProject} className="flex flex-col min-h-0">
              <div className="p-6 overflow-y-auto space-y-8 min-h-0">
                {/* Basic Details Section */}
                <div className="space-y-4">
                  <h3 className="text-lg font-semibold flex items-center gap-2">
                    <Video className="w-5 h-5 text-primary" />
                    Project Details
                  </h3>
                  
                  <div>
                    <label className="block text-sm font-medium mb-1.5">
                      Project Type <span className="text-red-500">*</span>
                    </label>
                    <Select
                      value={selectedProjectType.toString()}
                      onValueChange={(val) => {
                        const typeVal = parseInt(val) as ProjectType;
                        setSelectedProjectType(typeVal);
                        setSelectedStoryDirector("choose"); // Force selection
                        if (typeVal !== ProjectType.Documentary) {
                          setUsePromptsFile(false);
                        }
                      }}
                    >
                      <SelectTrigger className="bg-background">
                        <SelectValue placeholder="Select Project Type" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="1">Documentary</SelectItem>
                        <SelectItem value="2">Then Vs Now</SelectItem>
                        <SelectItem value="3">Cinematic Movie</SelectItem>
                        <SelectItem value="4">ASMR Glass Cutting</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  <div>
                    <label className="block text-sm font-medium mb-1.5">
                      Video Generation
                    </label>
                    <Select
                      value={videoGenerationType}
                      onValueChange={(val) => {
                        const vgt = val as VideoGenerationType;
                        setVideoGenerationType(vgt);
                        // r2v/t2v need their prompt-format shots directors; keep a
                        // manual director choice unless it was one of the defaults
                        if (vgt === "r2v")
                          setSelectedShotsDirector(
                            r2vMode === "singularity"
                              ? "base/base_shots_r2v_singularity"
                              : "base/base_shots_r2v"
                          );
                        else if (vgt === "t2v") setSelectedShotsDirector("base/base_shots_t2v");
                        else if (["default", "base/base_shots_r2v", "base/base_shots_r2v_singularity", "base/base_shots_t2v"].includes(selectedShotsDirector))
                          setSelectedShotsDirector("default");
                      }}
                    >
                      <SelectTrigger className="bg-background">
                        <SelectValue placeholder="Select Video Generation" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="i2v">Image to Video (default)</SelectItem>
                        <SelectItem value="t2v">Text to Video</SelectItem>
                        <SelectItem value="r2v">Reference to Video</SelectItem>
                      </SelectContent>
                    </Select>
                    <p className="text-xs text-muted-foreground mt-1">
                      How shot videos get their visuals — works with any project type. r2v uses
                      character/background/prop reference sheets instead of first-frame images.
                    </p>
                  </div>

                  {videoGenerationType === "r2v" && (
                  <div className="ml-4 border-l-2 border-muted pl-4">
                    <label className="block text-sm font-medium mb-1.5">
                      Reference Mode
                    </label>
                    <Select
                      value={r2vMode}
                      onValueChange={(val) => {
                        const mode = val as R2vMode;
                        setR2vMode(mode);
                        // Follow the mode with the matching r2v base director
                        // unless the user picked a director manually
                        if (["default", "base/base_shots_r2v", "base/base_shots_r2v_singularity"].includes(selectedShotsDirector))
                          setSelectedShotsDirector(
                            mode === "singularity"
                              ? "base/base_shots_r2v_singularity"
                              : "base/base_shots_r2v"
                          );
                      }}
                    >
                      <SelectTrigger className="bg-background">
                        <SelectValue placeholder="Select Reference Mode" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="singularity">Singularity (default)</SelectItem>
                        <SelectItem value="standard">Standard</SelectItem>
                      </SelectContent>
                    </Select>
                    <p className="text-xs text-muted-foreground mt-1">
                      Singularity plans prompts with the enhanced MiniMax H3 Singularity
                      specification (action/camera/VFX chains, physics and continuity rules) and
                      renders on a Singularity checkpoint. Standard keeps the base full-reference
                      format.
                    </p>
                  </div>
                  )}

                  {selectedProjectType === ProjectType.Documentary && (
                  <div className="flex items-center space-x-2 mt-2">
                    <Switch
                      id="usePromptsFile"
                      checked={usePromptsFile}
                      onCheckedChange={setUsePromptsFile}
                    />
                    <label htmlFor="usePromptsFile" className="text-sm font-medium text-foreground">
                      Use Prompts File
                    </label>
                  </div>
                  )}
                  
                  {!usePromptsFile && (
                  <div>
                    <label
                      htmlFor="idea"
                      className="block text-sm font-medium mb-1.5"
                    >
                      Video Idea
                    </label>
                    <Textarea
                      id="idea"
                      value={newIdea}
                      onChange={(e) => setNewIdea(e.target.value)}
                      className="min-h-[120px] resize-y bg-background"
                      placeholder={createBlank
                        ? "Project title / short description (you'll write the story manually)..."
                        : "Describe your video idea in detail..."}
                      required={!usePromptsFile}
                    />
                  </div>
                  )}

                  <div className="flex items-center space-x-2">
                    <Switch
                      id="createBlankProject"
                      checked={createBlank}
                      onCheckedChange={setCreateBlank}
                    />
                    <label htmlFor="createBlankProject" className="text-sm font-medium text-foreground">
                      Start blank — write the story manually
                    </label>
                  </div>
                  {createBlank && (
                    <p className="text-xs text-muted-foreground -mt-1">
                      Skips AI story generation. The project is created empty and opens
                      straight in the editor where you add title, scenes, characters and
                      shots yourself.
                    </p>
                  )}

                  {!usePromptsFile && !createBlank &&
                    (selectedProjectType === ProjectType.Documentary ||
                      selectedProjectType === ProjectType.Movie) && (
                  <div>
                    <div className="flex items-center space-x-2">
                      <Switch
                        id="generateShotsAfterStory"
                        checked={generateShotsAfterStory}
                        onCheckedChange={setGenerateShotsAfterStory}
                      />
                      <label htmlFor="generateShotsAfterStory" className="text-sm font-medium text-foreground">
                        Generate shots after story
                      </label>
                    </div>
                    {generateShotsAfterStory && (
                      <p className="text-xs text-muted-foreground -mt-1">
                        Plans the shots automatically once the story completes, using the
                        Shots Director and Max Shot Duration selected here.
                      </p>
                    )}
                  </div>
                  )}

                  {selectedProjectType === ProjectType.Documentary && usePromptsFile && (
                  <div>
                    <label
                      htmlFor="promptsFile"
                      className="block text-sm font-medium mb-1.5"
                    >
                      Prompts File Path <span className="text-red-500">*</span>
                    </label>
                    <Input
                      id="promptsFile"
                      type="text"
                      value={promptsFile}
                      onChange={(e) => setPromptsFile(e.target.value)}
                      placeholder="e.g., input/my_prompts.txt"
                      className="bg-background"
                      required={true}
                    />
                    <p className="text-xs text-muted-foreground mt-1.5">
                      Import shots and prompts directly from a text file.
                    </p>
                  </div>
                  )}
                </div>

                <div className="border-t"></div>

                {/* Configuration Section */}
                <div className="space-y-6">
                  <h3 className="text-lg font-semibold flex items-center gap-2">
                    <Sparkles className="w-5 h-5 text-primary" />
                    Generation Settings
                  </h3>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                    <div>
                      <label className="block text-sm font-medium mb-1.5">
                        Aspect Ratio
                      </label>
                      <Select
                        value={selectedAspectRatio}
                        onValueChange={(val) => setSelectedAspectRatio(val as "16:9" | "9:16" | "21:8")}
                      >
                        <SelectTrigger className="bg-background">
                          <SelectValue placeholder="Select Aspect Ratio" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="16:9">16:9 (Landscape - YouTube)</SelectItem>
                          <SelectItem value="21:8">21:8 (Cinematic Ultrawide)</SelectItem>
                          <SelectItem value="9:16">9:16 (Portrait - TikTok/Reels)</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>

                    <div>
                      <label
                        htmlFor="duration"
                        className="block text-sm font-medium mb-1.5"
                      >
                        Target Duration
                      </label>
                      <div className="flex items-center gap-3">
                        <Input
                          id="duration"
                          type="number"
                          value={totalDuration}
                          onChange={(e) =>
                            setTotalDuration(parseInt(e.target.value) || 0)
                          }
                          min="10"
                          step="10"
                          className="bg-background"
                        />
                        <span className="text-sm font-medium whitespace-nowrap bg-muted px-3 py-2 rounded-md border min-w-[5rem] text-center">
                          {Math.floor(totalDuration / 60)}m {totalDuration % 60}s
                        </span>
                      </div>
                    </div>

                    <div>
                      <label
                        htmlFor="max-shot-duration"
                        className="block text-sm font-medium mb-1.5"
                      >
                        Max Shot Duration
                      </label>
                      <div className="flex items-center gap-3">
                        <Input
                          id="max-shot-duration"
                          type="number"
                          value={maxShotDuration}
                          onChange={(e) =>
                            setMaxShotDuration(parseFloat(e.target.value) || 0)
                          }
                          min="1"
                          max="15"
                          step="1"
                          className="bg-background"
                        />
                        <span className="text-sm font-medium whitespace-nowrap bg-muted px-3 py-2 rounded-md border min-w-[5rem] text-center">
                          sec / shot
                        </span>
                      </div>
                      <p className="text-xs text-muted-foreground mt-1.5">
                        Longest single clip the AI may plan (1-15s). Use 5 for Wan 2.2;
                        MiniMax H3 supports up to 15.
                      </p>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-6">

                    <div>
                      <label className="block text-sm font-medium mb-1.5">
                        Story Director <span className="text-red-500">*</span>
                      </label>
                      <Select
                        value={selectedStoryDirector}
                        onValueChange={(val) => setSelectedStoryDirector(val)}
                      >
                        <SelectTrigger className="bg-background">
                          <SelectValue placeholder="Select Story Director" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="choose" disabled>-- Choose an Director --</SelectItem>
                          {!filteredStoryDirectors.length && (
                            <SelectItem value="default">Default</SelectItem>
                          )}
                          {filteredStoryDirectors.map((director: any) => (
                            <SelectItem key={director.id} value={director.id}>
                              {director.name}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <label className="block text-sm font-medium mb-1.5">
                        Shots Director
                      </label>
                      <Select
                        value={selectedShotsDirector}
                        onValueChange={(val) => setSelectedShotsDirector(val)}
                      >
                        <SelectTrigger className="bg-background">
                          <SelectValue placeholder="Select Shots Director" />
                        </SelectTrigger>
                        <SelectContent>
                          {!directors?.shots?.length && (
                            <SelectItem value="default">Default</SelectItem>
                          )}
                          {directors?.shots?.map((director) => (
                            <SelectItem key={director.id} value={director.id}>
                              {director.name}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                  </div>
                </div>
              </div>

              <div className="px-6 py-4 border-t flex gap-3 justify-end shrink-0 bg-card rounded-b-2xl">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setShowNewDialog(false)}
                >
                  Cancel
                </Button>
                <Button
                  type="submit"
                  disabled={
                    createProjectMutation.isPending || isGeneratingStory
                  }
                  className="min-w-[120px]"
                >
                  {isGeneratingStory ? (
                    <>
                      <RefreshCw className="w-4 h-4 mr-2 animate-spin" />
                      Generating...
                    </>
                  ) : createProjectMutation.isPending ? (
                    <>
                      <RefreshCw className="w-4 h-4 mr-2 animate-spin" />
                      Creating...
                    </>
                  ) : (
                    <>
                      <Plus className="w-4 h-4 mr-2" />
                      {createBlank ? "Create Blank Project" : "Create Project"}
                    </>
                  )}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
