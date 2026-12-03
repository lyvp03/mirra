import { useEffect, useState } from "react";

/**
 * `value` once it has stopped changing for `ms`; the first value at once. `key` says when the
 * value changed (two values with the same key are the same), so objects can be passed.
 */
export function useDebounced<T>(value: T, key: string, ms: number): T {
  const [settled, setSettled] = useState({ key, value });
  useEffect(() => {
    if (settled.key === key) return;
    const timer = setTimeout(() => setSettled({ key, value }), ms);
    return () => clearTimeout(timer);
  }, [key, ms, settled.key, value]);
  return settled.key === key ? value : settled.value;
}
