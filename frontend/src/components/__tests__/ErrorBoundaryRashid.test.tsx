import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

const reportStepError = vi.fn();
vi.mock("@/lib/struggle", () => ({ reportStepError: (...a: unknown[]) => reportStepError(...a) }));

import { ErrorBoundary } from "@/components/ErrorBoundary";

function Boom(): JSX.Element {
  throw new Error("kaboom");
}

beforeEach(() => {
  reportStepError.mockReset();
  vi.spyOn(console, "error").mockImplementation(() => {});
});
afterEach(() => vi.restoreAllMocks());

describe("ErrorBoundary and Rashid (spec 11 R5)", () => {
  it("tells Rashid once that a screen failed", () => {
    render(
      <ErrorBoundary fallback={<p>fallback</p>}>
        <Boom />
      </ErrorBoundary>,
    );
    expect(screen.getByText("fallback")).toBeTruthy();
    expect(reportStepError).toHaveBeenCalledTimes(1);
    expect(reportStepError).toHaveBeenCalledWith("boundary");
  });

  it("still shows the fallback when the report itself throws", () => {
    reportStepError.mockImplementation(() => {
      throw new Error("report failed");
    });
    render(
      <ErrorBoundary fallback={<p>fallback</p>}>
        <Boom />
      </ErrorBoundary>,
    );
    expect(screen.getByText("fallback")).toBeTruthy();
  });
});
