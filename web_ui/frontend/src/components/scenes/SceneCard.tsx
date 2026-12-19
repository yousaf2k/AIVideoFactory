/**
 * SceneCard component - Individual scene in the story editor
 */
import { useState, useRef, useEffect } from "react";
import { GripVertical, Trash2, Edit3, Check, Mic, Play, Pause, X, Loader2, ChevronDown, CheckCircle2, Music2, Upload, RotateCw, MessagesSquare } from "lucide-react";
import { Scene } from "@/types";
import { cn, getMediaUrl } from "@/lib/utils";
import SceneBackgroundManager from "@/components/scenes/SceneBackgroundManager";
import { SceneCharactersSelect } from "@/components/scenes/SceneCharactersSelect";
import { SceneDialogueEditor } from "@/components/scenes/SceneDialogueEditor";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useGenerateSceneNarration, useSelectSceneNarration, useCancelSceneNarration, useDeleteSceneNarration, useGenerateSceneMusic, useUploadSceneMusic, useDeleteSceneMusic, useReplanShots } from "@/hooks/useShots";
import { useProject } from "@/hooks/useProjects";
import { useConfig } from "@/hooks/useDirectors";
import { SeedInput } from "@/components/ui/seed-input";
import { StepsInput } from "@/components/ui/steps-input";
import { useStepsField, useWorkflowSteps } from "@/hooks/useWorkflowSteps";
import { GenerationDialog } from "@/components/shots/GenerationDialog";
import { useParams } from "next/navigation";
import { toast } from "sonner";
import { Progress } from "@/components/ui/progress";

interface SceneCardProps {
  scene: Scene;
  index: number;
  isDragging?: boolean;
  onUpdate?: (index: number, scene: Scene) => void;
  onDelete?: (index: number) => void;
  progress?: number;
  projectType?: number;
  availableCharacters?: string[];
}

export function SceneCard({
  scene,
  index,
  isDragging,
  onUpdate,
  onDelete,
  progress,
  projectType,
  availableCharacters,
}: SceneCardProps) {
  const params = useParams();
  const projectId = params.id as string;
  const [isEditing, setIsEditing] = useState(false);
  const [editedScene, setEditedScene] = useState<Scene>(scene);
  const [isGenDialogOpen, setIsGenDialogOpen] = useState(false);
  const [isMusicDialogOpen, setIsMusicDialogOpen] = useState(false);

  // Generation Settings
  const [ttsMethod, setTtsMethod] = useState("local");
  const [ttsWorkflow, setTtsWorkflow] = useState("default");
  const [voice, setVoice] = useState("en-US-AriaNeural");
  // Sticky TTS seed — pre-filled from the scene when the dialog opens
  const [ttsSeed, setTtsSeed] = useState<number | "">("");
  const { data: globalConfig } = useConfig();
  const ttsWorkflows = globalConfig?.available_tts_workflows?.length
    ? globalConfig.available_tts_workflows
    : ["default"];
  // Per-workflow TTS Steps override (saved server-side in workflow_steps.json)
  const { data: stepsMap } = useWorkflowSteps();
  const ttsSteps = useStepsField(stepsMap, "tts", globalConfig);

  useEffect(() => {
    if (isGenDialogOpen) {
      setTtsSeed(typeof scene.narration_seed === "number" ? scene.narration_seed : "");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isGenDialogOpen]);

  // TTS Steps follow the selected workflow (and refresh once the steps map loads)
  useEffect(() => {
    if (!isGenDialogOpen) return;
    ttsSteps.sync(ttsMethod === "comfyui" ? ttsWorkflow : null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isGenDialogOpen, ttsMethod, ttsWorkflow, stepsMap, ttsSteps.sync]);

  const generateNarration = useGenerateSceneNarration(projectId!);
  const selectNarration = useSelectSceneNarration(projectId!);
  const cancelNarration = useCancelSceneNarration(projectId!);
  const replanShots = useReplanShots(projectId!);
  const { data: project } = useProject(projectId);
  const deleteNarration = useDeleteSceneNarration(projectId!);
  const generateMusic = useGenerateSceneMusic(projectId!);
  const uploadMusic = useUploadSceneMusic(projectId!);
  const deleteMusic = useDeleteSceneMusic(projectId!);
  const musicFileInputRef = useRef<HTMLInputElement>(null);

  const handleSave = () => {
    onUpdate?.(index, editedScene);
    setIsEditing(false);
  };

  const handleCancel = () => {
    setEditedScene(scene);
    setIsEditing(false);
  };

  const handleGenerate = async () => {
    // Persist pending Steps edits before the backend picks the workflow up
    await ttsSteps.flush();
    generateNarration.mutate({
      sceneId: scene.scene_id ?? index,
      config: {
        tts_method: ttsMethod,
        tts_workflow: ttsMethod === "comfyui" ? ttsWorkflow : undefined,
        voice: voice,
        seed: ttsMethod === "comfyui" && ttsSeed !== "" ? ttsSeed : undefined
      }
    });
    setIsGenDialogOpen(false);
  };

  const handleDeleteNarration = () => {
    deleteNarration.mutate(scene.scene_id ?? index, {
      onSuccess: () => toast.success(`Narration deleted for Scene ${index + 1}`),
      onError: () => toast.error("Failed to delete narration"),
    });
  };

  const handleGenerateMusic = (config: { force?: boolean; musicMode?: string; musicWorkflow?: string; musicPrompt?: string }) => {
    generateMusic.mutate({
      sceneId: scene.scene_id ?? index,
      config: {
        force: config.force || false,
        mode: config.musicMode,
        workflow: config.musicWorkflow,
        prompt_override: config.musicPrompt,
      },
    });
    setIsMusicDialogOpen(false);
  };

  // Re-plan only this scene's shots — other scenes' shots are untouched
  const handleReplanScene = () => {
    replanShots.mutate(
      {
        shots_director: project?.shots_director || "default",
        scene_id: scene.scene_id ?? index,
      },
      {
        onSuccess: () =>
          toast.success(`Scene ${index + 1} re-planned`, {
            description: "Shots for this scene were regenerated from the story.",
          }),
        onError: (err: any) =>
          toast.error("Failed to re-plan scene", {
            description: err?.response?.data?.detail || err?.message || "Please try again.",
          }),
      }
    );
  };

  const handleUploadMusic = (file: File) => {
    uploadMusic.mutate({ sceneId: scene.scene_id ?? index, file }, {
      onSuccess: () => toast.success(`Music uploaded for Scene ${index + 1}`),
      onError: (err: any) => toast.error("Failed to upload music", {
        description: err?.response?.data?.detail || err?.message || "Unknown error",
      }),
    });
  };

  const handleDeleteMusic = () => {
    deleteMusic.mutate({ sceneId: scene.scene_id ?? index }, {
      onSuccess: () => toast.success(`Music deleted for Scene ${index + 1}`),
      onError: () => toast.error("Failed to delete music"),
    });
  };

  const isGenerating = progress !== undefined && progress >= 0;
  const dialogue = scene.dialogue ?? [];
  const dialogueWords = dialogue.reduce(
    (total, entry) => total + (entry.line?.trim() ? entry.line.trim().split(/\s+/).length : 0),
    0,
  );

  if (isEditing) {
    return (
      <div
        className={cn(
          "border rounded-lg p-4 bg-background shadow-sm",
          isDragging && "opacity-50",
        )}
      >
        <div className="flex items-start gap-3 mb-3">
          <GripVertical className="mt-1 text-muted-foreground cursor-move" />
          <div className="flex-1 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium text-muted-foreground">
                Scene {index + 1}
              </span>
              <div className="flex gap-2">
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={handleCancel}
                  className="h-8 w-8"
                >
                  <X className="w-4 h-4" />
                </Button>
                <Button
                  size="icon"
                  onClick={handleSave}
                  className="h-8 w-8"
                >
                  <Check className="w-4 h-4" />
                </Button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div className="md:col-span-2">
                <label className="text-xs text-muted-foreground">Location</label>
                <Input
                  value={editedScene.location}
                  onChange={(e) => setEditedScene({ ...editedScene, location: e.target.value })}
                  className="mt-1 h-8 text-sm"
                />
              </div>

              <div className="md:col-span-2">
                <label className="text-xs text-muted-foreground">Characters (click to select from the story cast)</label>
                <div className="mt-1">
                  <SceneCharactersSelect
                    value={editedScene.characters}
                    onChange={(characters) => setEditedScene({ ...editedScene, characters })}
                    availableCharacters={availableCharacters}
                  />
                </div>
              </div>

              <div>
                <label className="text-xs text-muted-foreground">Action</label>
                <Input
                  value={editedScene.action}
                  onChange={(e) => setEditedScene({ ...editedScene, action: e.target.value })}
                  className="mt-1 h-8 text-sm"
                />
              </div>

              <div>
                <label className="text-xs text-muted-foreground">Emotion</label>
                <Input
                  value={editedScene.emotion}
                  onChange={(e) => setEditedScene({ ...editedScene, emotion: e.target.value })}
                  className="mt-1 h-8 text-sm"
                />
              </div>

              <div className="md:col-span-2">
                <label className="text-xs text-muted-foreground">Narration (the narrator's voice-over only)</label>
                <Textarea
                  value={editedScene.narration}
                  onChange={(e) => setEditedScene({ ...editedScene, narration: e.target.value })}
                  className="mt-1 min-h-[60px] text-sm"
                />
              </div>

              <div className="md:col-span-2">
                <label className="text-xs text-muted-foreground">
                  Dialogue (spoken on screen — every line is placed into this scene's shots when planning)
                </label>
                <SceneDialogueEditor
                  value={editedScene.dialogue ?? []}
                  onChange={(lines) => setEditedScene({ ...editedScene, dialogue: lines })}
                  availableCharacters={availableCharacters}
                />
              </div>

              <div className="md:col-span-2">
                <label className="text-xs text-muted-foreground">Set Prompt (for background generation)</label>
                <Textarea
                  value={editedScene.set_prompt || ""}
                  onChange={(e) => setEditedScene({ ...editedScene, set_prompt: e.target.value })}
                  className="mt-1 min-h-[40px] text-sm"
                  placeholder="Describe the background explicitly..."
                />
              </div>

              <div className="md:col-span-2">
                <label className="text-xs text-muted-foreground">Music Prompt (scene background music)</label>
                <Textarea
                  value={editedScene.music_prompt || ""}
                  onChange={(e) => setEditedScene({ ...editedScene, music_prompt: e.target.value })}
                  className="mt-1 min-h-[40px] text-sm"
                  placeholder="Describe the music: warm hopeful strings, gentle piano, 70 BPM..."
                />
              </div>

              <div>
                <label className="text-xs text-muted-foreground">Duration (seconds)</label>
                <Input
                  type="number"
                  value={editedScene.scene_duration || ""}
                  onChange={(e) => setEditedScene({
                    ...editedScene,
                    scene_duration: e.target.value ? parseInt(e.target.value) : undefined
                  })}
                  className="mt-1 h-8 text-sm"
                  min="5"
                />
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div
      className={cn(
        "border rounded-lg p-4 bg-background hover:shadow-md transition-all group",
        isDragging && "opacity-50",
        isGenerating && "border-primary/50 bg-primary/5"
      )}
    >
      <div className="flex items-start gap-3">
        <GripVertical className="mt-1 text-muted-foreground cursor-move" />
        <div className="flex-1 min-w-0">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold text-primary">
                SCENE {index + 1}
              </span>
              {scene.narration_path && (
                <CheckCircle2 className="w-4 h-4 text-green-500" />
              )}
            </div>

            <div className="flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
              <Button
                variant="ghost"
                size="sm"
                onClick={handleReplanScene}
                disabled={replanShots.isPending}
                className="h-8 gap-1 text-xs"
                title="Re-plan shots for this scene only"
              >
                <RotateCw className={cn("w-3.5 h-3.5", replanShots.isPending && "animate-spin")} />
                Replan
              </Button>
              <Dialog open={isGenDialogOpen} onOpenChange={setIsGenDialogOpen}>
                <DialogTrigger asChild>
                  <Button variant="ghost" size="sm" className="h-8 gap-1 text-xs" disabled={isGenerating}>
                    <Mic className="w-3.5 h-3.5" />
                    Narration
                  </Button>
                </DialogTrigger>
                <DialogContent>
                  <DialogHeader>
                    <DialogTitle>Generate Narration</DialogTitle>
                    <DialogDescription>
                      Configure Text-to-Speech settings for Scene {index + 1}.
                    </DialogDescription>
                  </DialogHeader>
                  <div className="grid gap-4 py-4">
                    <div className="grid grid-cols-4 items-center gap-4">
                      <label className="text-right text-sm">Method</label>
                      <Select value={ttsMethod} onValueChange={setTtsMethod}>
                        <SelectTrigger className="col-span-3">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="local">Local TTS (Edge)</SelectItem>
                          <SelectItem value="elevenlabs">ElevenLabs API</SelectItem>
                          <SelectItem value="comfyui">ComfyUI Workflow</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>

                    {ttsMethod === "comfyui" && (
                      <div className="grid grid-cols-4 items-center gap-4">
                        <label className="text-right text-sm">Workflow</label>
                        <Select value={ttsWorkflow} onValueChange={setTtsWorkflow}>
                          <SelectTrigger className="col-span-3">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {ttsWorkflows.map((wf) => (
                              <SelectItem key={wf} value={wf}>
                                {wf === "default" ? "Default TTS" : wf.replace(/_/g, " ")}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                    )}

                    {ttsMethod === "comfyui" && ttsSteps.hasSteps && (
                      <div className="grid grid-cols-4 items-start gap-4">
                        <label className="text-right text-sm pt-1">Steps</label>
                        <div className="col-span-3">
                          <StepsInput
                            label=""
                            value={ttsSteps.value}
                            onChange={ttsSteps.setSteps}
                            defaultValue={ttsSteps.defaultSteps}
                            hint="Saved for this workflow; the arrow button restores the workflow default."
                          />
                        </div>
                      </div>
                    )}

                    {ttsMethod === "comfyui" && (
                      <div className="grid grid-cols-4 items-start gap-4">
                        <label className="text-right text-sm pt-1">Seed</label>
                        <div className="col-span-3">
                          <SeedInput
                            label=""
                            value={ttsSeed}
                            onChange={setTtsSeed}
                            hint="Random on first generation, then reused (Drama3: the seed picks the voice). Empty = auto."
                          />
                        </div>
                      </div>
                    )}

                    <div className="grid grid-cols-4 items-center gap-4">
                      <label className="text-right text-sm">Voice</label>
                      <Select value={voice} onValueChange={setVoice}>
                        <SelectTrigger className="col-span-3">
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
                  <DialogFooter>
                    <Button variant="outline" onClick={() => setIsGenDialogOpen(false)}>Cancel</Button>
                    <Button onClick={handleGenerate} disabled={generateNarration.isPending}>
                      {generateNarration.isPending && <Loader2 className="w-4 h-4 mr-2 animate-spin" />}
                      Generate
                    </Button>
                  </DialogFooter>
                </DialogContent>
              </Dialog>

              <Button
                variant="ghost"
                size="sm"
                onClick={() => setIsMusicDialogOpen(true)}
                className={cn("h-8 gap-1 text-xs", scene.music_generated && "text-fuchsia-600")}
                title="Generate Music"
              >
                <Music2 className={cn("w-3.5 h-3.5", generateMusic.isPending && "animate-pulse")} />
                Music
              </Button>

              <Button
                variant="ghost"
                size="sm"
                onClick={() => musicFileInputRef.current?.click()}
                className="h-8 w-8"
                disabled={uploadMusic.isPending}
                title="Upload music file"
              >
                <Upload className={cn("w-4 h-4", uploadMusic.isPending && "animate-pulse")} />
              </Button>
              {scene.music_path && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={handleDeleteMusic}
                  className="h-8 w-8 text-destructive hover:text-destructive hover:bg-destructive/10"
                  disabled={deleteMusic.isPending}
                  title="Delete music"
                >
                  <Trash2 className="w-4 h-4" />
                </Button>
              )}
              <input
                ref={musicFileInputRef}
                type="file"
                accept="audio/*,.mp3,.wav,.ogg,.m4a,.aac,.flac"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) handleUploadMusic(file);
                  e.target.value = "";
                }}
              />

              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setEditedScene(scene);
                  setIsEditing(true);
                }}
                className="h-8 w-8"
                title="Edit scene"
              >
                <Edit3 className="w-4 h-4" />
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => onDelete?.(index)}
                className="h-8 w-8 text-destructive hover:text-destructive hover:bg-destructive/10"
                title="Delete scene"
              >
                <Trash2 className="w-4 h-4" />
              </Button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1 mb-3">
            <div className="text-sm">
              <span className="text-muted-foreground font-medium">Location:</span> {scene.location}
            </div>
            <div className="text-sm">
              <span className="text-muted-foreground font-medium">Emotion:</span> {scene.emotion}
            </div>
            <div className="text-sm">
              <span className="text-muted-foreground font-medium">Characters:</span> {scene.characters}
            </div>
            <div className="text-sm">
              <span className="text-muted-foreground font-medium">Duration:</span>{" "}
              {scene.scene_duration ? `${scene.scene_duration}s` : "—"}
            </div>
            <div className="text-sm sm:col-span-2">
              <span className="text-muted-foreground font-medium">Action:</span> {scene.action}
            </div>
          </div>
          
          <div className="bg-muted/50 rounded p-2 mb-3">
            <p className="text-sm italic text-foreground leading-relaxed italic">
              "{scene.narration}"
            </p>
          </div>

          {dialogue.length > 0 && (
            <div className="bg-primary/5 border border-primary/20 rounded p-2 mb-3">
              <div className="flex items-center gap-1.5 mb-1 text-xs font-medium text-primary">
                <MessagesSquare className="w-3.5 h-3.5" />
                Dialogue · {dialogue.length} line{dialogue.length === 1 ? "" : "s"} · {dialogueWords} words
              </div>
              <ol className="space-y-1">
                {dialogue.map((entry, i) => (
                  <li key={i} className="text-sm leading-relaxed">
                    <span className="font-semibold">{entry.speaker}</span>
                    {entry.delivery && <span className="text-muted-foreground"> ({entry.delivery})</span>}
                    <span className="italic text-foreground/90" dir="auto">: “{entry.line}”</span>
                  </li>
                ))}
              </ol>
            </div>
          )}

          <div className="mb-4 pt-2 border-t border-border/30">
             <SceneBackgroundManager
                scene={scene}
                projectId={projectId}
                onUpdate={() => onUpdate?.(index, scene)}
                projectType={projectType}
             />
          </div>

          {scene.set_prompt && (
            <div className="text-sm mb-3 text-foreground/80 bg-secondary/10 p-2 rounded border border-border/30">
              {scene.set_prompt}
            </div>
          )}

          {isGenerating ? (
            <div className="mt-4 space-y-2">
              <div className="flex justify-between items-center text-xs">
                <span className="flex items-center gap-2">
                  <Loader2 className="w-3 h-3 animate-spin" />
                  Generating narration...
                </span>
                <span>{progress}%</span>
              </div>
              <div className="flex items-center gap-2">
                <Progress value={progress} className="h-1.5 flex-1" />
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 px-2 text-[10px]"
                  onClick={() => cancelNarration.mutate(index)}
                >
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-3">
              {scene.narration_path && (
                <div className="flex items-center gap-2 bg-secondary/30 rounded-full px-3 py-1 border border-secondary">
                  <Play className="w-3 h-3 text-primary fill-primary" />
                  <span className="text-xs font-medium truncate max-w-[150px]">
                    {scene.narration_path.split('/').pop()}
                  </span>
                  <audio
                    src={`/api/projects/${projectId}/narration/${scene.narration_path.split('/').pop()}`}
                    controls
                    className="hidden"
                    id={`audio-scene-${index}`}
                  />
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-5 w-5 rounded-full"
                    onClick={() => {
                      const audio = document.getElementById(`audio-scene-${index}`) as HTMLAudioElement;
                      if (audio) audio.play();
                    }}
                  >
                    <Play className="w-2.5 h-2.5" />
                  </Button>
                </div>
              )}

              {scene.narration_paths && scene.narration_paths.length > 1 && (
                <Select
                  value={scene.narration_path}
                  onValueChange={(val) => selectNarration.mutate({ sceneId: scene.scene_id ?? index, narrationPath: val })}
                >
                  <SelectTrigger className="h-8 w-auto min-w-[120px] text-xs py-0 px-2 rounded-full">
                    <SelectValue placeholder="Variations" />
                  </SelectTrigger>
                  <SelectContent>
                    {scene.narration_paths.map((path) => (
                      <SelectItem key={path} value={path} className="text-xs">
                        {path.split('_').pop()?.split('.')[0] || path}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}

              {scene.narration_path && (
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-6 w-6 text-destructive hover:text-destructive hover:bg-destructive/10"
                  title="Delete narration audio"
                  disabled={deleteNarration.isPending}
                  onClick={handleDeleteNarration}
                >
                  {deleteNarration.isPending
                    ? <Loader2 className="w-3 h-3 animate-spin" />
                    : <Trash2 className="w-3 h-3" />}
                </Button>
              )}

              {scene.music_path && (
                <div className="flex items-center gap-2 bg-fuchsia-500/5 border border-fuchsia-500/20 rounded-full px-3 py-1">
                  <Music2 className="w-3 h-3 text-fuchsia-600 shrink-0" />
                  <audio
                    src={getMediaUrl(scene.music_path)}
                    controls
                    className="h-6 max-w-[220px]"
                  />
                </div>
              )}
            </div>
          )}
        </div>

        <GenerationDialog
          isOpen={isMusicDialogOpen}
          onClose={() => setIsMusicDialogOpen(false)}
          type="music"
          projectId={projectId}
          isPending={generateMusic.isPending}
          title={`Generate Music — Scene ${index + 1}`}
          defaultMusicPrompt={scene.music_prompt || ""}
          defaultSeed={scene.music_seed}
          onSubmit={handleGenerateMusic}
        />
      </div>
    </div>
  );
}
