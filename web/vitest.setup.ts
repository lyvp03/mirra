import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

// jsdom has no layout, so no ResizeObserver; the price slider asks for one.
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

// The default second is too short for a busy machine, such as a CI runner.
configure({ asyncUtilTimeout: 3_000 });

afterEach(cleanup);
