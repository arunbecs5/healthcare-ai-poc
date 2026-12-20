import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SummaryFailureNotice } from "./SummaryFailureNotice";

describe("SummaryFailureNotice", () => {
  it("shows the summary failure and a retry action", () => {
    render(
      <SummaryFailureNotice
        error="The configured MedGemma model is not available on the hosted endpoint."
        busy={false}
        onRetry={vi.fn()}
      />,
    );
    expect(screen.getByText("The configured MedGemma model is not available on the hosted endpoint.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Retry summary generation" })).toBeTruthy();
  });
});
