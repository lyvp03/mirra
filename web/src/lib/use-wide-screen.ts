import { useSyncExternalStore } from "react";

/** The desktop breakpoint of B8. */
const QUERY = "(min-width: 48rem)";

const media = () => (typeof window.matchMedia === "function" ? window.matchMedia(QUERY) : null);

function subscribe(listener: () => void): () => void {
  const list = media();
  list?.addEventListener("change", listener);
  return () => list?.removeEventListener("change", listener);
}

/** True from the desktop breakpoint, and where the question cannot be asked. */
export function useWideScreen(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => media()?.matches ?? true,
    () => true,
  );
}
