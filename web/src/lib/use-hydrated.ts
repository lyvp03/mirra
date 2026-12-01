import { useSyncExternalStore } from "react";

const never = () => () => {};

/**
 * False in the server's HTML. A form stays disabled until then, or the browser would submit it
 * by itself and reload the page with the typed values lost.
 */
export function useHydrated(): boolean {
  return useSyncExternalStore(
    never,
    () => true,
    () => false,
  );
}
