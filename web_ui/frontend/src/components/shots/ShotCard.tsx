/**
 * ShotCard component - Individual shot with editing and regeneration
 */
import { useState, useRef, useEffect, useCallback, useMemo } from "react";
import {
  Edit3,
  RefreshCw,
  Image,
  Layers,
  Video,
  Check,
  X,
  Loader2,
  Clock,
  Plus,
  Trash2,
  Wand2,
  Upload,
  Maximize2,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  Copy,
  ClipboardCheck,
  GripVertical,
  Volume2,
  Music2,
  Paperclip,
  FolderInput,
  User,
  Package,
  Mountain,
  type LucideIcon,
} from "lucide-react";
import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { Shot, Character, Prop } from "@/types";
import { toast } from "sonner";
import {
  useUpdateShot,
  useGenerateImage,
  useGenerateVideo,
  useSelectImage,
  useRemoveWatermark,
  useUploadShotImage,
  useDeleteVariationImage,
  useSelectVideo,
  useDeleteVariationVideo,
  useUploadShotVideo,
  useGenerateSoundFX,
  useGenerateShotMusic,
  useUploadShotMusic,
  useDeleteShotMusic,
} from "@/hooks/useShots";
import { useDirectors, useConfig } from "@/hooks/useDirectors";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";
import { cn, getMediaUrl, projectMediaRef } from "@/lib/utils";
import { sceneDisplayNumber } from "@/lib/sceneIds";
import { useShotReferences } from "@/hooks/useAssets";
import { Button } from "@/components/ui/button";
import ShotReferencesDialog from "@/components/assets/ShotReferencesDialog";
import SaveToLibraryDialog from "@/components/assets/SaveToLibraryDialog";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { GenerationDialog } from "./GenerationDialog";
import { ShotDialogueBox } from "./ShotDialogueBox";
import { ImageLightbox } from "@/components/ui/ImageLightbox";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

interface ShotCardProps {
  shot: Shot;
  projectId: string;
  showIndex?: boolean;
  selectable?: boolean;
  selected?: boolean;
  onSelectChange?: (selected: boolean) => void;
  isGenerating?: boolean;
  isQueued?: boolean;
  progress?: number;
  onCancel?: () => void;
  onInsertBefore?: () => void;
  onInsertAfter?: () => void;
  onDelete?: () => void;
  viewModeOverride?: "image" | "video" | null;
  scenes?: any[];
  /** Story cast — resolves character chips to their reference sheets */
  characters?: Character[];
  /** Story props — resolves prop chips to their reference sheets */
  props?: Prop[];
  aspectRatio?: string;
  projectDirector?: string;
}

// Script ranges kept by the name normalizer — Latin, Greek, Cyrillic, Arabic
// (incl. Urdu), Hebrew, CJK, kana, Hangul. Everything else (punctuation,
// emoji) collapses to a space.
const KEEP_SCRIPTS = "0-9a-zà-öø-ÿ\u00c0-\u024f\u0370-\u03ff\u0400-\u04ff\u0590-\u05ff\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af";

// Tolerant name matching for reference lookups (compact mirror of the
// backend's resolve_character_name): exact match, normalized-key match
// (qualifiers like "(Red Snake)" dropped), then word containment with the
// fewest-extra-words winner.
const normKey = (s: string) =>
  s
    .toLowerCase()
    .replace(/[(（][^)）]*[)）]|\[[^\]]*\]|【[^】]*】/g, " ")
    .replace(new RegExp(`[^${KEEP_SCRIPTS}]+`, "g"), " ")
    .trim();

function resolveReferenceName(raw: string, names: string[]): string | null {
  const rawKey = normKey(raw || "");
  if (!rawKey || names.length === 0) return null;
  for (const n of names) {
    if (normKey(n) === rawKey) return n;
  }
  const rawWords = new Set(rawKey.split(" "));
  let best: string | null = null;
  let bestExtra = Infinity;
  let ties = 0;
  for (const n of names) {
    const words = n.toLowerCase().split(new RegExp(`[^${KEEP_SCRIPTS}]+`)).filter(Boolean);
    if (words.length > 0 && [...rawWords].every((w) => w.length >= 2 && words.includes(w))) {
      const extra = words.length - rawWords.size;
      if (extra < bestExtra) {
        best = n;
        bestExtra = extra;
        ties = 1;
      } else if (extra === bestExtra) {
        ties++;
      }
    }
  }
  return ties === 1 ? best : null;
}

type PromptTab = "image" | "video" | "motion" | "soundfx" | "music";
type MediaView = "image" | "video" | "soundfx" | "music";

// Prompt tab triggers size to their label and share the leftover width, so all
// five labels fit a narrow card; they only wrap when the card is too narrow to
// hold them on one line.
const PROMPT_TAB_TRIGGER_CLASS = "flex-auto whitespace-normal px-1 py-1 text-xs";

// Audio preview filling the media box in the Sound FX / Music views
function AudioPreview({
  src,
  label,
  icon: Icon,
  loop = false,
}: {
  src: string;
  label: string;
  icon: LucideIcon;
  loop?: boolean;
}) {
  return (
    <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 px-6">
      <div className="flex items-center gap-1.5 text-xs text-muted-foreground uppercase font-bold tracking-wider">
        <Icon className="w-3.5 h-3.5" />
        {label}
      </div>
      <audio key={src} src={src} controls loop={loop} className="w-full max-w-xs" />
    </div>
  );
}

export function ShotCard({
  shot,
  projectId,
  showIndex = true,
  selectable = false,
  selected = false,
  onSelectChange,
  isGenerating = false,
  isQueued = false,
  progress,
  onCancel,
  onInsertBefore,
  onInsertAfter,
  onDelete,
  viewModeOverride,
  scenes,
  characters,
  props: storyProps,
  aspectRatio = "16:9",
  projectDirector,
}: ShotCardProps) {
  // Characters referenced by this shot (r2v/planner `characters` list, falling
  // back to the single `character_name` used by FLFI2V shots), deduplicated
  const shotCharacters = Array.from(
    new Set(
      (shot.characters?.length
        ? shot.characters
        : shot.character_name
          ? [shot.character_name]
          : []
      ).filter(Boolean)
    )
  );
  const shotProps = Array.from(new Set((shot.props || []).filter(Boolean)));

  // Reference-sheet lookups: the owning scene's background image, plus each
  // chip's reference image resolved tolerantly against the story cast
  const sceneRef = scenes?.find((s) => s.scene_id === shot.scene_id);
  const backgroundRefPath = sceneRef?.background_image_path || null;
  const charNameToRef = useMemo(() => {
    const map = new Map<string, string>();
    (characters || []).forEach((c) => {
      if (c.name && c.character_reference_image_path) {
        map.set(normKey(c.name), c.character_reference_image_path);
      }
    });
    return map;
  }, [characters]);
  // Variant sheets per character: alternate looks that replace the base sheet
  // on the scenes they cover (mirrors sync_shot_video_refs' routing)
  const charVariantToRefs = useMemo(() => {
    const map = new Map<string, Array<{ variantName: string; scenes: (number | string)[]; ref: string }>>();
    (characters || []).forEach((c) => {
      const entries: Array<{ variantName: string; scenes: (number | string)[]; ref: string }> = [];
      (c.variants || []).forEach((v) => {
        if (v.name && v.reference_image_path) {
          entries.push({ variantName: v.name, scenes: v.scenes || [], ref: v.reference_image_path });
        }
      });
      if (c.name && entries.length) map.set(normKey(c.name), entries);
    });
    return map;
  }, [characters]);
  const propNameToRef = useMemo(() => {
    const map = new Map<string, string>();
    (storyProps || []).forEach((p) => {
      if (p.name && p.reference_image_path) {
        map.set(normKey(p.name), p.reference_image_path);
      }
    });
    return map;
  }, [storyProps]);
  const charRefFor = (name: string) => {
    const match = resolveReferenceName(
      name,
      (characters || []).filter((c) => c.character_reference_image_path).map((c) => c.name)
    );
    if (!match) return null;
    // Variant routing, same priority as sync_shot_video_refs: this shot's
    // manual override wins, then the variant covering this scene, then base
    const overrides = shot.character_variants || {};
    const wanted = overrides[match];
    const variants = charVariantToRefs.get(normKey(match)) || [];
    if (wanted) {
      const hit = variants.find((v) => v.variantName.toLowerCase() === wanted.toLowerCase());
      if (hit) return hit.ref;
    } else if (shot.scene_id !== null && shot.scene_id !== undefined) {
      const sceneHit = variants.find((v) => v.scenes.includes(shot.scene_id as number));
      if (sceneHit) return sceneHit.ref;
    }
    return charNameToRef.get(normKey(match)) || null;
  };
  const propRefFor = (name: string) => {
    const match = resolveReferenceName(name, (storyProps || []).map((p) => p.name));
    return match ? propNameToRef.get(normKey(match)) || null : null;
  };

  // Attached asset references (resolved server-side) — library picks and
  // manual attaches are shown as extra chips in the reference row below.
  // Refs already represented by the background/character/prop chips actually
  // rendered for THIS shot are excluded to avoid duplicates.
  const { data: attachedRefEntries = [] } = useShotReferences(projectId, shot.id ?? shot.index);
  // Friendly metadata for refs that belong to the story (character sheets,
  // scene backgrounds, prop sheets) — chips fall back to the resolved title
  // for plain library picks.
  const friendlyRefMeta = useMemo(() => {
    const map = new Map<string, { label: string; kind: "character" | "prop" | "background"; name?: string }>();
    (characters || []).forEach((c) => {
      const ref = projectMediaRef(projectId, c.character_reference_image_path);
      if (ref && c.name) map.set(ref, { label: `${c.name} — character sheet`, kind: "character", name: c.name });
      (c.variants || []).forEach((v) => {
        const vref = projectMediaRef(projectId, v.reference_image_path);
        if (vref && c.name) map.set(vref, { label: `${c.name} — ${v.name} sheet`, kind: "character", name: c.name });
      });
    });
    (storyProps || []).forEach((p) => {
      const ref = projectMediaRef(projectId, p.reference_image_path);
      if (ref && p.name) map.set(ref, { label: `${p.name} — prop reference`, kind: "prop", name: p.name });
    });
    (scenes || []).forEach((s, i) => {
      const ref = projectMediaRef(projectId, s.background_image_path);
      if (ref) {
        const num = sceneDisplayNumber(scenes, s.scene_id) ?? i + 1;
        map.set(ref, { label: `Scene ${num} background${s.location ? ` — ${s.location.slice(0, 40)}` : ""}`, kind: "background" });
      }
    });
    return map;
  }, [characters, storyProps, scenes, projectId]);
  const extraRefEntries = useMemo(() => {
    const displayed = new Set<string>();
    const bgRef = projectMediaRef(projectId, backgroundRefPath);
    if (bgRef) displayed.add(bgRef);
    shotCharacters.forEach((name) => {
      const r = projectMediaRef(projectId, charRefFor(name));
      if (r) displayed.add(r);
    });
    (shot.props || []).forEach((name) => {
      const r = projectMediaRef(projectId, propRefFor(name));
      if (r) displayed.add(r);
    });
    return attachedRefEntries.filter((e) => e.exists && e.type === "image" && !displayed.has(e.ref));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attachedRefEntries, projectId, backgroundRefPath, shotCharacters, shot.props, charNameToRef, propNameToRef, characters, storyProps, scenes]);

  // Reference currently hovered on a chip — rendered as an overlay in the
  // media preview box instead of the shot's own image/video
  const [hoverPreview, setHoverPreview] = useState<{ src: string; label: string } | null>(null);
  // Reference clicked in the hover overlay — pinned fullscreen until closed
  const [refLightbox, setRefLightbox] = useState<{ src: string; label: string } | null>(null);
  const previewHandlers = (src: string | null, label: string) => ({
    onMouseEnter: () => {
      if (src) setHoverPreview({ src, label });
    },
    onMouseLeave: () => {
      setHoverPreview((cur) => (cur?.src === src ? null : cur));
    },
  });
  const [isEditing, setIsEditing] = useState(false);
  const [editedShot, setEditedShot] = useState(shot);
  // The prompt tab selected at the top of the card also selects what the media
  // box previews; Motion rides on the video preview
  const [activeTab, setActiveTab] = useState<PromptTab>("image");
  const viewMode: MediaView = activeTab === "motion" ? "video" : activeTab;

  // FLFI2V state management
  const [activeImageMode, setActiveImageMode] = useState<"then" | "now">("now");
  const [activeVideoMode, setActiveVideoMode] = useState<"meeting" | "departure">("meeting");

  // Update cache buster when video mode or image mode changes to force media reload
  useEffect(() => {
    if (shot.is_flfi2v) {
      setCacheBuster(Date.now());
    }
  }, [activeVideoMode, activeImageMode, shot.is_flfi2v]);

  const prevSoundFXGenerated = useRef(shot.soundfx_generated);

  // Auto-switch to the Sound FX tab when sound FX is newly generated or finished
  useEffect(() => {
    if (shot.soundfx_generated && !prevSoundFXGenerated.current) {
      setActiveTab("soundfx");
      setCacheBuster(Date.now());
    }
    prevSoundFXGenerated.current = shot.soundfx_generated;
  }, [shot.soundfx_generated]);

  // Update editedShot when shot prop changes (e.g., after regeneration)
  useEffect(() => {
    setEditedShot(shot);
    // Force cache buster update when shot changes to refresh media URLs
    if (shot.is_flfi2v) {
      setCacheBuster(Date.now());
    }
  }, [shot]);

  // Regeneration modal state
  const [showRegenModal, setShowRegenModal] = useState<
    "image" | "video" | "soundfx" | "music" | null
  >(null);
  const [defaultPromptOverride, setDefaultPromptOverride] = useState("");

  // ... rest of the hook setup ...
  const queryClient = useQueryClient();
  const updateShot = useUpdateShot(projectId, shot.index);
  const generateImage = useGenerateImage(projectId);
  const generateVideo = useGenerateVideo(projectId);
  const selectImage = useSelectImage(projectId);
  const removeWatermark = useRemoveWatermark(projectId);
  const uploadImage = useUploadShotImage(projectId);
  const deleteVariation = useDeleteVariationImage(projectId);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const musicFileInputRef = useRef<HTMLInputElement>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [isVideoUploading, setIsVideoUploading] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [cacheBuster, setCacheBuster] = useState(Date.now());
  const [showGalleryModal, setShowGalleryModal] = useState(false);
  const [referencesOpen, setReferencesOpen] = useState(false);
  const [saveLibOpen, setSaveLibOpen] = useState(false);
  const [copiedField, setCopiedField] = useState<string | null>(null);
  // fullscreenVariationIndex: index into shot.image_paths; null = closed
  const [fullscreenVariationIndex, setFullscreenVariationIndex] = useState<number | null>(null);
  const [isImagePromptExpanded, setIsImagePromptExpanded] = useState(false);
  const [isMotionPromptExpanded, setIsMotionPromptExpanded] = useState(false);
  const [isVideoPromptExpanded, setIsVideoPromptExpanded] = useState(false);
  const [isSoundfxPromptExpanded, setIsSoundfxPromptExpanded] = useState(false);
  const [isMusicPromptExpanded, setIsMusicPromptExpanded] = useState(false);

  const uploadVideo = useUploadShotVideo(projectId);
  const selectVideo = useSelectVideo(projectId);
  const deleteVariationVideo = useDeleteVariationVideo(projectId);
  const generateSoundFX = useGenerateSoundFX(projectId);
  const generateMusic = useGenerateShotMusic(projectId);
  const uploadMusic = useUploadShotMusic(projectId);
  const deleteMusic = useDeleteShotMusic(projectId);

  const { data: globalConfig } = useConfig();

  // Drag and drop functionality
  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({
    id: shot.index,
    disabled: isEditing || isGenerating,
  });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.5 : 1,
  };

  // Derived data for the fullscreen carousel
  // For FLFI2V shots, construct array with THEN and NOW images
  const fsImages = (() => {
    if (shot.is_flfi2v && viewMode === "image") {
      const filtered = (shot.image_paths ?? []).filter(p => activeImageMode === "then" ? p.includes("_then_") : !p.includes("_then_"));
      if (filtered.length > 0) return filtered;
      const activePath = activeImageMode === "then" ? shot.then_image_path : shot.now_image_path;
      return activePath ? [activePath] : [];
    }
    if (viewMode === "soundfx") return [shot.soundfx_path || ""];
    if (viewMode === "music") return [shot.music_path || ""];
    return viewMode === "video" ? (shot.video_paths ?? []) : (shot.image_paths ?? []);
  })();
  const fsTotal = fsImages.length;

  const openFullscreen = useCallback((idx: number) => {
    setFullscreenVariationIndex(Math.max(0, Math.min(idx, fsTotal - 1)));
  }, [fsTotal]);

  const closeFullscreen = useCallback(() => setFullscreenVariationIndex(null), []);

  const fsNext = useCallback(() => {
    setFullscreenVariationIndex((i) => i === null ? null : (i + 1) % fsTotal);
  }, [fsTotal]);

  const fsPrev = useCallback(() => {
    setFullscreenVariationIndex((i) => i === null ? null : (i - 1 + fsTotal) % fsTotal);
  }, [fsTotal]);

  // Keyboard navigation for fullscreen
  useEffect(() => {
    if (fullscreenVariationIndex === null) return;
    const handler = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") { e.preventDefault(); fsNext(); }
      if (e.key === "ArrowLeft") { e.preventDefault(); fsPrev(); }
      if (e.key === "Escape") { e.preventDefault(); closeFullscreen(); }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [fullscreenVariationIndex, fsNext, fsPrev, closeFullscreen]);

  // Switch to the Image / Video tab when the grid's global view override changes
  useEffect(() => {
    if (viewModeOverride) {
      setActiveTab(viewModeOverride);
    }
  }, [viewModeOverride]);

  const variationsCount = (() => {
    if (viewMode === "video") return shot.video_paths?.length ?? 0;
    if (viewMode === "soundfx" || viewMode === "music") return 1;
    if (shot.is_flfi2v) {
      return (shot.image_paths ?? []).filter(p => activeImageMode === "then" ? p.includes("_then_") : !p.includes("_then_")).length;
    }
    return shot.image_paths?.length ?? 0;
  })();

  const hasMultipleVariations = variationsCount > 1;

  // The media the "Save to Asset Library" action exports (active view mode)
  const saveToLibraryMedia = (() => {
    if (viewMode === "video") {
      const path = shot.is_flfi2v
        ? (shot.departure_video_path || shot.meeting_video_path)
        : shot.video_path;
      return path ? {
        ref: `p/${projectId}/videos/${path.split(/[\\/]/).pop()}`,
        kind: "video" as const,
        title: `Shot ${shot.index} video`,
      } : null;
    }
    const path = shot.is_flfi2v
      ? (shot.now_image_path || shot.then_image_path)
      : shot.image_path;
    return path ? {
      ref: `p/${projectId}/images/${path.split(/[\\/]/).pop()}`,
      kind: "image" as const,
      title: `Shot ${shot.index} image`,
    } : null;
  })();

  const handleRefresh = async () => {
    setIsRefreshing(true);
    await queryClient.invalidateQueries({ queryKey: ["shots", projectId] });
    await queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    setCacheBuster(Date.now());
    setTimeout(() => setIsRefreshing(false), 600);
  };

  const handleSave = async () => {
    try {
      await updateShot.mutateAsync({
        duration: editedShot.duration ?? undefined,
        image_prompt: editedShot.image_prompt,
        motion_prompt: editedShot.motion_prompt,
        video_prompt: editedShot.video_prompt ?? undefined,
        prompt_type: editedShot.prompt_type ?? undefined,
        camera: editedShot.camera,
        narration: editedShot.narration,
        scene_id: editedShot.scene_id,
        // FLFI2V fields
        then_image_prompt: editedShot.then_image_prompt,
        now_image_prompt: editedShot.now_image_prompt,
        meeting_video_prompt: editedShot.meeting_video_prompt,
        departure_video_prompt: editedShot.departure_video_prompt,
        soundfx_prompt: editedShot.soundfx_prompt,
        music_prompt: editedShot.music_prompt,
      });
      setIsEditing(false);
      toast.success("Shot updated successfully", {
        description: `Shot ${shot.index} has been saved.`,
      });
    } catch (error) {
      console.error("Failed to update shot:", error);
      toast.error("Failed to update shot", {
        description: "Please try again.",
      });
    }
  };

  const handleCancel = () => {
    setEditedShot(shot);
    setIsEditing(false);
  };

  const handleGenerateImage = async () => {
    // Pre-populate prompt textarea with the shot's current prompt
    const promptToUse = shot.is_flfi2v
      ? (activeImageMode === 'then' ? shot.then_image_prompt : shot.now_image_prompt) || shot.image_prompt
      : shot.image_prompt;
    setDefaultPromptOverride(promptToUse ?? "");
    setShowRegenModal("image");
  };

  const handleGenerateVideo = async () => {
    setShowRegenModal("video");
  };

  const imageUrl = shot.is_flfi2v
    ? getMediaUrl(
      activeImageMode === 'then'
        ? shot.then_image_path || shot.now_image_path || shot.image_path
        : shot.now_image_path || shot.then_image_path || shot.image_path
    )
    : getMediaUrl(shot.image_path);
  const videoUrl = shot.is_flfi2v
    ? getMediaUrl(
      activeVideoMode === 'meeting'
        ? shot.meeting_video_path || shot.departure_video_path || shot.video_path
        : shot.departure_video_path || shot.meeting_video_path || shot.video_path
    )
    : getMediaUrl(shot.video_path);
  const soundfxUrl = getMediaUrl(shot.soundfx_path || null);
  const musicUrl = getMediaUrl(shot.music_path || null);

  // Append cache-busting param so browser fetches the latest file from disk
  const bustCache = (url: string) =>
    url ? `${url}${url.includes("?") ? "&" : "?"}t=${cacheBuster}` : "";
  const cachedImageUrl = bustCache(imageUrl);

  // Fullscreen carousel URL (computed after bustCache is available)
  const fsUrl = fullscreenVariationIndex !== null && fsTotal > 0
    ? bustCache(getMediaUrl(fsImages[fullscreenVariationIndex]))
    : null;
  const cachedVideoUrl = bustCache(videoUrl);
  const cachedSoundfxUrl = bustCache(soundfxUrl);
  const cachedMusicUrl = bustCache(musicUrl);

  if (isEditing) {
    return (
      <div
        className={cn(
          "border rounded-lg p-4 bg-background",
          selected && "border-primary ring-1 ring-primary",
        )}
      >
        <div className="flex items-center justify-between mb-3">
          <span className="text-sm font-medium text-muted-foreground">
            Shot {shot.index}
          </span>
          <div className="flex gap-2">
            <button
              onClick={handleCancel}
              className="p-1 hover:bg-muted rounded"
              title="Cancel"
            >
              <X className="w-4 h-4" />
            </button>
            <button
              onClick={handleSave}
              disabled={updateShot.isPending}
              className="p-1 bg-primary text-primary-foreground rounded hover:bg-primary/90 disabled:opacity-50"
              title="Save"
            >
              <Check className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="space-y-3">
          {/* Clip duration sits above the prompts */}
          {!shot.is_flfi2v && (
            <div>
              <div className="flex items-center gap-3">
                <div>
                  <label className="text-xs text-muted-foreground">
                    Clip Duration (1-15s)
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={15}
                    step={0.5}
                    value={editedShot.duration ?? ""}
                    onChange={(e) =>
                      setEditedShot({
                        ...editedShot,
                        duration: e.target.value === "" ? null : Number(e.target.value),
                      })
                    }
                    placeholder="default"
                    className="mt-1 w-24 text-sm border rounded-md px-2 py-1.5 bg-background"
                  />
                </div>
              </div>
            </div>
          )}

          {/* FLFI2V Image Prompts */}
          {shot.is_flfi2v ? (
            <>
              <div>
                <label className="text-xs text-purple-600 font-semibold">THEN Image Prompt</label>
                <Textarea
                  value={editedShot.then_image_prompt || ""}
                  onChange={(e) =>
                    setEditedShot({ ...editedShot, then_image_prompt: e.target.value })
                  }
                  placeholder="Prompt for THEN image (original appearance)"
                  className="mt-1 min-h-[80px] border-purple-200 focus:border-purple-500"
                />
              </div>

              <div>
                <label className="text-xs text-pink-600 font-semibold">NOW Image Prompt</label>
                <Textarea
                  value={editedShot.now_image_prompt || ""}
                  onChange={(e) =>
                    setEditedShot({ ...editedShot, now_image_prompt: e.target.value })
                  }
                  placeholder="Prompt for NOW image (current appearance with selfie)"
                  className="mt-1 min-h-[80px] border-pink-200 focus:border-pink-500"
                />
              </div>
            </>
          ) : (
            <div>
              <label className="text-xs text-muted-foreground">
                Image Prompt
              </label>
              <Textarea
                value={editedShot.image_prompt}
                onChange={(e) =>
                  setEditedShot({ ...editedShot, image_prompt: e.target.value })
                }
                className="mt-1 min-h-[120px]"
              />
            </div>
          )}

          {/* FLFI2V Motion Prompts */}
          {shot.is_flfi2v ? (
            <>
              <div>
                <label className="text-xs text-purple-600 font-semibold">Meeting Video Prompt</label>
                <Textarea
                  value={editedShot.meeting_video_prompt || ""}
                  onChange={(e) =>
                    setEditedShot({ ...editedShot, meeting_video_prompt: e.target.value })
                  }
                  placeholder="Prompt for meeting video (arrival at set)"
                  className="mt-1 min-h-[80px] border-purple-200 focus:border-purple-500"
                />
              </div>

              <div>
                <label className="text-xs text-pink-600 font-semibold">Departure Video Prompt</label>
                <Textarea
                  value={editedShot.departure_video_prompt || ""}
                  onChange={(e) =>
                    setEditedShot({ ...editedShot, departure_video_prompt: e.target.value })
                  }
                  placeholder="Prompt for departure video (leaving set)"
                  className="mt-1 min-h-[80px] border-pink-200 focus:border-pink-500"
                />
              </div>
            </>
          ) : (
            <>
              <div>
                <label className="text-xs text-muted-foreground">
                  Motion Prompt
                </label>
                <Textarea
                  value={editedShot.motion_prompt}
                  onChange={(e) =>
                    setEditedShot({ ...editedShot, motion_prompt: e.target.value })
                  }
                  className="mt-1 min-h-[120px]"
                />
              </div>

              <div>
                <label className="text-xs text-muted-foreground">
                  Video Prompt (MiniMax H3 - timestamped)
                </label>
                <Textarea
                  value={editedShot.video_prompt || ""}
                  onChange={(e) =>
                    setEditedShot({ ...editedShot, video_prompt: e.target.value })
                  }
                  placeholder="Detailed timestamped video prompt (integrated_multimodal_description / overall_soundscape / non_diegetic_music)"
                  className="mt-1 min-h-[160px] font-mono text-xs"
                />
                <label className="text-xs text-muted-foreground mt-2 block">
                  Prompt Override
                </label>
                <select
                  value={editedShot.prompt_type ?? ""}
                  onChange={(e) =>
                    setEditedShot({
                      ...editedShot,
                      prompt_type: (e.target.value || null) as "motion" | "video" | null,
                    })
                  }
                  className="mt-1 w-full text-sm border rounded-md px-2 py-1.5 bg-background"
                >
                  <option value="">Project default</option>
                  <option value="video">Video Prompt</option>
                  <option value="motion">Motion Prompt</option>
                </select>
              </div>

              <div>
                <label className="text-xs text-muted-foreground uppercase font-bold tracking-wider">
                  Sound FX Prompt
                </label>
                <Textarea
                  value={editedShot.soundfx_prompt || ""}
                  onChange={(e) =>
                    setEditedShot({ ...editedShot, soundfx_prompt: e.target.value })
                  }
                  placeholder="Describe sounds: wind, footsteps, crowd..."
                  className="mt-1 min-h-[60px] bg-muted/20"
                />
                <p className="text-[10px] text-muted-foreground mt-1">
                  Visible cues from motion prompt will be used if left blank.
                </p>
              </div>
            </>
          )}

          <div>
            <label className="text-xs text-muted-foreground uppercase font-bold tracking-wider">
              Music Prompt
            </label>
            <Textarea
              value={editedShot.music_prompt || ""}
              onChange={(e) =>
                setEditedShot({ ...editedShot, music_prompt: e.target.value })
              }
              placeholder="Describe the music: slow melancholic piano, ambient pads, 80 BPM..."
              className="mt-1 min-h-[60px] bg-muted/20"
            />
            <p className="text-[10px] text-muted-foreground mt-1">
              Background music generated per shot; style, mood, tempo, instruments.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-muted-foreground">Camera</label>
              <Input
                type="text"
                value={editedShot.camera}
                onChange={(e) =>
                  setEditedShot({ ...editedShot, camera: e.target.value })
                }
                className="mt-1"
              />
            </div>

            <div>
              <label className="text-xs text-muted-foreground">Narration</label>
              <Input
                type="text"
                value={editedShot.narration}
                onChange={(e) =>
                  setEditedShot({ ...editedShot, narration: e.target.value })
                }
                className="mt-1"
              />
            </div>
          </div>

          {scenes && scenes.length > 0 && (
            <div>
              <label className="text-xs text-muted-foreground">Scene</label>
              <Select
                value={(editedShot.scene_id !== undefined && editedShot.scene_id !== null) ? editedShot.scene_id.toString() : "null"}
                onValueChange={(val) => setEditedShot({ ...editedShot, scene_id: val === "null" ? null : val })}
              >
                <SelectTrigger className="mt-1">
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
        </div>
      </div>
    );
  }

  return (
    <div
      ref={setNodeRef}
      style={style}
      className={cn(
        "border rounded-lg p-4 bg-background hover:shadow-md transition-shadow relative",
        selected && "border-primary ring-1 ring-primary",
        isDragging && "shadow-xl",
      )}
    >
      {/* The tabs wrap the card: the tab bar sits below the shot number row, the
          prompt panels at the bottom. The selected tab also picks what the media
          box previews (Motion rides on the video preview). */}
      <Tabs value={activeTab} onValueChange={(value) => setActiveTab(value as PromptTab)}>
        {/* Header */}
        <div className="flex items-center gap-2 min-w-0 mb-1.5">
          {/* Drag Handle */}
          <button
            {...attributes}
            {...listeners}
            className="shrink-0 cursor-grab active:cursor-grabbing text-muted-foreground hover:text-foreground transition-colors p-0.5 rounded hover:bg-muted/50"
            title="Drag to reorder"
          >
            <GripVertical className="w-4 h-4" />
          </button>
          {selectable && (
            <Checkbox
              checked={selected}
              onCheckedChange={(checked) => onSelectChange?.(checked === true)}
              className="mr-1 shrink-0"
            />
          )}
          {showIndex && (
            <span className="text-sm font-medium text-muted-foreground whitespace-nowrap shrink-0">
              {shot.index}
            </span>
          )}
          {shot.camera && (
            <span
              className="text-[10px] bg-muted px-1.5 py-0.5 rounded text-muted-foreground uppercase font-semibold tracking-wider max-w-[160px] truncate whitespace-nowrap min-w-0"
              title={`Camera: ${shot.camera}`}
            >
              {shot.camera}
            </span>
          )}
          {shot.duration != null && (
            <span
              className="text-[9px] px-1.5 py-0.5 rounded font-semibold bg-slate-500 text-white whitespace-nowrap shrink-0"
              title="Clip duration (seconds)"
            >
              {shot.duration}s
            </span>
          )}
        </div>

        <TabsList className="mb-3 flex h-auto min-h-8 w-full">
          <TabsTrigger value="image" className={PROMPT_TAB_TRIGGER_CLASS}>
            Image
          </TabsTrigger>
          <TabsTrigger value="video" className={PROMPT_TAB_TRIGGER_CLASS}>
            Video
          </TabsTrigger>
          <TabsTrigger value="motion" className={PROMPT_TAB_TRIGGER_CLASS}>
            Motion
          </TabsTrigger>
          <TabsTrigger value="soundfx" className={PROMPT_TAB_TRIGGER_CLASS}>
            Sound FX
          </TabsTrigger>
          <TabsTrigger value="music" className={PROMPT_TAB_TRIGGER_CLASS}>
            Music
          </TabsTrigger>
        </TabsList>

        {/* Action buttons row — grouped by function: the generate / upload pair
            for this tab's media first, then actions on the current image or
            video, then prompt and shot actions */}
        <div className="flex justify-end mb-1.5">
          <div className="flex flex-wrap items-center gap-1 bg-muted/30 p-1 rounded-md">
            {/* Hidden file inputs behind the upload buttons */}
            <input
              ref={fileInputRef}
              type="file"
              accept={activeTab === "image" ? "image/*" : "video/*"}
              className="hidden"
              onChange={async (e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                // Reset so the same file can be re-selected later
                e.target.value = "";

                // Detect file type
                const isVideo = file.type.startsWith('video/');
                const isImage = file.type.startsWith('image/');

                // Use ID if available, otherwise index (string or number)
                const shotIdOrIndex = shot.id || shot.index;

                if (isVideo) {
                  setIsVideoUploading(true);
                  try {
                    // For FLFI2V shots, pass the current variant (meeting/departure)
                    const variant = shot.is_flfi2v ? activeVideoMode : undefined;
                    await uploadVideo.mutateAsync({ shotIdOrIndex, file, variant });
                    setCacheBuster(Date.now());
                    toast.success("Video uploaded successfully", {
                      description: `Shot ${shot.index}${shot.is_flfi2v && variant ? ` (${variant.charAt(0).toUpperCase() + variant.slice(1)})` : ""} video has been uploaded.`,
                    });
                  } catch (error) {
                    console.error("Failed to upload video:", error);
                    toast.error("Failed to upload video", {
                      description: "Please try again.",
                    });
                  } finally {
                    setIsVideoUploading(false);
                  }
                } else if (isImage) {
                  setIsUploading(true);
                  try {
                    // For FLFI2V shots, pass the current variant (THEN/NOW)
                    const variant = shot.is_flfi2v ? activeImageMode : undefined;
                    await uploadImage.mutateAsync({ shotIdOrIndex, file, variant });
                    setCacheBuster(Date.now());
                    toast.success("Image uploaded successfully", {
                      description: `Shot ${shot.index}${shot.is_flfi2v && variant ? ` (${variant.toUpperCase()})` : ""} image has been uploaded.`,
                    });
                  } catch (error) {
                    console.error("Failed to upload image:", error);
                    toast.error("Failed to upload image", {
                      description: "Please try again.",
                    });
                  } finally {
                    setIsUploading(false);
                  }
                } else {
                  toast.warning("Unsupported file type", {
                    description: "Please select an image or video file.",
                  });
                }
              }}
            />
            <input
              ref={musicFileInputRef}
              type="file"
              accept="audio/*,.mp3,.wav,.ogg,.m4a,.aac,.flac"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                uploadMusic.mutate({ shotIdOrIndex: shot.id || shot.index, file }, {
                  onSuccess: () => toast.success(`Music uploaded for Shot ${shot.index}`),
                  onError: (err: any) => toast.error("Failed to upload music", {
                    description: err?.response?.data?.detail || err?.message || "Unknown error",
                  }),
                });
                e.target.value = "";
              }}
            />

            {/* Generate / upload — only on the tab for that media. Motion shares
                the video pair: the motion prompt is what generates the clip. */}
            {activeTab === "image" && (
              <>
                <button
                  onClick={handleGenerateImage}
                  disabled={generateImage.isPending}
                  className="p-1 hover:bg-blue-50 text-blue-600 rounded disabled:opacity-50"
                  title="Generate image"
                >
                  <Image className="w-4 h-4" />
                </button>
                <button
                  onClick={() => fileInputRef.current?.click()}
                  disabled={isUploading || isVideoUploading}
                  className="p-1 hover:bg-indigo-50 text-indigo-600 rounded disabled:opacity-50"
                  title="Upload image from disk"
                >
                  {(isUploading || isVideoUploading) ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Upload className="w-4 h-4" />
                  )}
                </button>
              </>
            )}
            {(activeTab === "video" || activeTab === "motion") && (
              <>
                <button
                  onClick={handleGenerateVideo}
                  disabled={generateVideo.isPending}
                  className="p-1 hover:bg-purple-50 text-purple-600 rounded disabled:opacity-50"
                  title="Generate video"
                >
                  <Video className="w-4 h-4" />
                </button>
                <button
                  onClick={() => fileInputRef.current?.click()}
                  disabled={isUploading || isVideoUploading}
                  className="p-1 hover:bg-purple-50 text-purple-600 rounded disabled:opacity-50"
                  title="Upload video from disk"
                >
                  {(isUploading || isVideoUploading) ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Upload className="w-4 h-4" />
                  )}
                </button>
              </>
            )}
            {activeTab === "soundfx" && (
              <button
                onClick={async () => {
                  setShowRegenModal("soundfx");
                }}
                disabled={generateSoundFX.isPending || !(shot.is_flfi2v ? (shot.meeting_video_rendered || shot.departure_video_rendered || shot.video_rendered) : shot.video_rendered)}
                className="p-1 hover:bg-orange-50 text-orange-600 rounded disabled:opacity-50"
                title="Generate Sound FX"
              >
                <Volume2 className={cn("w-4 h-4", generateSoundFX.isPending && "animate-pulse")} />
              </button>
            )}
            {activeTab === "music" && (
              <>
                <button
                  onClick={() => setShowRegenModal("music")}
                  disabled={generateMusic.isPending}
                  className={cn("p-1 rounded disabled:opacity-50", shot.music_generated ? "text-fuchsia-600" : "text-fuchsia-500 hover:bg-fuchsia-50")}
                  title={shot.music_generated ? `Regenerate music${shot.music_path ? " (music ready)" : ""}` : "Generate Music"}
                >
                  <Music2 className={cn("w-4 h-4", generateMusic.isPending && "animate-pulse")} />
                </button>
                <button
                  onClick={() => musicFileInputRef.current?.click()}
                  disabled={uploadMusic.isPending}
                  className="p-1 hover:bg-fuchsia-50 text-fuchsia-500 rounded disabled:opacity-50"
                  title="Upload music file"
                >
                  <Upload className={cn("w-4 h-4", uploadMusic.isPending && "animate-pulse")} />
                </button>
                {shot.music_path && (
                  <button
                    onClick={() => {
                      deleteMusic.mutate({ shotIdOrIndex: shot.id || shot.index }, {
                        onSuccess: () => toast.success(`Music deleted for Shot ${shot.index}`),
                        onError: () => toast.error("Failed to delete music"),
                      });
                    }}
                    disabled={deleteMusic.isPending}
                    className="p-1 hover:bg-red-50 text-red-500 rounded disabled:opacity-50"
                    title="Delete music"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                )}
              </>
            )}

            {/* Actions on the current image / video */}
            {(viewMode === "image" || viewMode === "video") && (
              <>
                {hasMultipleVariations && (
                  <button
                    onClick={() => setShowGalleryModal(true)}
                    className="p-1 hover:bg-amber-50 text-amber-600 rounded relative"
                    title={`View ${viewMode} variations`}
                  >
                    <Layers className="w-4 h-4" />
                    <span className="absolute -top-1 -right-1 bg-amber-500 text-white text-[9px] font-bold rounded-full w-3.5 h-3.5 flex items-center justify-center">
                      {variationsCount}
                    </span>
                  </button>
                )}
                <button
                  onClick={() => {
                    const media = saveToLibraryMedia;
                    if (!media) {
                      toast.info(`No ${viewMode} to save yet`);
                      return;
                    }
                    setSaveLibOpen(true);
                  }}
                  className="p-1 hover:bg-emerald-50 text-emerald-600 rounded"
                  title={`Save active ${viewMode} to Asset Library`}
                >
                  <FolderInput className="w-4 h-4" />
                </button>
                {(viewMode === "image"
                  ? (shot.is_flfi2v ? (shot.then_image_generated || shot.now_image_generated || shot.image_generated) : shot.image_generated)
                  : (shot.is_flfi2v ? (shot.meeting_video_rendered || shot.departure_video_rendered || shot.video_rendered) : shot.video_rendered)
                ) && (
                    <button
                      onClick={async () => {
                        try {
                          // Use ID if available, otherwise index (string or number)
                          const shotIdOrIndex = shot.id || shot.index;
                          // For FLFI2V shots, pass the currently active image variant
                          const variant = shot.is_flfi2v 
                            ? (viewMode === "image" ? activeImageMode : activeVideoMode) 
                            : undefined;
                          await removeWatermark.mutateAsync({ 
                            shotIdOrIndex, 
                            variant,
                            type: viewMode === "image" ? "image" : "video"
                          });
                          // Refresh the cache buster to show the updated media
                          setCacheBuster(Date.now());
                          toast.success(`Watermark removal started for ${viewMode}`);
                        } catch (error: any) {
                          console.error("Failed to remove watermark:", error);
                          const errorMessage = error?.response?.data?.detail || error?.message || "Unknown error";
                          toast.error(`Failed to remove watermark: ${errorMessage}`);
                        }
                      }}
                      disabled={removeWatermark.isPending}
                      className="p-1 hover:bg-teal-50 text-teal-600 rounded disabled:opacity-50"
                      title={`Remove Gemini Watermark from ${viewMode}${shot.is_flfi2v ? ` (${(viewMode === "image" ? activeImageMode : activeVideoMode).toUpperCase()})` : ''}`}
                    >
                      <Wand2 className={cn("w-4 h-4", removeWatermark.isPending && "animate-pulse")} />
                    </button>
                )}
              </>
            )}
            <button
              onClick={handleRefresh}
              disabled={isRefreshing}
              className="p-1 hover:bg-green-50 text-green-600 rounded disabled:opacity-50"
              title="Refresh image from disk"
            >
              <RefreshCw
                className={cn("w-4 h-4", isRefreshing && "animate-spin")}
              />
            </button>

            <div className="w-px h-6 bg-border mx-1 my-auto"></div>

            <button
              onClick={() => setIsEditing(true)}
              className="p-1 hover:bg-muted rounded"
              title="Edit prompts"
            >
              <Edit3 className="w-4 h-4" />
            </button>
            <button
              onClick={() => setReferencesOpen(true)}
              className="p-1 hover:bg-sky-50 text-sky-600 rounded relative"
              title="References"
            >
              <Paperclip className="w-4 h-4" />
              {(shot.reference_asset_ids?.length ?? 0) > 0 && (
                <span className="absolute -top-1 -right-1 bg-sky-500 text-white text-[9px] font-bold rounded-full w-3.5 h-3.5 flex items-center justify-center">
                  {shot.reference_asset_ids!.length}
                </span>
              )}
            </button>

            <div className="w-px h-6 bg-border mx-1 my-auto"></div>

            {onInsertBefore && (
              <button
                onClick={onInsertBefore}
                className="p-1 hover:bg-muted rounded"
                title="Insert a new shot before this one"
              >
                <Plus className="w-4 h-4" />
              </button>
            )}
            {onDelete && (
              <button
                onClick={onDelete}
                className="p-1 hover:bg-red-50 text-red-600 rounded"
                title="Delete this shot entirely"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>

        <hr className="mb-1.5 border-border/80" />

        {/* Status & Metadata */}
        <div className="flex flex-wrap items-center justify-between gap-y-1.5 mb-3 text-xs">
          <div className="flex items-center gap-2">
            {/* Background reference chip — icon only, hover previews in the shot
                box, click opens fullscreen; full location in the tooltip */}
            {backgroundRefPath && (
              <span
                className="inline-flex items-center text-[10px] bg-sky-500/10 text-sky-600 px-1.5 py-1 rounded font-medium cursor-pointer hover:bg-sky-500/20"
                title={`Background reference — ${sceneRef?.location || sceneRef?.scene_name || 'scene'} (hover to preview, click to enlarge)`}
                onClick={(e) => {
                  e.stopPropagation();
                  setRefLightbox({
                    src: getMediaUrl(backgroundRefPath),
                    label: `Background reference — ${sceneRef?.location || sceneRef?.scene_name || 'scene'}`,
                  });
                }}
                {...previewHandlers(
                  getMediaUrl(backgroundRefPath),
                  `Background reference — ${sceneRef?.location || sceneRef?.scene_name || 'scene'}`
                )}
              >
                <Mountain className="w-3 h-3 shrink-0" />
              </span>
            )}
            {shotCharacters.length > 0 && shotCharacters.map((name) => {
              const charRef = charRefFor(name);
              const variantOverride = shot.character_variants?.[name];
              return (
                <span
                  key={name}
                  className={cn(
                    "inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded font-medium max-w-[160px]",
                    charRef
                      ? "bg-primary/10 text-primary cursor-pointer hover:bg-primary/20"
                      : "bg-muted text-muted-foreground cursor-default"
                  )}
                  title={variantOverride
                    ? `${name} — variant "${variantOverride}" (hover to preview, click to enlarge)`
                    : charRef ? `${name} — character reference (hover to preview, click to enlarge)` : 'Characters in this shot'}
                  {...(charRef
                    ? {
                        ...previewHandlers(getMediaUrl(charRef), `Character reference — ${name}`),
                        onClick: (e: React.MouseEvent) => {
                          e.stopPropagation();
                          setRefLightbox({ src: getMediaUrl(charRef), label: `Character reference — ${name}` });
                        },
                      }
                    : {})}
                >
                  <User className="w-3 h-3 shrink-0" />
                  <span className="truncate">{variantOverride ? `${name} · ${variantOverride}` : name}</span>
                </span>
              );
            })}
            {/* Prop chips — hover previews in the shot box, click opens fullscreen */}
            {shotProps.map((name) => {
              const propRef = propRefFor(name);
              return (
                <span
                  key={name}
                  className={cn(
                    "inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded font-medium max-w-[140px]",
                    propRef
                      ? "bg-amber-500/10 text-amber-600 dark:text-amber-400 cursor-pointer hover:bg-amber-500/20"
                      : "bg-muted text-muted-foreground cursor-default",
                  )}
                  title={propRef ? `${name} — prop reference (hover to preview, click to enlarge)` : 'Props in this shot'}
                  {...(propRef
                    ? {
                        ...previewHandlers(getMediaUrl(propRef), `Prop reference — ${name}`),
                        onClick: (e: React.MouseEvent) => {
                          e.stopPropagation();
                          setRefLightbox({ src: getMediaUrl(propRef), label: `Prop reference — ${name}` });
                        },
                      }
                    : {})}
                >
                  <Package className="w-3 h-3 shrink-0" />
                  <span className="truncate">{name}</span>
                </span>
              );
            })}
            {/* Attached asset references (library picks & manual attaches) that
                aren't already covered by the chips above — rendered in the style
                of their kind: character/prop refs like their chips, scene
                backgrounds icon-only, everything else with a paperclip */}
            {extraRefEntries.map((entry) => {
              const meta = friendlyRefMeta.get(entry.ref);
              const kind = meta?.kind;
              const label = meta?.label || entry.title;
              const url = entry.thumb_url || entry.url;
              const Icon =
                kind === "character" ? User :
                kind === "prop" ? Package :
                kind === "background" ? Mountain :
                Paperclip;
              const style =
                kind === "character" ? "bg-primary/10 text-primary hover:bg-primary/20" :
                kind === "prop" ? "bg-amber-500/10 text-amber-600 dark:text-amber-400 hover:bg-amber-500/20" :
                "bg-sky-500/10 text-sky-600 dark:text-sky-400 hover:bg-sky-500/20";
              return (
                <span
                  key={entry.ref}
                  className={cn(
                    "inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded font-medium max-w-[140px] cursor-pointer",
                    style
                  )}
                  title={`${label} — attached reference (hover to preview, click to enlarge)`}
                  {...previewHandlers(url, `Attached reference — ${label}`)}
                  onClick={(e: React.MouseEvent) => {
                    e.stopPropagation();
                    setRefLightbox({ src: url, label: `Attached reference — ${label}` });
                  }}
                >
                  <Icon className="w-3 h-3 shrink-0" />
                  {kind !== "background" && (
                    <span className="truncate">{meta?.name || entry.title}</span>
                  )}
                </span>
              );
            })}
            {/* FLFI2V Mode Toggle Buttons - Image or Video */}
            {shot.is_flfi2v && viewMode === "image" && (
              <div className="flex gap-1 bg-muted/50 p-0.5 rounded-md">
                <button
                  onClick={() => setActiveImageMode('then')}
                  className={cn(
                    "px-2 py-0.5 rounded text-[10px] font-semibold transition-all",
                    activeImageMode === 'then' ? "bg-purple-500 text-white" : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  THEN
                </button>
                <button
                  onClick={() => setActiveImageMode('now')}
                  className={cn(
                    "px-2 py-0.5 rounded text-[10px] font-semibold transition-all",
                    activeImageMode === 'now' ? "bg-pink-500 text-white" : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  NOW
                </button>
              </div>
            )}
            {shot.is_flfi2v && viewMode === "video" && (
              <div className="flex gap-1 bg-muted/50 p-0.5 rounded-md">
                <button
                  onClick={() => setActiveVideoMode('meeting')}
                  className={cn(
                    "px-2 py-0.5 rounded text-[10px] font-semibold transition-all",
                    activeVideoMode === 'meeting' ? "bg-purple-500 text-white" : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  Meeting
                </button>
                <button
                  onClick={() => setActiveVideoMode('departure')}
                  className={cn(
                    "px-2 py-0.5 rounded text-[10px] font-semibold transition-all",
                    activeVideoMode === 'departure' ? "bg-pink-500 text-white" : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  Departure
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Media Preview */}
        <div className="mb-3 relative group">
          <div className={cn(
            "bg-muted rounded overflow-hidden flex items-center justify-center relative",
            aspectRatio === "9:16" ? "aspect-[9/16]" : "aspect-video"
          )}>
            {isGenerating ? (
              <div className="absolute bottom-0 left-0 right-0 bg-black/80 backdrop-blur-sm p-2 flex flex-col gap-1 z-10 text-xs text-white rounded-b-lg border-t border-white/10">
                <div className="flex items-center justify-between font-medium">
                  <div className="flex items-center gap-1.5">
                    <div className="w-2 h-2 rounded-full bg-primary animate-pulse" />
                    <span>Generating</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span>{progress !== undefined && progress > 0 ? `${progress}%` : "Initializing..."}</span>
                    {onCancel && (
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          onCancel();
                        }}
                        className="p-1 hover:bg-white/10 rounded-full transition-colors text-red-500 hover:text-red-400"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                </div>
                <div className="w-full bg-white/10 h-1.5 rounded-full overflow-hidden">
                  <div
                    className="bg-primary h-full transition-all duration-300 ease-in-out"
                    style={{ width: `${progress !== undefined ? progress : 0}%` }}
                  />
                </div>
              </div>
            ) : isQueued ? (
              <div className="absolute bottom-0 left-0 right-0 bg-black/80 backdrop-blur-sm p-2 flex items-center justify-between z-10 text-xs text-white rounded-b-lg border-t border-white/10">
                <div className="flex items-center gap-1.5 font-medium">
                  <Clock className="w-3.5 h-3.5 text-yellow-500 animate-pulse" />
                  <span>Queued</span>
                </div>
                {onCancel && (
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      onCancel();
                    }}
                    className="p-1 hover:bg-white/10 rounded-full transition-colors text-red-500 hover:text-red-400"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            ) : null}
            {viewMode === "soundfx" ? (
              cachedSoundfxUrl ? (
                <AudioPreview src={cachedSoundfxUrl} label="Sound FX" icon={Volume2} loop />
              ) : (
                <span className="text-muted-foreground text-xs">
                  No sound FX generated
                </span>
              )
            ) : viewMode === "music" ? (
              cachedMusicUrl ? (
                <AudioPreview src={cachedMusicUrl} label="Shot music" icon={Music2} />
              ) : (
                <span className="text-muted-foreground text-xs">
                  No music generated
                </span>
              )
            ) : viewMode === "video" && cachedVideoUrl ? (
              <video
                key={shot.is_flfi2v ? activeVideoMode : shot.video_path}
                src={cachedVideoUrl}
                poster={cachedImageUrl}
                controls
                loop
                playsInline
                className="w-full h-full object-cover"
              />
            ) : cachedImageUrl ? (
              <img
                key={shot.is_flfi2v ? `${activeImageMode}-${activeVideoMode}` : shot.image_path}
                src={cachedImageUrl}
                alt={`Shot ${shot.index}`}
                className="w-full h-full object-cover cursor-pointer hover:opacity-90 transition-opacity"
                onClick={() => {
                  // Get the currently displayed image path based on FLFI2V mode
                  const currentImagePath = shot.is_flfi2v
                    ? (activeImageMode === 'then'
                      ? shot.then_image_path || shot.now_image_path || shot.image_path
                      : shot.now_image_path || shot.then_image_path || shot.image_path)
                    : shot.image_path;

                  const activeIdx = fsImages.indexOf(currentImagePath ?? "");
                  openFullscreen(activeIdx >= 0 ? activeIdx : 0);
                }}
                title="Click to view full screen"
              />
            ) : (
              <span className="text-muted-foreground text-xs">
                No media available
              </span>
            )}
            {/* Reference hover overlay — a chip is being hovered: show its
                reference image in place of the shot's own media. Click pins it
                fullscreen. */}
            {hoverPreview && (
              <div className="absolute inset-0 z-20 bg-black/90 flex items-center justify-center animate-in fade-in duration-100">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={hoverPreview.src}
                  alt={hoverPreview.label}
                  title="Click to enlarge"
                  className="max-w-full max-h-full object-contain cursor-zoom-in"
                  onClick={(e) => {
                    e.stopPropagation();
                    setRefLightbox(hoverPreview);
                  }}
                />
                <div className="absolute bottom-0 left-0 right-0 bg-black/70 text-white text-[10px] px-2 py-1 text-center truncate pointer-events-none">
                  {hoverPreview.label}
                </div>
              </div>
            )}
          </div>
        </div>


        {/* Image Prompt */}
        <TabsContent className="mt-0" value="image">
          <div className="p-2 bg-muted rounded">
            <div className="flex items-center justify-between mb-1">
              <div className="flex items-center gap-1.5">
                <div className="text-xs text-muted-foreground uppercase font-bold tracking-wider">
                  Image Prompt
                  {shot.is_flfi2v && (
                    <span className={cn(
                      "ml-2 text-[9px] px-1.5 py-0.5 rounded font-semibold",
                      activeImageMode === 'then' ? "bg-purple-500 text-white" : "bg-pink-500 text-white"
                    )}>
                      {activeImageMode === 'then' ? 'THEN' : 'NOW'}
                    </span>
                  )}
                </div>
                <button
                  onClick={() => setIsImagePromptExpanded(!isImagePromptExpanded)}
                  className="p-0.5 hover:bg-background rounded text-muted-foreground hover:text-foreground transition-colors"
                  title={isImagePromptExpanded ? "Collapse" : "Expand"}
                >
                  {isImagePromptExpanded ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
                </button>
              </div>
              <button
                onClick={() => {
                  const promptToCopy = shot.is_flfi2v
                    ? (activeImageMode === 'then' ? shot.then_image_prompt : shot.now_image_prompt) || shot.image_prompt
                    : shot.image_prompt;
                  navigator.clipboard.writeText(promptToCopy || "");
                  setCopiedField("image");
                  setTimeout(() => setCopiedField(null), 1500);
                }}
                className="p-0.5 hover:bg-background rounded text-muted-foreground hover:text-foreground transition-colors"
                title="Copy image prompt"
              >
                {copiedField === "image" ? (
                  <ClipboardCheck className="w-3.5 h-3.5 text-green-500" />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
              </button>
            </div>
            <div className={cn("text-sm whitespace-pre-wrap break-words", !isImagePromptExpanded && "line-clamp-2")}>
              {shot.is_flfi2v
                ? (activeImageMode === 'then' ? (shot.then_image_prompt || shot.image_prompt) : (shot.now_image_prompt || shot.image_prompt))
                : shot.image_prompt}
            </div>
          </div>
        </TabsContent>

        {/* Video Prompt (MiniMax H3) */}
        <TabsContent className="mt-0" value="video">
          <div className="p-2 bg-muted rounded">
            {shot.video_prompt ? (
              <>
                <div className="flex items-center justify-between mb-1">
                  <div className="flex items-center gap-1.5">
                    <div className="text-xs text-muted-foreground uppercase font-bold tracking-wider">
                      Video Prompt
                    </div>
                    <span className="text-[9px] px-1.5 py-0.5 rounded font-semibold bg-blue-500 text-white">
                      H3
                    </span>
                    {shot.prompt_type && (
                      <span className="text-[9px] px-1.5 py-0.5 rounded font-semibold bg-amber-500 text-white">
                        {shot.prompt_type === 'video' ? 'ACTIVE' : 'OVERRIDE: MOTION'}
                      </span>
                    )}
                    <button
                      onClick={() => setIsVideoPromptExpanded(!isVideoPromptExpanded)}
                      className="p-0.5 hover:bg-background rounded text-muted-foreground hover:text-foreground transition-colors"
                      title={isVideoPromptExpanded ? "Collapse" : "Expand"}
                    >
                      {isVideoPromptExpanded ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
                    </button>
                  </div>
                  <button
                    onClick={() => {
                      navigator.clipboard.writeText(shot.video_prompt || "");
                      setCopiedField("video");
                      setTimeout(() => setCopiedField(null), 1500);
                    }}
                    className="p-0.5 hover:bg-background rounded text-muted-foreground hover:text-foreground transition-colors"
                    title="Copy video prompt"
                  >
                    {copiedField === "video" ? (
                      <ClipboardCheck className="w-3.5 h-3.5 text-green-500" />
                    ) : (
                      <Copy className="w-3.5 h-3.5" />
                    )}
                  </button>
                </div>
                <div className={cn("text-xs font-mono whitespace-pre-wrap break-words", !isVideoPromptExpanded && "line-clamp-2")}>
                  {shot.video_prompt}
                </div>
              </>
            ) : (
              <div className="text-xs whitespace-pre-wrap break-words">
                <span className="text-muted-foreground italic text-[10px]">
                  No video prompt — the motion prompt is used
                </span>
              </div>
            )}
          </div>
          {/* The prompt's <d> speech, editable in place */}
          {shot.video_prompt && /<d>/i.test(shot.video_prompt) && (
            <ShotDialogueBox
              prompt={shot.video_prompt}
              characters={characters}
              sceneDialogue={scenes?.find((s) => s.scene_id === shot.scene_id)?.dialogue}
              shotCharacters={shotCharacters}
              onSave={async (videoPrompt) => {
                await updateShot.mutateAsync({ video_prompt: videoPrompt });
                toast.success("Dialogue saved", {
                  description: `Shot ${shot.index}: the dialogs were written back into the video prompt.`,
                });
              }}
            />
          )}
        </TabsContent>

        {/* Motion Prompt */}
        <TabsContent className="mt-0" value="motion">
          <div key={shot.is_flfi2v ? `motion-section-${activeVideoMode}` : 'motion-section'} className="p-2 bg-muted rounded">
            <div className="flex items-center justify-between mb-1">
              <div className="flex items-center gap-1.5">
                <div className="text-xs text-muted-foreground uppercase font-bold tracking-wider">
                  Motion Prompt
                  {shot.is_flfi2v && (
                    <span className={cn(
                      "ml-2 text-[9px] px-1.5 py-0.5 rounded font-semibold",
                      activeVideoMode === 'meeting' ? "bg-purple-500 text-white" : "bg-pink-500 text-white"
                    )}>
                      {activeVideoMode === 'meeting' ? 'MEETING' : 'DEPARTURE'}
                    </span>
                  )}
                </div>
                <button
                  onClick={() => setIsMotionPromptExpanded(!isMotionPromptExpanded)}
                  className="p-0.5 hover:bg-background rounded text-muted-foreground hover:text-foreground transition-colors"
                  title={isMotionPromptExpanded ? "Collapse" : "Expand"}
                >
                  {isMotionPromptExpanded ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
                </button>
              </div>
              <button
                onClick={() => {
                  const promptToCopy = shot.is_flfi2v
                    ? (activeVideoMode === 'meeting' ? shot.meeting_video_prompt : shot.departure_video_prompt) || shot.motion_prompt
                    : shot.motion_prompt;
                  navigator.clipboard.writeText(promptToCopy || "");
                  setCopiedField("motion");
                  setTimeout(() => setCopiedField(null), 1500);
                }}
                className="p-0.5 hover:bg-background rounded text-muted-foreground hover:text-foreground transition-colors"
                title="Copy motion prompt"
              >
                {copiedField === "motion" ? (
                  <ClipboardCheck className="w-3.5 h-3.5 text-green-500" />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
              </button>
            </div>
            <div key={shot.is_flfi2v ? `motion-${activeVideoMode}` : 'motion'} className={cn("text-sm whitespace-pre-wrap break-words", !isMotionPromptExpanded && "line-clamp-2")}>
              {shot.is_flfi2v
                ? (activeVideoMode === 'meeting' ? (shot.meeting_video_prompt || shot.motion_prompt) : (shot.departure_video_prompt || shot.motion_prompt))
                : shot.motion_prompt}
            </div>
          </div>
        </TabsContent>

        {/* Sound FX Prompt */}
        <TabsContent className="mt-0" value="soundfx">
          <div className="p-2 bg-muted rounded">
            <div className="flex items-center justify-between mb-1">
              <div className="text-xs text-muted-foreground uppercase font-bold tracking-wider">
                Sound FX Prompt
              </div>
              <button
                onClick={() => {
                  navigator.clipboard.writeText(shot.soundfx_prompt || shot.motion_prompt || "");
                  setCopiedField("soundfx");
                  setTimeout(() => setCopiedField(null), 1500);
                }}
                className="p-0.5 hover:bg-background rounded text-muted-foreground hover:text-foreground transition-colors"
                title="Copy sound FX prompt"
              >
                {copiedField === "soundfx" ? (
                  <ClipboardCheck className="w-3.5 h-3.5 text-green-500" />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
              </button>
            </div>
            <div className="text-xs whitespace-pre-wrap break-words">
              {shot.soundfx_prompt || (
                <span className="text-muted-foreground italic text-[10px]">
                  Using motion prompt default
                </span>
              )}
            </div>
          </div>
        </TabsContent>

        {/* Music Prompt */}
        <TabsContent className="mt-0" value="music">
          <div className="p-2 bg-muted rounded">
            <div className="flex items-center justify-between mb-1">
              <div className="flex items-center gap-1.5">
                <div className="text-xs text-muted-foreground uppercase font-bold tracking-wider">
                  Music Prompt
                </div>
                <button
                  onClick={() => setIsMusicPromptExpanded(!isMusicPromptExpanded)}
                  className="p-0.5 hover:bg-background rounded text-muted-foreground hover:text-foreground transition-colors"
                  title={isMusicPromptExpanded ? "Collapse" : "Expand"}
                >
                  {isMusicPromptExpanded ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
                </button>
              </div>
              <button
                onClick={() => {
                  navigator.clipboard.writeText(shot.music_prompt || "");
                  setCopiedField("music");
                  setTimeout(() => setCopiedField(null), 1500);
                }}
                className="p-0.5 hover:bg-background rounded text-muted-foreground hover:text-foreground transition-colors"
                title="Copy music prompt"
              >
                {copiedField === "music" ? (
                  <ClipboardCheck className="w-3.5 h-3.5 text-green-500" />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
              </button>
            </div>
            <div className={cn("text-sm whitespace-pre-wrap break-words", !isMusicPromptExpanded && "line-clamp-2")}>
              {shot.music_prompt || (
                <span className="text-muted-foreground italic text-[10px]">
                  No music prompt for this shot
                </span>
              )}
            </div>
          </div>
        </TabsContent>
      </Tabs>

      {/* Narration */}
      {shot.narration && (
        <div className="mt-2 text-sm italic text-muted-foreground">
          "{shot.narration}"
        </div>
      )}

      <GenerationDialog
        isOpen={showRegenModal !== null}
        onClose={() => setShowRegenModal(null)}
        type={showRegenModal || "image"}
        projectId={projectId}
        isFLFI2V={shot.is_flfi2v}
        isPending={
          generateImage.isPending ||
          generateVideo.isPending ||
          updateShot.isPending ||
          removeWatermark.isPending ||
          uploadImage.isPending ||
          uploadVideo.isPending ||
          generateSoundFX.isPending ||
          generateMusic.isPending
        }
        defaultPromptOverride={defaultPromptOverride}
        defaultSoundFXPrompt={shot.soundfx_prompt || shot.motion_prompt}
        defaultMusicPrompt={shot.music_prompt || ""}
        defaultSeed={
          showRegenModal === "image" ? shot.image_seed
            : showRegenModal === "video" ? shot.video_seed
            : showRegenModal === "soundfx" ? shot.soundfx_seed
            : showRegenModal === "music" ? shot.music_seed
            : null
        }
        onSubmit={(config) => {
          // Use ID if available, otherwise index (string or number)
          const shotIdOrIndex = shot.id || shot.index;
          const type = showRegenModal;
          setShowRegenModal(null);

          if (type === "image") {
            const imageVariant = shot.is_flfi2v ? activeImageMode : undefined;
            generateImage.mutate({
              shotIdOrIndex,
              force: config.force || false,
              imageMode: config.mode || "comfyui",
              imageWorkflow: config.workflow || "default",
              seed: config.seed === "" ? undefined : config.seed,
              promptOverride: config.promptOverride?.trim() || undefined,
              imageVariant,
              geminiMode: config.gemini_mode,
              geminiModel: config.gemini_model,
              geminiThinking: config.gemini_thinking,
              flowModel: config.flow_model,
            });
            toast.info("Image regeneration started", {
              description: `Shot ${shot.index}${shot.is_flfi2v && imageVariant ? ` (${imageVariant.toUpperCase()})` : ""} image is being generated.`,
            });
          } else if (type === "video") {
            const videoVariant = shot.is_flfi2v ? activeVideoMode : undefined;
            generateVideo.mutate({
              shotIdOrIndex,
              force: config.force || false,
              videoMode: config.mode || "comfyui",
              videoWorkflow: config.mode === "comfyui" ? config.workflow : undefined,
              videoVariant,
              appendImagePrompt: config.appendImagePrompt === "default" ? undefined : config.appendImagePrompt,
              generateSoundFX: config.generateSoundFX || false,
              noMusic: config.noMusic || false,
              draftLowResVideo: config.draftLowResVideo || false,
              promptOverride: config.promptOverride?.trim() || undefined,
              resolution: config.resolution,
              geminiMode: config.gemini_mode,
              geminiModel: config.gemini_model,
              geminiThinking: config.gemini_thinking,
              soundfxWorkflow: config.soundfxWorkflow,
              soundfxPrompt: config.soundfxPrompt,
              seed: config.seed === "" ? undefined : config.seed,
            });
            setActiveTab("video");
            toast.info("Video regeneration started", {
              description: `Shot ${shot.index}${shot.is_flfi2v && videoVariant ? ` (${videoVariant.charAt(0).toUpperCase() + videoVariant.slice(1)})` : ""} video is being generated.`,
            });
          } else if (type === "soundfx") {
            generateSoundFX.mutate({
              shotIdOrIndex,
              force: config.force || false,
              workflow: config.soundfxWorkflow,
              promptOverride: config.soundfxPrompt,
              seed: config.seed === "" ? undefined : config.seed,
            });
            toast.info("Sound FX generation started", {
              description: `Shot ${shot.index} sound FX is being generated.`,
            });
          } else if (type === "music") {
            generateMusic.mutate({
              shotIdOrIndex,
              force: config.force || false,
              mode: config.musicMode,
              workflow: config.musicWorkflow,
              promptOverride: config.musicPrompt,
              seed: config.seed === "" ? undefined : config.seed,
            });
            toast.info("Music generation started", {
              description: `Shot ${shot.index} music is being generated.`,
            });
          } else if (type === "watermark") {
            removeWatermark.mutate({
              shotIdOrIndex,
              variant: shot.is_flfi2v ? (viewMode === "image" ? activeImageMode : activeVideoMode) : undefined,
              type: viewMode === "video" ? "video" : "image",
            });
            toast.info("Watermark removal started", {
              description: `Shot ${shot.index} ${viewMode} is being processed for watermark removal.`,
            });
          }
          setCacheBuster(Date.now());
        }}
      />

      {/* Fullscreen Carousel Modal — navigates through all image_paths */}
      {fullscreenVariationIndex !== null && fsUrl && (
        <div
          className="fixed inset-0 bg-black/92 z-[70] flex items-center justify-center p-4"
          onClick={closeFullscreen}
        >
          {viewMode === "video" || viewMode === "soundfx" ? (
            <video
              src={fsUrl}
              autoPlay
              controls
              loop
              className="max-w-full max-h-full object-contain select-none"
              onClick={(e) => e.stopPropagation()}
            />
          ) : (
            <img
              src={fsUrl}
              alt={`Shot ${shot.index} — ${fullscreenVariationIndex + 1} / ${fsTotal}`}
              className="max-w-full max-h-full object-contain select-none"
              onClick={(e) => e.stopPropagation()}
            />
          )}

          {/* Counter badge */}
          {fsTotal > 1 && (
            <div className="absolute top-4 left-1/2 -translate-x-1/2 bg-black/60 text-white text-sm px-3 py-1 rounded-full backdrop-blur-sm">
              {fullscreenVariationIndex + 1} / {fsTotal}
            </div>
          )}

          {/* Close */}
          <button
            onClick={(e) => { e.stopPropagation(); closeFullscreen(); }}
            className="absolute top-4 right-4 text-white/70 hover:text-white p-2 transition-colors"
          >
            <X className="w-8 h-8" />
          </button>

          {/* Prev */}
          {fsTotal > 1 && (
            <button
              onClick={(e) => { e.stopPropagation(); fsPrev(); }}
              className="absolute left-4 top-1/2 -translate-y-1/2 bg-black/50 hover:bg-black/80 text-white p-3 rounded-full transition-colors"
              title="Previous (←)"
            >
              <ChevronLeft className="w-6 h-6" />
            </button>
          )}

          {/* Next */}
          {fsTotal > 1 && (
            <button
              onClick={(e) => { e.stopPropagation(); fsNext(); }}
              className="absolute right-4 top-1/2 -translate-y-1/2 bg-black/50 hover:bg-black/80 text-white p-3 rounded-full transition-colors"
              title="Next (→)"
            >
              <ChevronRight className="w-6 h-6" />
            </button>
          )}
        </div>
      )}

      {/* Media Gallery Modal */}
      {showGalleryModal && hasMultipleVariations && (() => {
        const paths = viewMode === "video"
          ? (shot.video_paths ?? [])
          : (shot.is_flfi2v
            ? (shot.image_paths ?? []).filter(p => activeImageMode === "then" ? p.includes("_then_") : !p.includes("_then_"))
            : (shot.image_paths ?? []));

        const activePath = viewMode === "video"
          ? shot.video_path
          : (shot.is_flfi2v
            ? (activeImageMode === "then" ? shot.then_image_path : shot.now_image_path)
            : shot.image_path);

        const mediaType = viewMode === "video" ? "Video" : "Image";

        // Use ID if available, otherwise index (string or number)
        const shotIdOrIndex = shot.id || shot.index;

        return (
          <div className="fixed inset-0 bg-black/60 z-[60] flex items-center justify-center p-4">
            <div className="bg-background rounded-xl shadow-2xl max-w-3xl w-full max-h-[80vh] flex flex-col relative">
              <div className="flex items-center justify-between p-4 border-b">
                <h2 className="text-lg font-semibold">
                  Shot {shot.index} — {mediaType} Variations ({paths.length})
                </h2>
                <button
                  onClick={() => setShowGalleryModal(false)}
                  className="text-muted-foreground hover:text-foreground p-1"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
              <div className="overflow-y-auto p-4">
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
                  {paths.map((path, idx) => {
                    const url = getMediaUrl(path);
                    const cachedUrl = bustCache(url);
                    const isActive = path === activePath;
                    return (
                      <div
                        key={idx}
                        className={cn(
                          "relative group rounded-lg overflow-hidden border-2 transition-all block",
                          isActive
                            ? "border-primary ring-2 ring-primary/30"
                            : "border-transparent hover:border-muted-foreground/30",
                        )}
                      >
                        <div className={cn(
                          "bg-muted flex items-center justify-center",
                          aspectRatio === "9:16" ? "aspect-[9/16]" : "aspect-video"
                        )}>
                          {viewMode === "video" ? (
                            <video
                              src={cachedUrl}
                              className="w-full h-full object-cover"
                              muted
                              loop
                              controls
                            />
                          ) : (
                            <img
                              src={cachedUrl}
                              alt={`Variation ${idx + 1}`}
                              className="w-full h-full object-cover"
                            />
                          )}
                        </div>

                        {/* Hover overlay */}
                        <div className="absolute inset-0 bg-black/0 group-hover:bg-black/50 transition-colors">
                          {/* Fullscreen button — top right */}
                          <button
                            onClick={() => openFullscreen(idx)}
                            className="absolute top-2 right-2 p-1.5 bg-black/60 text-white rounded-md opacity-0 group-hover:opacity-100 transition-opacity hover:bg-black/80"
                            title="View fullscreen"
                          >
                            <Maximize2 className="w-3.5 h-3.5" />
                          </button>

                          {/* Bottom bar: filename + select/active + delete */}
                          <div className="absolute bottom-0 left-0 right-0 p-2 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-between gap-1">
                            {/* Delete button — always visible on hover */}
                            <button
                              onClick={async () => {
                                if (!confirm(`Delete this variation? This cannot be undone.`)) return;
                                try {
                                  let remaining = 0;
                                  if (viewMode === "video") {
                                    const result = await deleteVariationVideo.mutateAsync({
                                      shotIdOrIndex,
                                      videoPath: path,
                                    });
                                    remaining = result.remaining;
                                  } else {
                                    const result = await deleteVariation.mutateAsync({
                                      shotIdOrIndex,
                                      imagePath: path,
                                    });
                                    remaining = result.remaining;
                                  }

                                  setCacheBuster(Date.now());
                                  // Close gallery if no variations remain
                                  if (remaining === 0) setShowGalleryModal(false);
                                } catch (error) {
                                  console.error("Failed to delete variation:", error);
                                  toast.error("Failed to delete variation. Please try again.");
                                }
                              }}
                              disabled={viewMode === "video" ? deleteVariationVideo.isPending : deleteVariation.isPending}
                              className="p-1.5 bg-red-600/80 text-white rounded-md hover:bg-red-600 disabled:opacity-50 flex-shrink-0"
                              title="Delete this variation"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>

                            {/* Select / Active badge */}
                            {isActive ? (
                              <span className="text-xs bg-primary text-primary-foreground px-2 py-0.5 rounded-full font-medium flex items-center gap-1 ml-auto">
                                <Check className="w-3 h-3" /> Active
                              </span>
                            ) : (
                              <button
                                onClick={async () => {
                                  try {
                                    if (viewMode === "video") {
                                      await selectVideo.mutateAsync({
                                        shotIdOrIndex,
                                        videoPath: path,
                                        variant: shot.is_flfi2v ? activeVideoMode : undefined,
                                      });
                                    } else {
                                      await selectImage.mutateAsync({
                                        shotIdOrIndex,
                                        imagePath: path,
                                        variant: shot.is_flfi2v ? activeImageMode : undefined,
                                      });
                                    }
                                    setCacheBuster(Date.now());
                                    setShowGalleryModal(false);
                                  } catch (error) {
                                    console.error("Failed to select variation:", error);
                                    toast.error("Failed to select variation. Please try again.");
                                  }
                                }}
                                disabled={viewMode === "video" ? selectVideo.isPending : selectImage.isPending}
                                className="text-xs bg-white text-black px-2 py-0.5 rounded-full font-medium hover:bg-white/90 disabled:opacity-50 ml-auto"
                              >
                                Select
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          </div>
        );
      })()}
      {referencesOpen && (
      <ShotReferencesDialog
        projectId={projectId}
        shot={shot}
        open={referencesOpen}
        onClose={() => setReferencesOpen(false)}
        characters={characters}
        scenes={scenes}
        props={storyProps}
      />
      )}
      {saveLibOpen && saveToLibraryMedia && (
        <SaveToLibraryDialog
          projectId={projectId}
          mediaRef={saveToLibraryMedia.ref}
          kind={saveToLibraryMedia.kind}
          defaultTitle={saveToLibraryMedia.title}
          open={saveLibOpen}
          onClose={() => setSaveLibOpen(false)}
        />
      )}
      <ImageLightbox
        src={refLightbox?.src || null}
        alt={refLightbox?.label || ''}
        onClose={() => setRefLightbox(null)}
      />
    </div>
  );
}
