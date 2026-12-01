"use client";

// How many columns this viewer likes the wide grid to have: kept in the browser only.
import { useSyncExternalStore } from "react";

export type Columns = 4 | 6;

const KEY = "mirra.columns";
const listeners = new Set<() => void>();
let chosen: Columns | null = null; // wins over storage, which may be blocked

function read(): Columns {
  if (chosen) return chosen;
  try {
    return window.localStorage.getItem(KEY) === "4" ? 4 : 6;
  } catch {
    return 6;
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function setColumns(columns: Columns): void {
  chosen = columns;
  try {
    window.localStorage.setItem(KEY, String(columns));
  } catch {
    // Remembered until the page is closed.
  }
  listeners.forEach((listener) => listener());
}

export function useColumns(): Columns {
  return useSyncExternalStore(subscribe, read, () => 6);
}
