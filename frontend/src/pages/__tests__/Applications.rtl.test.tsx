import { describe, it, expect, vi } from "vitest";
import { renderRtl, expectArabicHeading, expectFits375, setViewport, MOBILE_WIDTH } from "@/test/rtl";
import Page from "../Applications";

describe("Applications (ar/rtl)", () => {
  it("renders an Arabic heading with dir=rtl", async () => {
    renderRtl(<Page />);
    await expectArabicHeading();
  });

  it("has no fixed width above 375px", async () => {
    setViewport(MOBILE_WIDTH);
    const { container } = renderRtl(<Page />);
    await expectArabicHeading();
    expectFits375(container);
  });
});

describe("Applications list with the real API shape", () => {
  it("renders a job whose company comes as flat company_name / company_logo (no nested company)", async () => {
    const { screen, waitFor } = await import("@testing-library/react");
    const app = {
      id: "1", status: "applied", status_display: "Applied", applied_at: "2026-12-20T08:00:00Z",
      job: { id: "7", uuid: "u-7", slug: "e2e-job", title: "E2E Verified Link Job", company_name: "E2E Employer Co",
             company_logo: null, location: "Cairo" },
    };
    // Only the applications endpoint answers; other widgets on the page get a 404 and show their own empty state.
    global.fetch = vi.fn((url: string) => {
      const ok = String(url).includes("/users/me/applications/");
      const body = ok ? { results: [app], count: 1 } : { detail: "Not found" };
      return Promise.resolve({ ok, status: ok ? 200 : 404, headers: new Headers({ "Content-Type": "application/json" }),
        json: () => Promise.resolve(body), text: () => Promise.resolve(JSON.stringify(body)) });
    }) as unknown as typeof fetch;
    renderRtl(<Page />);
    await waitFor(() => expect(screen.getAllByText("E2E Verified Link Job").length).toBeGreaterThan(0));
    expect(screen.getAllByText("E2E Employer Co").length).toBeGreaterThan(0);
  });
});
