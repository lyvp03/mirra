import { useId, type ComponentProps, type ReactNode } from "react";

import { cn } from "@/lib/utils";

type TextFieldProps = ComponentProps<"input"> & {
  label: ReactNode;
  /** Shown under the field, which is then marked invalid. */
  error?: ReactNode;
  help?: ReactNode;
  /** Sits at the end of the label line, e.g. a link. */
  aside?: ReactNode;
};

export function TextField({ label, error, help, aside, className, ...props }: TextFieldProps) {
  const id = useId();
  const noteId = `${id}-note`;
  const note = error ?? help;
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-small font-medium">
          {label}
        </label>
        {aside}
      </div>
      <input
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={note ? noteId : undefined}
        className={cn(
          "h-control w-full border border-border bg-background px-3 text-body hover:border-muted",
          "aria-invalid:border-danger",
          className,
        )}
        {...props}
      />
      {note ? (
        <p id={noteId} className={cn("text-small", error ? "text-danger" : "text-muted")}>
          {note}
        </p>
      ) : null}
    </div>
  );
}
