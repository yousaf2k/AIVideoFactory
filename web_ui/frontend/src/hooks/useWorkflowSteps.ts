'use client';

/**
 * Per-workflow Steps overrides.
 *
 * GET /api/config/workflow-steps exposes every workflow's baked-in Steps
 * default plus any saved override; PUT persists one override (the workflow
 * JSON itself is never modified). `useStepsField` binds a dialog field to one
 * workflow: edits are queued to the backend sequentially, and `flush()` must
 * be awaited before submitting a generation so the render picks up the
 * latest saved value.
 */
import { useCallback, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/services/api';
import type { GlobalConfig, WorkflowStepsMap } from '@/types';

export function useWorkflowSteps() {
  return useQuery({
    queryKey: ['workflow-steps'],
    queryFn: () => api.getWorkflowSteps(),
    // Fresh per dialog mount; edits update the backend directly (no cache
    // invalidation), so focus refetches must not clobber an in-progress edit
    staleTime: 30_000,
    refetchOnMount: 'always',
  });
}

export interface EffectiveSteps {
  /** Workflow exposes a steps node the backend can override */
  hasSteps: boolean;
  /** Value baked into the workflow JSON */
  default: number | null;
  /** Saved override (null = workflow default runs) */
  saved: number | null;
}

export function effectiveSteps(
  map: WorkflowStepsMap | undefined,
  category: string,
  workflow?: string | null,
): EffectiveSteps {
  const entry = (workflow && map?.[category]?.[workflow]) || null;
  if (!entry) return { hasSteps: false, default: null, saved: null };
  return { hasSteps: true, default: entry.default, saved: entry.saved };
}

/** Registry key for a dialog value: "default" aliases the configured default workflow */
function resolveWorkflowKey(globalConfig: GlobalConfig | undefined, category: string, workflow?: string | null) {
  if (!workflow || workflow === 'default') {
    const fallback =
      category === 'video'
        ? globalConfig?.video_workflow
        : category === 'image'
          ? globalConfig?.image_workflow
          : undefined;
    return fallback || workflow || null;
  }
  return workflow;
}

export interface StepsField {
  /** Current field value (workflow default when no override is saved) */
  value: number | "";
  /** Whether the current workflow exposes an overridable steps node */
  hasSteps: boolean;
  /** The workflow's baked-in steps (placeholder / reset target) */
  defaultSteps: number | null;
  /** Re-sync the field when the dialog opens or the workflow changes */
  sync: (workflow: string | null | undefined) => void;
  /** Handle an edit; "" restores the workflow default and clears the override */
  setSteps: (value: number | "") => void;
  /** Reset to the workflow default (clears the saved override) */
  reset: () => void;
  /** Await all queued saves — call before submitting a generation */
  flush: () => Promise<void>;
}

export function useStepsField(
  stepsMap: WorkflowStepsMap | undefined,
  category: string,
  globalConfig?: GlobalConfig,
): StepsField {
  const [workflow, setWorkflow] = useState<string | null>(null);
  const [value, setValue] = useState<number | "">("");
  const [meta, setMeta] = useState<{ hasSteps: boolean; defaultSteps: number | null }>({
    hasSteps: false,
    defaultSteps: null,
  });

  // Saves are chained so rapid edits reach the backend in order
  const queueRef = useRef<Promise<unknown>>(Promise.resolve());

  const flush = useCallback(async () => {
    await queueRef.current.catch(() => undefined);
  }, []);

  const queueSave = useCallback((key: string, steps: number | null) => {
    queueRef.current = queueRef.current
      .then(() => api.saveWorkflowSteps(category, key, steps))
      .catch(() => undefined);
  }, [category]);

  const sync = useCallback(
    (nextWorkflow: string | null | undefined) => {
      const key = resolveWorkflowKey(globalConfig, category, nextWorkflow);
      setWorkflow(key);
      const eff = effectiveSteps(stepsMap, category, key ?? undefined);
      setMeta({ hasSteps: eff.hasSteps, defaultSteps: eff.default });
      setValue(eff.hasSteps ? (eff.saved ?? eff.default ?? "") : "");
    },
    [stepsMap, category, globalConfig],
  );

  const setSteps = useCallback(
    (next: number | "") => {
      if (!meta.hasSteps || !workflow) return;
      // "" = workflow default; treat re-typing the default as clearing too,
      // so a later edit of the workflow JSON is still honored
      const steps = next === "" ? "" : Math.max(1, Math.min(200, Math.round(Number(next) || 1)));
      setValue(steps);
      queueSave(workflow, steps === "" || steps === meta.defaultSteps ? null : steps);
    },
    [meta, workflow, queueSave],
  );

  const reset = useCallback(() => {
    if (!meta.hasSteps || !workflow) return;
    setSteps(meta.defaultSteps ?? "");
  }, [meta, workflow, setSteps]);

  return { value, hasSteps: meta.hasSteps, defaultSteps: meta.defaultSteps, sync, setSteps, reset, flush };
}
