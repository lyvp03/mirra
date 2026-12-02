import { useSyncExternalStore } from "react";

/** A hook that follows a media query; true where the question cannot be asked. */
function mediaHook(query: string): () => boolean {
  const media = () => (typeof window.matchMedia === "function" ? window.matchMedia(query) : null);

  function subscribe(listener: () => void): () => void {
    const list = media();
    list?.addEventListener("change", listener);
    return () => list?.removeEventListener("change", listener);
  }

  return function useMedia() {
    return useSyncExternalStore(
      subscribe,
      () => media()?.matches ?? true,
      () => true,
    );
  };
}

/** True from the desktop breakpoint of B8 (768 px, `md`). */
export const useWideScreen = mediaHook("(min-width: 48rem)");

/**
 * True from the width (1280 px, `xl`) where the page keeps at least 840 px, room for its
 * desktop layout, beside the 440 px chat panel.
 */
export const useRoomyScreen = mediaHook("(min-width: 80rem)");
