import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SimulationCaseCard } from "./SimulationCaseCard";

describe("SimulationCaseCard", () => {
  it("shows the doctor-visible case details and a start action", () => {
    render(
      <SimulationCaseCard
        item={{
          id: "case-1",
          case_name: "Common cold",
          difficulty_level: "Beginner",
          patient_name: "Meera Shah",
          patient_age: 28,
          patient_gender: "Female",
          visible_description: "A young adult who booked a same-day visit after feeling unwell for a few days.",
        }}
        busy={false}
        onStart={vi.fn()}
      />,
    );
    expect(screen.getByText("Common cold")).toBeTruthy();
    expect(screen.getByText("Beginner")).toBeTruthy();
    expect(screen.getByText("Meera Shah · 28 years · Female")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Start simulation" })).toBeTruthy();
    expect(screen.queryByText(/expected diagnosis/i)).toBeNull();
  });
});
