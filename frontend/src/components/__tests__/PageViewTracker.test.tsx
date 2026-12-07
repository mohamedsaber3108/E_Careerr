import { describe, expect, it, vi } from "vitest";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { PageViewTracker } from "@/components/PageViewTracker";

const track = vi.fn();
vi.mock("@/lib/track", () => ({ track: (...a: unknown[]) => track(...a) }));

describe("PageViewTracker", () => {
  it("sends the path only, without query or hash", () => {
    render(<MemoryRouter initialEntries={["/app/jobs?email=a@b.c#x"]}><PageViewTracker /></MemoryRouter>);
    expect(track).toHaveBeenCalledWith("page_view", { page: "/app/jobs" });
  });
});
