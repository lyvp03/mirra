import { useEffect, useEffectEvent } from "react";

/** Closes a panel when the browser goes back or forward: the page under it has changed. */
export function useCloseOnBack(close: () => void): void {
  const onBack = useEffectEvent(close);
  useEffect(() => {
    const listener = () => onBack();
    window.addEventListener("popstate", listener);
    return () => window.removeEventListener("popstate", listener);
  }, []);
}
