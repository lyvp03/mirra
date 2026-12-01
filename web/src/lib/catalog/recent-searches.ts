// The last searches of this browser. A convenience only: storage may be blocked or empty.
const KEY = "mirra.recent-searches";
const KEPT = 5;

export function readRecentSearches(): string[] {
  try {
    const value: unknown = JSON.parse(window.localStorage.getItem(KEY) ?? "[]");
    if (!Array.isArray(value)) return [];
    return value.filter((item): item is string => typeof item === "string").slice(0, KEPT);
  } catch {
    return [];
  }
}

function write(searches: string[]): string[] {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(searches));
  } catch {
    // Not kept for the next visit; the search itself still works.
  }
  return searches;
}

/** Puts `q` first, once, and returns the new list. */
export function saveRecentSearch(q: string): string[] {
  const others = readRecentSearches().filter((item) => item.toLowerCase() !== q.toLowerCase());
  return write([q, ...others].slice(0, KEPT));
}

export function clearRecentSearches(): string[] {
  return write([]);
}
