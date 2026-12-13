'use client';

/**
 * Numeric seed field with increment/decrement stepper buttons and a dice
 * re-roll. Empty value = "Auto" (random on first generation, then the
 * item's stored sticky seed).
 */
import { Dices, Minus, Plus } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';

export const SEED_MAX = 2 ** 32 - 1;

interface SeedInputProps {
  label: string;
  value: number | "";
  onChange: (value: number | "") => void;
  hint?: string;
  className?: string;
}

/** Roll a fresh random seed in the same range the backend uses. */
export function randomSeed(): number {
  return Math.floor(Math.random() * (SEED_MAX + 1));
}

export function SeedInput({ label, value, onChange, hint, className }: SeedInputProps) {
  const step = (delta: number) => {
    if (value === "") {
      // Stepping an empty field starts from a random seed
      onChange(randomSeed());
      return;
    }
    const next = value + delta;
    onChange(Math.min(SEED_MAX, Math.max(0, next)));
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
          title="Random seed"
          onClick={() => onChange(randomSeed())}
        >
          <Dices className="h-3.5 w-3.5" />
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
          min={0}
          max={SEED_MAX}
          value={value}
          placeholder="Auto"
          onChange={(e) =>
            onChange(e.target.value === "" ? "" : Math.min(SEED_MAX, Math.max(0, parseInt(e.target.value, 10) || 0)))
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
