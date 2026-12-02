import { useEffect, type RefObject } from "react";

/** Brings an element into view and gives it the focus; a screen reader then reads it. */
export function showElement(element: HTMLElement): void {
  element.focus({ preventScroll: true });
  element.scrollIntoView({ block: "center" });
}

// An invalid field, or a message about the form as a whole; the first of them on the page.
const PROBLEM = '[aria-invalid="true"], [role="alert"]';

/**
 * Shows the first problem of a form after a refused attempt: on a small window it may be far
 * from the button that was pressed. `invalid` holds what the form itself found, as a new object
 * at every attempt; `error` is what the server answered.
 */
export function useShowProblem(
  form: RefObject<HTMLFormElement | null>,
  invalid: object,
  error: unknown,
): void {
  const show = (found: boolean) => {
    const problem = found ? form.current?.querySelector<HTMLElement>(PROBLEM) : null;
    if (problem) showElement(problem);
  };
  // Two effects: a new attempt must not jump back to the answer of the one before.
  useEffect(() => {
    show(Object.keys(invalid).length > 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only a new attempt counts
  }, [invalid]);
  useEffect(() => {
    show(Boolean(error));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only a new answer counts
  }, [error]);
}
