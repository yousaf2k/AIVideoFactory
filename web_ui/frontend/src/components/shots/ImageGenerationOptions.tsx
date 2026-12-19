'use client';

/**
 * Shared image-generation options — the single source of the image mode /
 * workflow / seed / Gemini Web picker UI. Used by the project shot
 * GenerationDialog (type="image") and the Asset library GenerateAssetDialog
 * so both offer exactly the same options.
 *
 * `projectKey` scopes the localStorage persistence the same way the shot
 * dialog scopes it by projectId ("assets" for the library dialog).
 */
import { useEffect, useState } from "react";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useConfig } from "@/hooks/useDirectors";
import {
  GEMINI_MODELS,
  GEMINI_THINKING,
  DEFAULT_GEMINI_MODEL,
  DEFAULT_GEMINI_THINKING,
  decodeLegacyGeminiMode,
} from "@/lib/geminiModes";
import { loadGenPref, saveGenPref } from "@/lib/generationPrefs";
import { FLOW_MODELS, DEFAULT_FLOW_MODEL } from "@/lib/flowModes";
import { SeedInput } from "@/components/ui/seed-input";
import { StepsInput } from "@/components/ui/steps-input";
import { useStepsField, useWorkflowSteps, type StepsField } from "@/hooks/useWorkflowSteps";

export interface ImageGenerationOptionsValue {
  mode: string; // comfyui | gemini | geminiweb | flow
  workflow: string; // comfyui workflow key
  seed: number | "";
  geminiModel: string; // geminiweb picker value
  geminiThinking: string; // geminiweb thinking level
  flowModel: string; // flow picker value
}

/** Fields shared by both dialogs' submit payloads. */
export function imageOptionsToRequest(value: ImageGenerationOptionsValue) {
  return {
    mode: value.mode,
    workflow: value.mode === "comfyui" ? value.workflow : undefined,
    seed: value.mode === "comfyui" && value.seed !== "" ? value.seed : undefined,
    gemini_mode:
      value.mode === "geminiweb"
        ? `${value.geminiModel}|${value.geminiThinking}`
        : undefined,
    gemini_model: value.mode === "geminiweb" ? value.geminiModel : undefined,
    gemini_thinking: value.mode === "geminiweb" ? value.geminiThinking : undefined,
    flow_model: value.mode === "flow" ? value.flowModel : undefined,
  };
}

/**
 * Owns the image option state. Re-initializes from localStorage + global
 * config whenever `active` turns true (dialog opened on the image type).
 * Every change is persisted back, keyed by `projectKey`.
 */
export function useImageGenerationOptions(projectKey: string, active: boolean, initialSeed?: number | null) {
  const { data: globalConfig } = useConfig();
  const { data: stepsMap } = useWorkflowSteps();
  const stepsField = useStepsField(stepsMap, "image", globalConfig);

  const [mode, setMode] = useState("comfyui");
  const [workflow, setWorkflow] = useState<string>("flux2");
  const [seed, setSeed] = useState<number | "">("");
  const [geminiModel, setGeminiModel] = useState(DEFAULT_GEMINI_MODEL);
  const [geminiThinking, setGeminiThinking] = useState(DEFAULT_GEMINI_THINKING);
  const [flowModel, setFlowModel] = useState(DEFAULT_FLOW_MODEL);

  useEffect(() => {
    if (!active) return;

    // Pre-fill the shot's sticky image seed (empty = auto)
    setSeed(typeof initialSeed === "number" ? initialSeed : "");

    // Restore chain: this project's own last-used value -> the global
    // default (mirrored on every selection change anywhere) -> the .env
    // Global Configuration value -> hardcoded fallback. New projects have
    // no per-project value yet, so they start from the global default.
    const savedMode =
      loadGenPref("image_mode", projectKey) ||
      globalConfig?.image_generation_mode ||
      "comfyui";
    setMode(savedMode);

    const savedWf =
      loadGenPref("image_workflow", projectKey) ||
      globalConfig?.image_workflow;
    if (
      savedWf &&
      (!globalConfig?.available_image_workflows ||
        globalConfig.available_image_workflows.includes(savedWf))
    ) {
      setWorkflow(savedWf);
    } else if (globalConfig?.available_image_workflows?.length) {
      setWorkflow(globalConfig.available_image_workflows[0]);
    } else {
      setWorkflow("flux2");
    }

    const legacyPair = decodeLegacyGeminiMode(
      localStorage.getItem(`gemini_mode_${projectKey}`)
    );
    setGeminiModel(
      loadGenPref("gemini_model", projectKey) ||
        legacyPair.model ||
        globalConfig?.geminiweb_model ||
        DEFAULT_GEMINI_MODEL
    );
    setGeminiThinking(
      loadGenPref("gemini_thinking", projectKey) ||
        legacyPair.thinking ||
        globalConfig?.geminiweb_thinking ||
        DEFAULT_GEMINI_THINKING
    );
    setFlowModel(
      localStorage.getItem(`flow_model_${projectKey}`) ||
        globalConfig?.flow_image_model ||
        DEFAULT_FLOW_MODEL
    );
  }, [active, projectKey, globalConfig, initialSeed]);

  // Steps follow the selected workflow (and refresh once the steps map loads)
  useEffect(() => {
    if (!active) return;
    stepsField.sync(mode === "comfyui" ? workflow : null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, mode, workflow, stepsMap, stepsField.sync]);

  const value: ImageGenerationOptionsValue = {
    mode,
    workflow,
    seed,
    geminiModel,
    geminiThinking,
    flowModel,
  };

  return {
    value,
    selectMode: (val: string) => {
      setMode(val);
      saveGenPref("image_mode", projectKey, val);
    },
    selectWorkflow: (val: string) => {
      setWorkflow(val);
      saveGenPref("image_workflow", projectKey, val);
    },
    changeSeed: (val: number | "") => setSeed(val),
    /** Per-workflow Steps field — flush() before submitting a generation */
    steps: stepsField,
    selectGeminiModel: (val: string) => {
      setGeminiModel(val);
      saveGenPref("gemini_model", projectKey, val);
    },
    selectGeminiThinking: (val: string) => {
      setGeminiThinking(val);
      saveGenPref("gemini_thinking", projectKey, val);
    },
    selectFlowModel: (val: string) => {
      setFlowModel(val);
      localStorage.setItem(`flow_model_${projectKey}`, val);
    },
  };
}

export function ImageGenerationOptions({
  value,
  onSelectMode,
  onSelectWorkflow,
  onSeedChange,
  onSelectGeminiModel,
  onSelectGeminiThinking,
  onSelectFlowModel,
  steps,
}: {
  value: ImageGenerationOptionsValue;
  onSelectMode: (val: string) => void;
  onSelectWorkflow: (val: string) => void;
  onSeedChange: (val: number | "") => void;
  onSelectGeminiModel: (val: string) => void;
  onSelectGeminiThinking: (val: string) => void;
  onSelectFlowModel: (val: string) => void;
  /** Per-workflow Steps field (from useImageGenerationOptions) */
  steps?: StepsField;
}) {
  const { data: globalConfig } = useConfig();

  return (
    <>
      <div>
        <label className="block text-xs font-medium text-muted-foreground mb-1">
          Generation Mode
        </label>
        <Select value={value.mode} onValueChange={onSelectMode}>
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

      {value.mode === "flow" && (
        <div className="space-y-3 rounded-md border border-border/50 p-3 text-xs">
          <div>
            <label className="block text-xs font-medium text-muted-foreground mb-1">
              Flow Model
            </label>
            <Select value={value.flowModel} onValueChange={onSelectFlowModel}>
              <SelectTrigger>
                <SelectValue placeholder="Select Flow Model" />
              </SelectTrigger>
              <SelectContent>
                {FLOW_MODELS.map((m) => (
                  <SelectItem key={m.value} value={m.value}>{m.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <p className="text-[10px] text-muted-foreground mt-1">
              Defaults to {DEFAULT_FLOW_MODEL}; the Configuration page sets the
              fallback when no model is chosen here.
            </p>
          </div>
          <div className="grid grid-cols-2 gap-x-4 gap-y-1">
            <div className="flex justify-between gap-2">
              <span className="text-muted-foreground">Outputs</span>
              <span className="font-medium">
                {globalConfig?.flow_image_outputs || "x1"}
              </span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-muted-foreground">Director Mode</span>
              <span className="font-medium">Off (default)</span>
            </div>
          </div>
        </div>
      )}

      {value.mode === "geminiweb" && (
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-muted-foreground mb-1">
              Gemini Model
            </label>
            <Select value={value.geminiModel} onValueChange={onSelectGeminiModel}>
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
            <Select value={value.geminiThinking} onValueChange={onSelectGeminiThinking}>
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
        </div>
      )}

      {value.mode === "comfyui" && (
        <>
          <div>
            <label className="block text-xs font-medium text-muted-foreground mb-1">
              Workflow
            </label>
            <Select value={value.workflow} onValueChange={onSelectWorkflow}>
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

          {steps?.hasSteps && (
            <StepsInput
              label="Image Steps"
              value={steps.value}
              onChange={steps.setSteps}
              defaultValue={steps.defaultSteps}
              hint="Saved for this workflow; the arrow button restores the workflow default."
            />
          )}

          <SeedInput
            label="Noise Seed"
            value={value.seed}
            onChange={onSeedChange}
            hint="Random on first generation, then reused for this shot. Empty = auto."
          />
        </>
      )}
    </>
  );
}
