import { describe, expect, it } from "vitest";
import { extractErrorMessage } from "./api";

describe("extractErrorMessage", () => {
  it("extracts Error message", () => {
    expect(extractErrorMessage(new Error("Custom error"))).toBe("Custom error");
  });

  it("returns fallback for unknown values", () => {
    expect(extractErrorMessage(null, "Fallback message")).toBe("Fallback message");
  });
});
