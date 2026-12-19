import React, { useState, useEffect, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { loadGenPref, saveGenPref } from "@/lib/generationPrefs";
import {
  TEMPLATE_FIELD_RE,
  fieldKeyRe,
  normalizeFieldBody,
} from "@/lib/templateFields";
import { X, RotateCw } from "lucide-react";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { SeedInput } from "@/components/ui/seed-input";
import { StepsInput } from "@/components/ui/steps-input";
import { useStepsField, useWorkflowSteps } from "@/hooks/useWorkflowSteps";
import { useConfig } from "@/hooks/useDirectors";
import { api } from "@/services/api";
import {
  GEMINI_MODELS,
  GEMINI_THINKING,
  DEFAULT_GEMINI_MODEL,
  DEFAULT_GEMINI_THINKING,
  decodeLegacyGeminiMode,
} from "@/lib/geminiModes";
import {
  ImageGenerationOptions,
  imageOptionsToRequest,
  useImageGenerationOptions,
} from "./ImageGenerationOptions";

export type GenerationType = "image" | "video" | "soundfx" | "music";

export interface GenerationConfig {
  force?: boolean;
  mode?: string;
  workflow?: string;
  seed?: number | "";
  promptOverride?: string;
  appendImagePrompt?: string; // e.g. "default", "none", "start", "end"
  generateSoundFX?: boolean;
  draftLowResVideo?: boolean;
  resolution?: string;
  gemini_mode?: string;
  gemini_model?: string;
  gemini_thinking?: string;
  /** Flow image model picker value (mode === "flow" image generations). */
  flow_model?: string;
  soundfxWorkflow?: string;
  soundfxPrompt?: string;
  musicMode?: string;
  musicWorkflow?: string;
  musicPrompt?: string;
  noMusic?: boolean;
  /** System sheet template name (templates/ folder) for this sheet. */
  template?: string;
  /** User-filled template placeholder values (e.g. the chosen Style). */
  templateValues?: Record<string, string>;
}

interface GenerationDialogProps {
  isOpen: boolean;
  onClose: () => void;
  type: GenerationType;
  projectId: string; // for caching local storage video mode if desired
  isPending?: boolean;
  onSubmit: (config: GenerationConfig) => void;
  title?: string;
  defaultPromptOverride?: string;
  defaultSoundFXPrompt?: string;
  defaultMusicPrompt?: string;
  /** The item's stored sticky seed (image/video/soundfx/music). Empty = auto. */
  defaultSeed?: number | null;
  hidePrompt?: boolean;
  isFLFI2V?: boolean;
  isThenImage?: boolean;
  defaultUseOverride?: boolean;
  /**
   * Show the Sheet Template picker (system templates from the committed
   * templates/ folder) for image generations — replaces the old Reference
   * Style picker on the character/prop sheet and scene background flows.
   * The selected template renders the prompt server-side ({name}/{description}
   * auto-fill from the context; {Style:...} and other {fields} are fillable
   * right here).
   */
  sheetTemplateKind?: "character" | "prop" | "background";
  /** Values auto-filling template placeholders from the sheet's context. */
  templateContext?: Record<string, string>;
  /** Extra controls rendered inside the dialog body (image type) — e.g. the
   *  batch flow's per-kind template selects. */
  extraImageContent?: React.ReactNode;
}

export function GenerationDialog({
  isOpen,
  onClose,
  type,
  projectId,
  isPending = false,
  onSubmit,
  title,
  defaultPromptOverride = "",
  defaultSoundFXPrompt = "",
  defaultMusicPrompt = "",
  defaultSeed = null,
  hidePrompt = false,
  isFLFI2V = false,
  isThenImage = false,
  defaultUseOverride = false,
  sheetTemplateKind,
  templateContext,
  extraImageContent,
}: GenerationDialogProps) {
  const { data: globalConfig } = useConfig();
  // Image mode/workflow/seed/Gemini picker state — shared with the asset
  // library generate dialog via ImageGenerationOptions. The shot's sticky
  // image seed pre-fills the seed stepper.
  const imgOpts = useImageGenerationOptions(projectId, isOpen && type === "image", defaultSeed);

  // Sheet template (system templates from the committed templates/ folder) —
  // replaces the old Reference Style picker. Selected by name; its {fields}
  // render as inputs and the server renders the final prompt.
  const templateKey = sheetTemplateKind ? `sheet_template_${sheetTemplateKind}_${projectId}` : "";
  // Per-template field values (dropdown picks etc.) are remembered too, so
  // reopening the dialog keeps the user's last settings. Keyed by template
  // name — switching templates restores whichever one was used last.
  const templateValuesKey = sheetTemplateKind
    ? `sheet_template_values_${sheetTemplateKind}_${projectId}`
    : "";
  const showTemplates = isOpen && type === "image" && !!sheetTemplateKind;
  const [templateName, setTemplateName] = useState("none");
  const [templateContent, setTemplateContent] = useState("");
  const [templateValues, setTemplateValues] = useState<Record<string, string>>({});

  const loadSavedTemplateValues = (): Record<string, Record<string, string>> => {
    try {
      const raw = localStorage.getItem(templateValuesKey);
      return raw ? JSON.parse(raw) : {};
    } catch {
      return {}; // persistence is best-effort
    }
  };

  const saveTemplateValues = (name: string, values: Record<string, string>) => {
    if (name === "none") return;
    try {
      const all = loadSavedTemplateValues();
      all[name] = values;
      localStorage.setItem(templateValuesKey, JSON.stringify(all));
    } catch {
      // persistence is best-effort
    }
  };
  const { data: templateOptions = [] } = useQuery({
    queryKey: ["sheet-templates", sheetTemplateKind],
    queryFn: () => api.getSheetTemplates(sheetTemplateKind!).catch(() => []),
    staleTime: 5 * 60 * 1000,
    enabled: showTemplates,
  });
  const { data: templateData } = useQuery({
    queryKey: ["sheet-template", sheetTemplateKind, templateName],
    queryFn: () => api.getSheetTemplate(sheetTemplateKind!, templateName),
    enabled: showTemplates && !!templateName && templateName !== "none",
  });
  useEffect(() => {
    setTemplateContent(templateData?.content || "");
    // Pre-fill fields from the sheet's context ({name}, {description}, ...);
    // dropdown fields default to their FIRST option's value (what the closed
    // dropdown displays) so the default is what actually gets submitted.
    // The user's last-picked value for this template then wins — dropdown
    // picks only survive if the option still exists in the template.
    const defaults: Record<string, string> = {};
    const dropdownOptions: Record<string, string[]> = {};
    for (const [, rawBody] of templateData?.content?.matchAll(TEMPLATE_FIELD_RE) || []) {
      const body = normalizeFieldBody(rawBody);
      const c0 = body.indexOf(":");
      const key = (c0 === -1 ? body : body.slice(0, c0)).trim();
      if (key in defaults) continue;
      let value = templateContext?.[key] || "";
      if (c0 !== -1) {
        const optionValues: string[] = [];
        let first = "";
        for (const opt of body.slice(c0 + 1).split("|")) {
          const o = opt.trim();
          if (!o) continue;
          const cc = o.indexOf(":");
          const v = cc === -1 ? o : o.slice(cc + 1).trim();
          if (!first) first = v;
          optionValues.push(v);
        }
        value = first;
        dropdownOptions[key] = optionValues;
      }
      defaults[key] = value;
    }
    const saved = loadSavedTemplateValues()[templateName];
    if (saved) {
      for (const [key, val] of Object.entries(saved)) {
        if (!(key in defaults)) continue; // field no longer in the template
        if (templateContext && key in templateContext) continue; // follows the sheet, not the user
        if (dropdownOptions[key] && val !== "" && !dropdownOptions[key].includes(val)) continue; // option removed
        defaults[key] = val;
      }
    }
    setTemplateValues(defaults);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [templateData?.content]);

  // Update one template field value and remember it for the current template,
  // so the pick survives closing and reopening the dialog.
  const updateTemplateValue = (key: string, value: string) => {
    const next = { ...templateValues, [key]: value };
    setTemplateValues(next);
    saveTemplateValues(templateName, next);
  };

  const templateFieldList = useMemo(() => {
    const seen = new Set<string>();
    const fields: Array<{ key: string; options?: Array<{ value: string; label: string }> }> = [];
    for (const [, rawBody] of templateContent.matchAll(TEMPLATE_FIELD_RE)) {
      // Whitespace inside a token is formatting — folded away so multi-line
      // tokens parse like the single-line form.
      const body = normalizeFieldBody(rawBody);
      // Split the field name from its options at the FIRST colon only —
      // option values may themselves contain colons.
      const c0 = body.indexOf(":");
      const key = (c0 === -1 ? body : body.slice(0, c0)).trim();
      const rawOpts = c0 === -1 ? "" : body.slice(c0 + 1);
      if (seen.has(key)) continue;
      seen.add(key);
      // Dropdown options are "Name:Value" pairs — the name renders in the
      // dropdown, the value fills the prompt. Plain options are their own
      // value (backward compatible).
      const options = rawOpts
        ? rawOpts
            .split("|")
            .map((o) => o.trim())
            .filter(Boolean)
            .map((opt) => {
              const c = opt.indexOf(":");
              if (c === -1) return { value: opt, label: opt };
              return { label: opt.slice(0, c).trim(), value: opt.slice(c + 1).trim() };
            })
        : undefined;
      fields.push({ key, options });
    }
    return fields;
  }, [templateContent]);

  // The template with every placeholder filled — the prompt that will be
  // generated as-is (used to pre-fill the optional prompt override box).
  // fieldKeyRe replaces the whole token (dropdown options included) and
  // tolerates the template's own whitespace, so multi-line tokens fill
  // like the single-line form.
  const renderedTemplate = useMemo(() => {
    if (templateName === "none" || !templateContent) return "";
    let out = templateContent;
    for (const { key, options } of templateFieldList) {
      const value = templateValues[key] || options?.[0]?.value || "";
      out = out.replace(fieldKeyRe(key), () => value);
    }
    return out;
  }, [templateName, templateContent, templateFieldList, templateValues]);

  // Prompt override is opt-in on template flows: off = the template (or the
  // built-in) renders as-is; on = the rendered prompt lands in the textarea
  // for the user to tweak before submitting.
  const [promptOverrideOn, setPromptOverrideOn] = useState(false);
  useEffect(() => {
    if (isOpen) setPromptOverrideOn(false);
  }, [isOpen]);
  useEffect(() => {
    if (type !== "image" || !sheetTemplateKind || !promptOverrideOn) return;
    setPromptOverride(renderedTemplate || defaultPromptOverride || "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [promptOverrideOn, renderedTemplate]);

  // Common State
  const [force, setForce] = useState(false);
  const [mode, setMode] = useState("comfyui"); // video generation mode
  const [workflow, setWorkflow] = useState<string>("default"); // video workflow
  const [soundfxWorkflow, setSoundfxWorkflow] = useState<string>("mmaudio");
  const [geminiModel, setGeminiModel] = useState(DEFAULT_GEMINI_MODEL);
  const [geminiThinking, setGeminiThinking] = useState(DEFAULT_GEMINI_THINKING);

  // Sticky generation seed (video/soundfx/music; image uses imgOpts.seed)
  const [seed, setSeed] = useState<number | "">("");

  // Per-workflow Steps overrides (saved server-side in workflow_steps.json)
  const { data: stepsMap } = useWorkflowSteps();
  const videoSteps = useStepsField(stepsMap, "video", globalConfig);
  const musicSteps = useStepsField(stepsMap, "music", globalConfig);
  const soundfxSteps = useStepsField(stepsMap, "soundfx", globalConfig);

  const [promptOverride, setPromptOverride] = useState(defaultPromptOverride);
  const [soundfxPrompt, setSoundfxPrompt] = useState(defaultSoundFXPrompt);

  // Music generation state
  const [musicMode, setMusicMode] = useState("comfyui");
  const [musicWorkflow, setMusicWorkflow] = useState<string>("default");
  const [musicPrompt, setMusicPrompt] = useState(defaultMusicPrompt);

  const [appendImagePrompt, setAppendImagePrompt] = useState("default");
  const [generateSoundFX, setGenerateSoundFX] = useState(false);
  const [draftLowResVideo, setDraftLowResVideo] = useState(false);
  const [noMusic, setNoMusic] = useState(false);
  const [resolution, setResolution] = useState("720p");
  
  // Override toggle and custom prompt
  const [useOverride, setUseOverride] = useState(defaultUseOverride);
  const DEFAULT_VIDEO_PROMPT = "(cinematic quality, consistent style), slowly departing the scene from the character's appearance, transitioning towards the next scene. focus on the departure motion and environment shift.";
  const DEFAULT_THEN_PROMPT = "Remove only the person standing on the right side of this reference image. No change in background set or environment, no side angle, no profile view, no tilt. Make the left person looking directly into camera in center of the frame with happy, cheerful smiling expressions. Do NOT remove or change any background crew members, equipment, or props. ";

  // Reset or initialize state
  useEffect(() => {
    if (isOpen) {
      setGenerateSoundFX(false);
      setDraftLowResVideo(false);
      setNoMusic(false);
      setUseOverride(defaultUseOverride);
      setPromptOverride(defaultUseOverride && isThenImage ? DEFAULT_THEN_PROMPT : (defaultPromptOverride || ""));
      setSoundfxPrompt(defaultSoundFXPrompt || "");
      setMusicPrompt(defaultMusicPrompt || "");
      // Pre-fill the item's sticky seed (null = auto)
      setSeed(typeof defaultSeed === "number" ? defaultSeed : "");

      if (type === "image" && sheetTemplateKind) {
        let saved = "none";
        try {
          saved = localStorage.getItem(templateKey) || "none";
        } catch {
          // localStorage unavailable — fall back to the default
        }
        setTemplateName(saved);
      }

      if (type === "music") {
        const savedMusicMode =
          loadGenPref("music_mode", projectId) ||
          globalConfig?.music_generation_mode ||
          "comfyui";
        setMusicMode(savedMusicMode);

        const savedMusicWf = loadGenPref("music_workflow", projectId);
        if (savedMusicWf && (!globalConfig?.available_music_workflows || globalConfig.available_music_workflows.includes(savedMusicWf))) {
          setMusicWorkflow(savedMusicWf);
        } else if (globalConfig?.available_music_workflows?.length) {
          setMusicWorkflow(globalConfig.available_music_workflows[0]);
        } else {
          setMusicWorkflow("default");
        }
      } else if (type === "soundfx") {
        const savedSoundfxWf = loadGenPref("soundfx_workflow", projectId) || globalConfig?.soundfx_workflow;
        if (savedSoundfxWf && (!globalConfig?.available_soundfx_workflows || globalConfig.available_soundfx_workflows.includes(savedSoundfxWf))) {
          setSoundfxWorkflow(savedSoundfxWf);
        } else if (globalConfig?.available_soundfx_workflows?.length) {
          setSoundfxWorkflow(globalConfig.available_soundfx_workflows[0]);
        } else {
          setSoundfxWorkflow("mmaudio");
        }
      } else if (type === "video") {
        const savedVideoMode =
          loadGenPref("video_mode", projectId) ||
          globalConfig?.video_generation_mode ||
          "comfyui";
        setMode(savedVideoMode);

        const savedVideoWf = loadGenPref("video_workflow", projectId) || globalConfig?.video_workflow;
        if (savedVideoWf && (!globalConfig?.available_video_workflows || globalConfig.available_video_workflows.includes(savedVideoWf))) {
          setWorkflow(savedVideoWf);
        } else if (globalConfig?.available_video_workflows?.length) {
          setWorkflow(globalConfig.available_video_workflows[0]);
        } else {
          setWorkflow("wan22");
        }

        const savedSoundfxWf = loadGenPref("soundfx_workflow", projectId) || globalConfig?.soundfx_workflow;
        if (savedSoundfxWf && (!globalConfig?.available_soundfx_workflows || globalConfig.available_soundfx_workflows.includes(savedSoundfxWf))) {
          setSoundfxWorkflow(savedSoundfxWf);
        } else if (globalConfig?.available_soundfx_workflows?.length) {
          setSoundfxWorkflow(globalConfig.available_soundfx_workflows[0]);
        } else {
          setSoundfxWorkflow("mmaudio");
        }

        const savedAppend = loadGenPref("video_append", projectId);
        if (savedAppend) setAppendImagePrompt(savedAppend);

        const savedSoundFX = loadGenPref("video_soundfx", projectId);
        if (savedSoundFX) setGenerateSoundFX(savedSoundFX === "true");

        const savedDraft = loadGenPref("video_draft", projectId);
        if (savedDraft) setDraftLowResVideo(savedDraft === "true");

        const savedNoMusic = loadGenPref("video_no_music", projectId);
        setNoMusic(savedNoMusic === "true");

        const savedRes = loadGenPref("video_resolution", projectId);
        if (savedRes) setResolution(savedRes);

        const legacyPair = decodeLegacyGeminiMode(localStorage.getItem(`gemini_mode_${projectId}`));
        setGeminiModel(
          loadGenPref("gemini_model", projectId) ||
          legacyPair.model ||
          globalConfig?.geminiweb_model ||
          DEFAULT_GEMINI_MODEL
        );
        setGeminiThinking(
          loadGenPref("gemini_thinking", projectId) ||
          legacyPair.thinking ||
          globalConfig?.geminiweb_thinking ||
          DEFAULT_GEMINI_THINKING
        );
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, type, projectId, globalConfig, defaultSeed]);

  // Steps fields follow the selected workflow (and refresh once the steps map loads)
  useEffect(() => {
    if (!isOpen) return;
    if (type === "video") {
      videoSteps.sync(mode === "comfyui" ? workflow : null);
      soundfxSteps.sync(soundfxWorkflow);
    } else if (type === "music") {
      musicSteps.sync(musicMode === "comfyui" ? musicWorkflow : null);
    } else if (type === "soundfx") {
      soundfxSteps.sync(soundfxWorkflow);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, type, mode, workflow, musicMode, musicWorkflow, soundfxWorkflow, stepsMap, videoSteps.sync, musicSteps.sync, soundfxSteps.sync]);

  if (!isOpen) return null;

  const handleSubmit = async () => {
    // Image options come from the shared ImageGenerationOptions state; video
    // keeps its own mode/workflow/Gemini picker state below.
    const imageReq = type === "image" ? imageOptionsToRequest(imgOpts.value) : null;
    const isGeminiweb = type === "image"
      ? imgOpts.value.mode === "geminiweb"
      : mode === "geminiweb";
    const geminiModelValue = type === "image" ? imgOpts.value.geminiModel : geminiModel;
    const geminiThinkingValue = type === "image" ? imgOpts.value.geminiThinking : geminiThinking;
    // An UN-edited override is the sheet's own prompt echoed back — suppress
    // it so a selected system template can render (prompt_override would
    // otherwise always win over the template in the processor).
    const overrideEdited = promptOverride.trim() !== "" && promptOverride !== defaultPromptOverride;
    const usingTemplate = !!sheetTemplateKind && templateName !== "none";
    const filledValues = usingTemplate
      ? Object.fromEntries(
          templateFieldList
            .map(({ key }) => {
              const v = templateValues[key] ?? templateContext?.[key] ?? "";
              // "None" selections submit an empty value — the server strips
              // the placeholder from the rendered prompt.
              return [key, v === "__none__" ? "" : v];
            })
        )
      : undefined;

    // Per-type comfyui seed (empty string = auto/sticky server-side)
    const resolvedSeed = type === "image"
      ? imageReq?.seed
      : type === "video"
        ? (mode === "comfyui" && seed !== "" ? seed : undefined)
        : type === "music"
          ? (musicMode === "comfyui" && seed !== "" ? seed : undefined)
          : (seed !== "" ? seed : undefined); // soundfx is always comfyui

    // Persist pending Steps edits before the backend picks the workflow up
    await Promise.all([videoSteps.flush(), musicSteps.flush(), soundfxSteps.flush(), imgOpts.steps.flush()]);

    onSubmit({
      force,
      mode: type === "image" ? imageReq!.mode : mode,
      workflow: type === "image" ? imageReq!.workflow : workflow,
      seed: resolvedSeed,
      promptOverride: type === "image"
        ? (sheetTemplateKind
            ? (promptOverrideOn && promptOverride.trim() ? promptOverride : undefined)
            : ((overrideEdited || useOverride) ? (promptOverride || undefined) : undefined))
        : (useOverride ? (promptOverride || undefined) : undefined),
      appendImagePrompt: type === "video" ? appendImagePrompt : undefined,
      generateSoundFX: type === "video" ? generateSoundFX : undefined,
      noMusic: type === "video" ? noMusic : undefined,
      draftLowResVideo: type === "video" ? draftLowResVideo : undefined,
      resolution: type === "video" ? resolution : undefined,
      gemini_mode: isGeminiweb ? `${geminiModelValue}|${geminiThinkingValue}` : undefined,
      gemini_model: isGeminiweb ? geminiModelValue : undefined,
      gemini_thinking: isGeminiweb ? geminiThinkingValue : undefined,
      flow_model: type === "image" ? imageReq?.flow_model : undefined,
      soundfxWorkflow: (type === "soundfx" || generateSoundFX) ? soundfxWorkflow : undefined,
      soundfxPrompt: (type === "soundfx" || generateSoundFX) ? (soundfxPrompt || undefined) : undefined,
      musicMode: type === "music" ? musicMode : undefined,
      musicWorkflow: type === "music" && musicMode === "comfyui" ? musicWorkflow : undefined,
      musicPrompt: type === "music" ? (musicPrompt || undefined) : undefined,
      template: usingTemplate ? templateName : undefined,
      templateValues: usingTemplate ? filledValues : undefined,
    });
  };

  return (
    <div className="fixed inset-0 bg-black/50 z-[60] flex items-center justify-center p-4">
      <div className="bg-background rounded-lg shadow-xl max-w-sm w-full p-6 relative">
        <button
          onClick={onClose}
          className="absolute top-4 right-4 text-muted-foreground hover:text-foreground"
        >
          <X className="w-5 h-5" />
        </button>

        <h2 className="text-lg font-semibold mb-4">
          {title || `Generate ${type === "image" ? "Image" : type === "video" ? "Video" : type === "music" ? "Music" : "Sound FX"}`}
        </h2>

        <div className="space-y-4">
          <div className="flex items-center gap-2">
            <input
              type="checkbox"
              id="regen-force"
              checked={force}
              onChange={(e) => setForce(e.target.checked)}
              className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer accent-primary"
            />
            <label htmlFor="regen-force" className="text-sm">
              Force generation (ignore cache)
            </label>
          </div>

          {type === "image" && (
            <>
              <ImageGenerationOptions
                value={imgOpts.value}
                onSelectMode={imgOpts.selectMode}
                onSelectWorkflow={imgOpts.selectWorkflow}
                onSeedChange={imgOpts.changeSeed}
                onSelectGeminiModel={imgOpts.selectGeminiModel}
                onSelectGeminiThinking={imgOpts.selectGeminiThinking}
                onSelectFlowModel={imgOpts.selectFlowModel}
                steps={imgOpts.steps}
              />

              {extraImageContent}

              {showTemplates && (
                <div className="space-y-2">
                  <label className="block text-xs font-medium text-muted-foreground">
                    Sheet Template
                  </label>
                  <Select
                    value={templateName}
                    onValueChange={(val) => {
                      setTemplateName(val);
                      try {
                        localStorage.setItem(templateKey, val);
                      } catch {
                        // persistence is best-effort
                      }
                    }}
                  >
                    <SelectTrigger className="w-full h-8 text-xs">
                      <SelectValue placeholder="Built-in (project default)" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">Built-in (project default)</SelectItem>
                      {templateOptions.map((t) => (
                        <SelectItem key={t.name} value={t.name}>
                          {t.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  {templateName !== "none" && templateFieldList.length > 0 && (
                    <div className="space-y-1.5 pt-1">
                      {templateFieldList.map(({ key, options }) => (
                        <div key={key} className="flex items-center gap-2">
                          <span className="text-[10px] text-muted-foreground w-20 shrink-0 truncate" title={key}>
                            {key}
                          </span>
                          {options ? (
                            <Select
                              value={templateValues[key] || "__none__"}
                              onValueChange={(val) => updateTemplateValue(key, val === "__none__" ? "" : val)}
                            >
                              <SelectTrigger className="w-full h-7 text-xs">
                                <SelectValue />
                              </SelectTrigger>
                              <SelectContent>
                                <SelectItem value="__none__">None (no style)</SelectItem>
                                {options.map(({ value, label }) => (
                                  <SelectItem key={value} value={value}>
                                    {label}
                                  </SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                          ) : (
                            <input
                              className="w-full h-7 text-xs px-2 border border-border rounded-md bg-transparent"
                              value={templateValues[key] || templateContext?.[key] || ""}
                              onChange={(e) => updateTemplateValue(key, e.target.value)}
                            />
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                  {templateName !== "none" && templateContent && (
                    <details className="text-[10px] text-muted-foreground">
                      <summary className="cursor-pointer">Rendered prompt preview</summary>
                      <p className="mt-1 whitespace-pre-wrap border border-border rounded-md p-2 max-h-32 overflow-y-auto">
                        {templateContent.replace(TEMPLATE_FIELD_RE, (_, rawBody) => {
                          const key = normalizeFieldBody(rawBody).split(":")[0].trim();
                          return templateValues[key] || templateContext?.[key] || `{${key}}`;
                        })}
                      </p>
                    </details>
                  )}
                  <p className="text-[10px] text-muted-foreground italic">
                    Replaces the built-in sheet prompt. Edit templates on the Assets page (System Templates).
                  </p>
                </div>
              )}

              {/* Prompt Override — visible for ALL image modes */}
              {!hidePrompt && (
                <div className="space-y-4 pt-4 border-t">
                  {/* Then Prompt Override — ONLY for THEN image of FLFI2V projects */}
                  {isFLFI2V && isThenImage && (
                    <div className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        id="regen-override-then"
                        checked={useOverride}
                        onChange={(e) => {
                          const checked = e.target.checked;
                          setUseOverride(checked);
                          if (checked && (!promptOverride || promptOverride === defaultPromptOverride)) {
                            setPromptOverride(DEFAULT_THEN_PROMPT);
                          } else if (!checked) {
                            setPromptOverride(defaultPromptOverride || "");
                          }
                        }}
                        className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer accent-primary"
                      />
                      <label htmlFor="regen-override-then" className="text-sm font-semibold">
                        Then Prompt Override
                      </label>
                    </div>
                  )}

                  {(!isFLFI2V || !isThenImage || useOverride) && (
                    <div>
                      {sheetTemplateKind && (
                        <div className="flex items-center gap-2 mb-1">
                          <input
                            type="checkbox"
                            id="prompt-override-toggle"
                            checked={promptOverrideOn}
                            onChange={(e) => {
                              const on = e.target.checked;
                              setPromptOverrideOn(on);
                              if (on) setPromptOverride(renderedTemplate || defaultPromptOverride || "");
                              else setPromptOverride("");
                            }}
                            className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer accent-primary"
                          />
                          <label htmlFor="prompt-override-toggle" className="text-sm">
                            Prompt override
                          </label>
                          <span className="text-[10px] text-muted-foreground">
                            (off = use the selected template as-is)
                          </span>
                        </div>
                      )}
                      {(!sheetTemplateKind || promptOverrideOn) && (
                        <div>
                          <label className="block text-xs font-medium text-muted-foreground mb-1">
                            Prompt Override
                          </label>
                          <Textarea
                            value={promptOverride}
                            onChange={(e) => setPromptOverride(e.target.value)}
                            rows={4}
                            placeholder="Leave blank to use saved prompt…"
                            className="text-xs resize-y"
                          />
                          <p className="text-[10px] text-muted-foreground mt-1">
                            Edits here are one-time only — they won&apos;t change the saved prompt.
                          </p>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </>
          )}

          {type === "video" && (
            <>
              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Generation Mode
                </label>
                <Select
                  value={mode}
                  onValueChange={(val) => {
                    setMode(val);
                    saveGenPref("video_mode", projectId, val);
                  }}
                >
                  <SelectTrigger>
                    <SelectValue placeholder="Select Mode" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="comfyui">ComfyUI (Local)</SelectItem>
                    <SelectItem value="geminiweb">
                      GeminiWeb - Gemini Web (Browser)
                    </SelectItem>
                    <SelectItem value="flowweb">
                      FlowWeb - Google Flow (Browser)
                    </SelectItem>
                  </SelectContent>
                </Select>
              </div>
              
              {mode === "geminiweb" && (
                <>
                  <div>
                    <label className="block text-xs font-medium text-muted-foreground mb-1">
                      Gemini Model
                    </label>
                    <Select
                      value={geminiModel}
                      onValueChange={(val) => {
                        setGeminiModel(val);
                        saveGenPref("gemini_model", projectId, val);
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
                    <label className="block text-xs font-medium text-muted-foreground mb-1">
                      Extended Thinking
                    </label>
                    <Select
                      value={geminiThinking}
                      onValueChange={(val) => {
                        setGeminiThinking(val);
                        saveGenPref("gemini_thinking", projectId, val);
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
              
              {mode === "comfyui" && (
                <div>
                  <label className="block text-xs font-medium text-muted-foreground mb-1">
                    Video Workflow
                  </label>
                  <Select
                    value={workflow}
                    onValueChange={(val) => {
                      setWorkflow(val);
                      saveGenPref("video_workflow", projectId, val);
                    }}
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
                </div>
              )}

              {mode === "comfyui" && videoSteps.hasSteps && (
                <StepsInput
                  label="Video Steps"
                  value={videoSteps.value}
                  onChange={videoSteps.setSteps}
                  defaultValue={videoSteps.defaultSteps}
                  hint="Saved for this workflow; the arrow button restores the workflow default."
                />
              )}

              {mode === "comfyui" && (
                <SeedInput
                  label="Video Seed"
                  value={seed}
                  onChange={setSeed}
                  hint="Random on first generation, then reused for this shot. Empty = auto."
                />
              )}

              <div className="space-y-2 mt-4 border-t pt-4">
                <label className="block text-[10px] font-medium text-muted-foreground mb-1">
                  Append Image Prompt to Motion Prompt
                </label>
                <Select
                  value={appendImagePrompt}
                  onValueChange={(val) => {
                    setAppendImagePrompt(val);
                    saveGenPref("video_append", projectId, val);
                  }}
                >
                  <SelectTrigger className="h-8 text-xs">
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

              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  id="regen-no-music"
                  checked={noMusic}
                  onChange={(e) => {
                    setNoMusic(e.target.checked);
                    saveGenPref("video_no_music", projectId, e.target.checked.toString());
                  }}
                  className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer accent-primary"
                />
                <label htmlFor="regen-no-music" className="text-sm">
                  🚫🎵 No H3 Music (remove music prompt section)
                </label>
              </div>

              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  id="regen-soundfx"
                  checked={generateSoundFX}
                  onChange={(e) => {
                    setGenerateSoundFX(e.target.checked);
                    saveGenPref("video_soundfx", projectId, e.target.checked.toString());
                  }}
                  className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer accent-primary"
                />
                <label htmlFor="regen-soundfx" className="text-sm">
                  🔊 Generate Sound FX after video
                </label>
              </div>

              {generateSoundFX && (
                <div className="ml-6 mt-3 space-y-2 border-l-2 pl-3 py-1">
                  {globalConfig?.available_soundfx_workflows && globalConfig.available_soundfx_workflows.length > 1 && (
                    <div className="mb-2">
                      <label className="block text-[10px] font-medium text-muted-foreground mb-1 uppercase tracking-wider">
                        Sound FX Workflow
                      </label>
                      <Select
                        value={soundfxWorkflow}
                        onValueChange={(val) => {
                          setSoundfxWorkflow(val);
                          saveGenPref("soundfx_workflow", projectId, val);
                        }}
                      >
                        <SelectTrigger className="h-7 text-[10px]">
                          <SelectValue placeholder="Select Sound FX Workflow" />
                        </SelectTrigger>
                        <SelectContent>
                          {globalConfig.available_soundfx_workflows.map((wf) => (
                            <SelectItem key={wf} value={wf} className="text-[10px]">
                              {wf.replace(/_/g, " ").replace(/\b\w/g, (l) => l.toUpperCase())}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                  )}
                  
                  {soundfxSteps.hasSteps && (
                    <div className="mb-2">
                      <StepsInput
                        label="Sound FX Steps"
                        value={soundfxSteps.value}
                        onChange={soundfxSteps.setSteps}
                        defaultValue={soundfxSteps.defaultSteps}
                        className="text-[10px]"
                        hint="Saved for this workflow; the arrow button restores the workflow default."
                      />
                    </div>
                  )}

                  <div>
                    <label className="block text-[10px] font-medium text-muted-foreground mb-1 uppercase tracking-wider">
                      Sound FX Prompt
                    </label>
                    <Textarea
                      value={soundfxPrompt}
                      onChange={(e) => setSoundfxPrompt(e.target.value)}
                      rows={2}
                      placeholder="Describe sounds: wind, footsteps, crowd..."
                      className="text-[10px] min-h-[50px] bg-muted/30"
                    />
                    <p className="text-[9px] text-muted-foreground italic">
                      Overrides the default SFX prompt for this generation.
                    </p>
                  </div>
                </div>
              )}

              <div className="space-y-1 mt-4 border-t pt-4">
                <label className="block text-[10px] font-medium text-muted-foreground mb-1">
                  Video Resolution
                </label>
                <Select
                  value={resolution}
                  onValueChange={(val) => {
                    setResolution(val);
                    saveGenPref("video_resolution", projectId, val);
                  }}
                >
                  <SelectTrigger className="h-8 text-xs">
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

              {/* Departure Prompt Override — ONLY for FLFI2V projects */}
              {isFLFI2V && (
                <div className="space-y-4 pt-4 border-t">
                  <div className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      id="regen-override"
                      checked={useOverride}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        setUseOverride(checked);
                        if (checked && !promptOverride) {
                          setPromptOverride(DEFAULT_VIDEO_PROMPT);
                        }
                      }}
                      className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer accent-primary"
                    />
                    <label htmlFor="regen-override" className="text-sm font-semibold">
                      Override the prompt
                    </label>
                  </div>

                  {useOverride && (
                    <div className="space-y-1">
                      <label className="text-[10px] font-medium text-muted-foreground">
                        Custom Departure Prompt
                      </label>
                      <Textarea
                        className="text-xs min-h-[80px]"
                        value={promptOverride}
                        onChange={(e) => setPromptOverride(e.target.value)}
                        placeholder="Enter custom departure/motion prompt..."
                      />
                      <p className="text-[10px] text-muted-foreground italic">
                        If unchecked, the prompt from shot JSON will be used.
                      </p>
                    </div>
                  )}
                </div>
              )}
            </>
          )}

          {type === "music" && (
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Music Generation Mode
              </label>
              <Select
                value={musicMode}
                onValueChange={(val) => {
                  setMusicMode(val);
                  saveGenPref("music_mode", projectId, val);
                }}
              >
                <SelectTrigger>
                  <SelectValue placeholder="Select Mode" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="comfyui">ComfyUI</SelectItem>
                  <SelectItem value="geminiweb">Gemini Web</SelectItem>
                </SelectContent>
              </Select>

              {musicMode === "comfyui" && (
                <>
                  <div className="mt-3">
                    <label className="block text-xs font-medium text-muted-foreground mb-1">
                      Music Workflow
                    </label>
                    <Select
                      value={musicWorkflow}
                      onValueChange={(val) => {
                        setMusicWorkflow(val);
                        saveGenPref("music_workflow", projectId, val);
                      }}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Select Music Workflow" />
                      </SelectTrigger>
                      <SelectContent>
                        {globalConfig?.available_music_workflows?.map((wf) => (
                          <SelectItem key={wf} value={wf}>
                            {wf.replace(/_/g, " ").replace(/\b\w/g, (l) => l.toUpperCase())}
                          </SelectItem>
                        )) || (
                          <SelectItem value="default">Default</SelectItem>
                        )}
                      </SelectContent>
                    </Select>
                  </div>

                  {musicSteps.hasSteps && (
                    <div className="mt-3">
                      <StepsInput
                        label="Music Steps"
                        value={musicSteps.value}
                        onChange={musicSteps.setSteps}
                        defaultValue={musicSteps.defaultSteps}
                        hint="Saved for this workflow; the arrow button restores the workflow default."
                      />
                    </div>
                  )}

                  <div className="mt-3">
                    <SeedInput
                      label="Music Seed"
                      value={seed}
                      onChange={setSeed}
                      hint="Random on first generation, then reused. Empty = auto."
                    />
                  </div>
                </>
              )}

              <div className="mt-4">
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Music Prompt
                </label>
                <Textarea
                  value={musicPrompt}
                  onChange={(e) => setMusicPrompt(e.target.value)}
                  rows={4}
                  placeholder="Describe the music: slow melancholic piano, ambient pads, 80 BPM..."
                  className="text-xs resize-y"
                />
                <p className="text-[10px] text-muted-foreground mt-1">
                  {musicMode === "geminiweb"
                    ? 'Sent to Gemini Web as "<duration> seconds of <prompt>".'
                    : "Leave blank to use the saved music prompt from the shot."}
                </p>
              </div>
            </div>
          )}

          {type === "soundfx" && (
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Sound FX Workflow
              </label>
              <Select
                value={soundfxWorkflow}
                onValueChange={(val) => {
                  setSoundfxWorkflow(val);
                  saveGenPref("soundfx_workflow", projectId, val);
                }}
              >
                <SelectTrigger>
                  <SelectValue placeholder="Select Sound FX Workflow" />
                </SelectTrigger>
                <SelectContent>
                  {globalConfig?.available_soundfx_workflows?.map((wf) => (
                    <SelectItem key={wf} value={wf}>
                      {wf.replace(/_/g, " ").replace(/\b\w/g, (l) => l.toUpperCase())}
                    </SelectItem>
                  )) || (
                    <SelectItem value="mmaudio">MMAudio</SelectItem>
                  )}
                </SelectContent>
              </Select>

              {soundfxSteps.hasSteps && (
                <div className="mt-3">
                  <StepsInput
                    label="Sound FX Steps"
                    value={soundfxSteps.value}
                    onChange={soundfxSteps.setSteps}
                    defaultValue={soundfxSteps.defaultSteps}
                    hint="Saved for this workflow; the arrow button restores the workflow default."
                  />
                </div>
              )}

              <div className="mt-3">
                <SeedInput
                  label="Sound FX Seed"
                  value={seed}
                  onChange={setSeed}
                  hint="Random on first generation, then reused for this shot. Empty = auto."
                />
              </div>

              <div className="mt-4">
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Sound FX Prompt
                </label>
                <Textarea
                  value={soundfxPrompt}
                  onChange={(e) => setSoundfxPrompt(e.target.value)}
                  rows={4}
                  placeholder="Describe sounds: wind, footsteps, crowd..."
                  className="text-xs resize-y"
                />
                <p className="text-[10px] text-muted-foreground mt-1">
                  Leave blank for generic environmental sounds.
                </p>
              </div>
            </div>
          )}
        </div>

        <div className="mt-6 flex justify-end gap-3">
          <Button variant="outline" onClick={onClose} disabled={isPending}>
            Cancel
          </Button>
          <Button
            onClick={handleSubmit}
            disabled={isPending}
            className="flex items-center gap-2"
          >
            {isPending ? (
              <>
                <RotateCw className="w-3 h-3 animate-spin" />
                Processing...
              </>
            ) : (
              "Start"
            )}
          </Button>
        </div>
      </div>
    </div>
  );
}
