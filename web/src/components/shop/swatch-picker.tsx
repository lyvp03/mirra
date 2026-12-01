import { useId } from "react";

import { cn } from "@/lib/utils";

export type Swatch = {
  value: string;
  label: string;
  hex: string | null;
  /** Nothing of this colour can be bought; its photos can still be looked at. */
  soldOut?: boolean;
};

type SwatchPickerProps = {
  /** Names the group, e.g. "Colour: Cream". */
  legend: string;
  options: Swatch[];
  value: string;
  onChange: (value: string) => void;
  /** Added to the name of a sold-out colour. */
  soldOutLabel: string;
};

/** Round colour choices; radio buttons underneath, so the arrow keys work. */
export function SwatchPicker({
  legend,
  options,
  value,
  onChange,
  soldOutLabel,
}: SwatchPickerProps) {
  const name = useId();
  return (
    <fieldset>
      <legend className="mb-2 text-small">{legend}</legend>
      <div className="flex flex-wrap gap-1">
        {options.map((option) => (
          <label
            key={option.value}
            title={option.label}
            className="relative grid size-11 cursor-pointer place-items-center rounded-full border border-transparent has-checked:border-foreground has-focus-visible:outline-2 has-focus-visible:outline-wine"
          >
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={option.value === value}
              onChange={() => onChange(option.value)}
              className="sr-only"
            />
            <span
              aria-hidden
              className={cn(
                "size-8 rounded-full border border-border",
                option.soldOut && "opacity-40",
              )}
              style={{ backgroundColor: option.hex ?? "var(--color-surface)" }}
            />
            <span className="sr-only">
              {option.label}
              {option.soldOut ? `, ${soldOutLabel}` : ""}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
