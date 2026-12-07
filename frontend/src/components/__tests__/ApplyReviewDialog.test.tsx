import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  apiRequest: vi.fn(),
  logApplyClick: vi.fn(),
  auth: { isAuthenticated: true },
}));
vi.mock("@/services/client", () => ({
  apiRequest: mocks.apiRequest,
  getAccessToken: () => (mocks.auth.isAuthenticated ? "token" : null),
}));
vi.mock("@/services/jobs", () => ({ logApplyClick: mocks.logApplyClick }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));

import { ApplyNowButton } from "../ApplyNowButton";

const HREF = "https://boards.greenhouse.io/acme/jobs/1";
const CVS = [{ uuid: "cv-1", title: "Backend CV" }, { uuid: "cv-2", title: "Data CV" }];
const review = (assistedApply = true) => ({ slug: "job-1", uuid: "uuid-1", title: "Engineer", assistedApply });

function renderButton(props: Partial<React.ComponentProps<typeof ApplyNowButton>> = {}) {
  const onClick = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ApplyNowButton href={HREF} canApplyDirect onClick={onClick} review={review()} {...props} />
    </QueryClientProvider>,
  );
  return onClick;
}

describe("Apply review step", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && (m as any).mockReset());
    mocks.auth.isAuthenticated = true;
    delete document.documentElement.dataset.ecareerExtension;
    mocks.logApplyClick.mockResolvedValue({});
    mocks.apiRequest.mockImplementation(async (path: string) => {
      if (path === "/resume/resumes/") return CVS;
      if (path.startsWith("/career/cover-letter/")) return { content: "Dear team, I am excited." };
      return {};
    });
    vi.spyOn(window, "open").mockImplementation(() => null);
  });

  it("signed in with a CV: opens the review, then the employer page and records the click with the chosen CV", async () => {
    const onClick = renderButton();
    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalledWith("/resume/resumes/"));
    await screen.findByRole("link", { name: /apply now/i });
    await waitFor(() => expect(mocks.apiRequest).toHaveReturned());
    fireEvent.click(screen.getByRole("link", { name: /apply now/i }));
    expect(await screen.findByText("Before you apply")).toBeTruthy();
    expect(window.open).not.toHaveBeenCalled();
    expect(onClick).not.toHaveBeenCalled();
    fireEvent.click(screen.getByLabelText("Data CV"));
    fireEvent.click(screen.getByRole("button", { name: /open the employer page/i }));
    expect(window.open).toHaveBeenCalledWith(HREF, "_blank", "noopener,noreferrer");
    expect(mocks.logApplyClick).toHaveBeenCalledWith("job-1", "external", "cv-2");
  });

  it("says the extension will pre-fill when it is installed, and records the assisted channel", async () => {
    document.documentElement.dataset.ecareerExtension = "1";
    renderButton();
    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 20));
    fireEvent.click(screen.getByRole("link", { name: /apply now/i }));
    expect((await screen.findByTestId("apply-extension-note")).textContent).toMatch(/will pre-fill/i);
    fireEvent.click(screen.getByRole("button", { name: /open the employer page/i }));
    expect(mocks.logApplyClick).toHaveBeenCalledWith("job-1", "assisted", "cv-1");
  });

  it("says to install the extension when it is missing", async () => {
    renderButton();
    await new Promise((r) => setTimeout(r, 20));
    fireEvent.click(screen.getByRole("link", { name: /apply now/i }));
    expect((await screen.findByTestId("apply-extension-note")).textContent).toMatch(/Install the E-Career extension/);
  });

  it("makes a draft cover letter, lets the user copy it", async () => {
    const write = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText: write } });
    renderButton();
    await new Promise((r) => setTimeout(r, 20));
    fireEvent.click(screen.getByRole("link", { name: /apply now/i }));
    fireEvent.click(await screen.findByRole("button", { name: /write a draft cover letter/i }));
    const box = (await screen.findByLabelText(/cover letter/i)) as HTMLTextAreaElement;
    expect(box.value).toBe("Dear team, I am excited.");
    expect(screen.getByText(/draft written by ai/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /copy to clipboard/i }));
    await waitFor(() => expect(write).toHaveBeenCalledWith("Dear team, I am excited."));
  });

  it("keeps the plain link for a visitor", async () => {
    mocks.auth.isAuthenticated = false;
    const onClick = renderButton();
    fireEvent.click(screen.getByRole("link", { name: /apply now/i }));
    expect(screen.queryByText("Before you apply")).toBeNull();
    expect(onClick).toHaveBeenCalled();
    expect(mocks.apiRequest).not.toHaveBeenCalled();
  });

  it("keeps the plain link for a user without a CV", async () => {
    mocks.apiRequest.mockResolvedValue([]);
    const onClick = renderButton();
    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 20));
    fireEvent.click(screen.getByRole("link", { name: /apply now/i }));
    expect(screen.queryByText("Before you apply")).toBeNull();
    expect(onClick).toHaveBeenCalled();
  });

  it("keeps the plain link when assisted_apply is off", async () => {
    const onClick = renderButton({ review: review(false) });
    fireEvent.click(screen.getByRole("link", { name: /apply now/i }));
    expect(screen.queryByText("Before you apply")).toBeNull();
    expect(onClick).toHaveBeenCalled();
    expect(mocks.apiRequest).not.toHaveBeenCalled();
  });
});
