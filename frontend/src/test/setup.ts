import "@testing-library/jest-dom/vitest";
import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

// Some tests (the Pages function) run in the node environment, without a document.
const browser = typeof document !== "undefined";

afterEach(() => {
  if (!browser) return;
  cleanup();
  document.cookie = "cc_csrf=test-token";
});
if (browser) document.cookie = "cc_csrf=test-token";
