import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SafetyBanner } from "./SafetyBanner";

describe("SafetyBanner", () => {
  it("states the clinical boundary", () => {
    render(<SafetyBanner />);
    expect(screen.getByTestId("safety-banner").textContent).toContain("Not for diagnosis, treatment, or triage");
  });
});
