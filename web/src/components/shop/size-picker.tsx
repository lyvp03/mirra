import { useId, type ReactNode } from "react";

export type SizeOption = {
  value: string;
  label: string;
  /** Struck through and not to be chosen. */
  soldOut?: boolean;
};

type SizePickerProps = {
  legend: ReactNode;
  options: SizeOption[];
  value: string | null;
  onChange: (value: string) => void;
  /** Added to the name of a sold-out size. */
  soldOutLabel?: string;
};

/** Square size choices; radio buttons underneath, so the arrow keys work. */
export function SizePicker({ legend, options, value, onChange, soldOutLabel }: SizePickerProps) {
  const name = useId();
  return (
    <fieldset>
      <legend className="mb-2 text-small">{legend}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <label
            key={option.value}
            className="relative flex h-11 min-w-13 cursor-pointer items-center justify-center border border-border px-3 text-small hover:border-muted has-checked:border-foreground has-checked:font-semibold has-disabled:cursor-not-allowed has-disabled:bg-surface has-disabled:text-muted has-disabled:line-through has-disabled:hover:border-border has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-wine"
          >
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={option.value === value}
              disabled={option.soldOut}
              // One name in one piece: browsers would space out two pieces of text.
              aria-label={option.soldOut ? `${option.label}, ${soldOutLabel}` : undefined}
              onChange={() => onChange(option.value)}
              className="sr-only"
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
