/** FT-17: the sponsored card. Labelled, silent when off, and only ever in the four allowed pages. */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/services/client";
import { AdSlot } from "../AdSlot";

const mocks = vi.hoisted(() => ({ fetchAds: vi.fn(), recordAdImpression: vi.fn(), auth: { signedIn: true } }));
vi.mock("@/services/ads", () => ({ fetchAds: mocks.fetchAds, recordAdImpression: mocks.recordAdImpression }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: mocks.auth.signedIn }) }));

const ad = (over: Record<string, unknown> = {}) => ({
  id: 7, advertiser: "Acme Learning", title: "Learn SQL", body: "A short course.", cta: "See course",
  image: "", image_alt: "Acme Learning", click_path: "/api/v1/ads/click/7/?surface=dashboard", sponsored: true, ...over,
});

function wrap(isAr = false, surface: "dashboard" | "for_you" | "jobs_list" | "job_detail" = "dashboard") {
  return render(<AdSlot surface={surface} isAr={isAr} />);
}

describe("AdSlot", () => {
  beforeEach(() => {
    mocks.fetchAds.mockReset();
    mocks.recordAdImpression.mockReset();
    mocks.recordAdImpression.mockResolvedValue(undefined);
    mocks.auth.signedIn = true;
  });

  it("makes no call and shows nothing for a signed-out visitor", async () => {
    mocks.auth.signedIn = false;
    mocks.fetchAds.mockResolvedValue([ad()]);
    const { container } = wrap();
    await new Promise((r) => setTimeout(r, 30));
    expect(mocks.fetchAds).not.toHaveBeenCalled();
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing while the switch is off (403)", async () => {
    let called = false;
    mocks.fetchAds.mockImplementation(async () => {
      called = true;
      throw new ApiError("off", 403);
    });
    const { container } = wrap();
    await new Promise((r) => setTimeout(r, 50));
    expect(called).toBe(true);
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing on any error and when the server sends no ad", async () => {
    mocks.fetchAds.mockRejectedValue(new ApiError("boom", 500));
    const first = wrap();
    await new Promise((r) => setTimeout(r, 50));
    expect(first.container).toBeEmptyDOMElement();
    first.unmount();
    mocks.fetchAds.mockResolvedValue([]);
    const second = wrap();
    await new Promise((r) => setTimeout(r, 50));
    expect(second.container).toBeEmptyDOMElement();
  });

  it("asks for its own place and page language", async () => {
    mocks.fetchAds.mockResolvedValue([]);
    wrap(true, "job_detail");
    await new Promise((r) => setTimeout(r, 20));
    expect(mocks.fetchAds).toHaveBeenCalledWith("job_detail", "ar");
  });

  it("always shows the Sponsored label, the advertiser and a link that opens safely", async () => {
    mocks.fetchAds.mockResolvedValue([ad()]);
    wrap();
    expect(await screen.findByTestId("ad-label")).toHaveTextContent("Sponsored");
    expect(screen.getByText("By Acme Learning")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "See course" });
    expect(link.getAttribute("href")).toMatch(/\/api\/v1\/ads\/click\/7\/\?surface=dashboard$/);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link.getAttribute("rel")).toBe("sponsored noopener noreferrer");
    expect(screen.getByRole("complementary", { name: "Sponsored content" })).toBeInTheDocument();
  });

  it("is labelled in Arabic", async () => {
    mocks.fetchAds.mockResolvedValue([ad({ title: "تعلّم SQL", cta: "شاهد الدورة" })]);
    wrap(true);
    expect(await screen.findByTestId("ad-label")).toHaveTextContent("إعلان");
    expect(screen.getByText("من Acme Learning")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "شاهد الدورة" })).toBeInTheDocument();
  });

  it("shows the picture with its text alternative when the ad has one", async () => {
    mocks.fetchAds.mockResolvedValue([ad({ image: "https://cdn.example/a.png", image_alt: "A laptop" })]);
    wrap();
    expect(await screen.findByAltText("A laptop")).toHaveAttribute("src", "https://cdn.example/a.png");
  });

  const original = global.IntersectionObserver;
  const two = [ad(), ad({ id: 8, click_path: "/api/v1/ads/click/8/?surface=dashboard" })];

  it("counts one view per ad only once the card is on screen", async () => {
    let fire: () => void = () => undefined;
    const callbacks: Array<(entries: Array<{ isIntersecting: boolean }>) => void> = [];
    global.IntersectionObserver = vi.fn().mockImplementation((cb) => {
      callbacks.push(cb);
      return { observe: vi.fn(), disconnect: vi.fn(), unobserve: vi.fn() };
    }) as unknown as typeof IntersectionObserver;
    fire = () => callbacks.forEach((cb) => cb([{ isIntersecting: true }]));
    try {
      mocks.fetchAds.mockResolvedValue(two);
      wrap();
      await screen.findAllByTestId("ad-card");
      await new Promise((r) => setTimeout(r, 20));
      expect(mocks.recordAdImpression).not.toHaveBeenCalled(); // rendered, but not seen yet
      fire();
      fire(); // a second sighting counts nothing more
      await new Promise((r) => setTimeout(r, 20));
      expect(mocks.recordAdImpression.mock.calls.map((c) => c[0]).sort()).toEqual([7, 8]);
      expect(mocks.recordAdImpression.mock.calls.every((c) => c[1] === "dashboard")).toBe(true);
    } finally {
      global.IntersectionObserver = original;
    }
  });

  it("counts at once where the browser has no IntersectionObserver", async () => {
    // simulate an old browser that has no IntersectionObserver
    (global as { IntersectionObserver?: unknown }).IntersectionObserver = undefined;
    try {
      mocks.fetchAds.mockResolvedValue(two);
      wrap();
      await screen.findAllByTestId("ad-card");
      await new Promise((r) => setTimeout(r, 20));
      expect(mocks.recordAdImpression).toHaveBeenCalledTimes(2);
    } finally {
      global.IntersectionObserver = original;
    }
  });
});

/** The owner's rule: never inside a CV, an interview, coding practice, an assessment or Rashid's chat. */
describe("where AdSlot may be used", () => {
  const SRC = join(__dirname, "..", "..", "..");
  const ALLOWED = ["pages/Dashboard.tsx", "pages/ForYou.tsx", "pages/Jobs.tsx", "pages/JobDetail.tsx"];

  function walk(dir: string, out: string[] = []): string[] {
    for (const name of readdirSync(dir)) {
      const full = join(dir, name);
      if (statSync(full).isDirectory()) {
        if (name !== "__tests__" && name !== "node_modules") walk(full, out);
      } else if (/\.(tsx?|jsx?)$/.test(name)) {
        out.push(full);
      }
    }
    return out;
  }

  it("is imported by the four allowed pages and nothing else", () => {
    const users = walk(SRC)
      .filter((f) => /components\/ads\/AdSlot|\.\/AdSlot["']/.test(readFileSync(f, "utf8")) && !f.endsWith("AdSlot.tsx"))
      .map((f) => relative(SRC, f).split("\\").join("/"))
      .sort();
    expect(users).toEqual([...ALLOWED].sort());
  });

  it("never shows ads in the CV, interview, coding practice, assessment or Rashid files", () => {
    const forbidden = /(resume|cv|interview|coding|assessment|rashid|apply)/i;
    const offenders = walk(SRC).filter(
      (f) => forbidden.test(relative(SRC, f)) && /<AdSlot\b/.test(readFileSync(f, "utf8")),
    );
    expect(offenders).toEqual([]);
  });

  it("limits its places to the four allowed ones", () => {
    const text = readFileSync(join(SRC, "services", "ads.ts"), "utf8");
    expect(text).toMatch(/type AdSurface = "dashboard" \| "for_you" \| "jobs_list" \| "job_detail";/);
  });
});
