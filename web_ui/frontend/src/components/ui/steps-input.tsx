'use client';

/**
 * Numeric steps field with increment/decrement stepper buttons and a reset
 * button that restores the workflow's baked-in Steps value (the saved
 * override is cleared with it). The placeholder shows the workflow default.
 */
import { Minus, Plus, RotateCcw } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';

export const STEPS_MAX = 200;

interface StepsInputProps {
  label: string;
  value: number | "";
  onChange: (value: number | "") => void;
  /** Workflow's baked-in steps — shown as placeholder and restored by reset */
  defaultValue?: number | null;
  hint?: string;
  className?: string;
}

export function StepsInput({ label, value, onChange, defaultValue, hint, className }: StepsInputProps) {
  const clamp = (n: number) => Math.min(STEPS_MAX, Math.max(1, n));

  const step = (delta: number) => {
    const base = value === "" ? (defaultValue ?? 1) : value;
    onChange(clamp(base + delta));
  };

  return (
    <div className={`space-y-1.5 ${className || ''}`}>
      <div className="flex items-center justify-between">
        <label className="text-sm font-medium leading-none">{label}</label>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="h-6 w-6 p-0"
          title="Reset to workflow default"
          onClick={() => onChange("")}
        >
          <RotateCcw className="h-3.5 w-3.5" />
        </Button>
      </div>
      <div className="flex items-center gap-1">
        <Button
          type="button"
          variant="outline"
          size="icon"
          className="h-9 w-9 shrink-0"
          onClick={() => step(-1)}
          tabIndex={-1}
        >
          <Minus className="h-4 w-4" />
        </Button>
        <Input
          type="number"
          min={1}
          max={STEPS_MAX}
          value={value}
          placeholder={defaultValue != null ? String(defaultValue) : "Default"}
          onChange={(e) =>
            onChange(e.target.value === "" ? "" : clamp(parseInt(e.target.value, 10) || 1))
          }
          className="flex-1"
        />
        <Button
          type="button"
          variant="outline"
          size="icon"
          className="h-9 w-9 shrink-0"
          onClick={() => step(1)}
          tabIndex={-1}
        >
          <Plus className="h-4 w-4" />
        </Button>
      </div>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}
