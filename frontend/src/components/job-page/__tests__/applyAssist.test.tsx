import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApplyAssistPanel } from "../ApplyAssistPanel";

const mocks = vi.hoisted(() => ({ apiRequest: vi.fn(), logApplyClick: vi.fn() }));
vi.mock("@/services/client", () => ({ apiRequest: mocks.apiRequest }));
vi.mock("@/services/jobs", () => ({ logApplyClick: mocks.logApplyClick }));

const ext = { uuid: "u1", slug: "j1", can_apply_direct: true, direct_apply_url: "https://acme.example/careers/1" };

describe("apply flows (spec 06 task 4)", () => {
  beforeEach(() => {
    mocks.apiRequest.mockReset();
    mocks.logApplyClick.mockReset().mockResolvedValue({ source_url: null });
  });

  it("on-platform job: Quick Apply opens the form; hidden when the kill switch is off or signed out", () => {
    const open = vi.fn();
    const job = { uuid: "u", slug: "s", on_platform_apply: true, native_quick_apply: true };
    const { rerender } = render(<ApplyAssistPanel job={job} isAr={false} signedIn onQuickApply={open} />);
    fireEvent.click(screen.getByRole("button", { name: /Quick Apply/ }));
    expect(open).toHaveBeenCalledTimes(1);
    rerender(<ApplyAssistPanel job={{ ...job, native_quick_apply: false }} isAr={false} signedIn onQuickApply={open} />);
    expect(screen.queryByTestId("quick-apply")).toBeNull();
    rerender(<ApplyAssistPanel job={job} isAr={false} signedIn={false} onQuickApply={open} />);
    expect(screen.queryByTestId("quick-apply")).toBeNull();
  });

  it("external job: only a link to the verified employer URL, and the click is logged", () => {
    render(<ApplyAssistPanel job={ext} isAr={false} signedIn onQuickApply={() => {}} />);
    const link = screen.getByRole("link", { name: /Open the employer's page/ });
    expect(link).toHaveAttribute("href", ext.direct_apply_url);
    fireEvent.click(link);
    expect(mocks.logApplyClick).toHaveBeenCalledWith("j1", "external");
    expect(screen.getByText("E-Career never submits an application for you.")).toBeInTheDocument();
  });

  it("no Apply link without can_apply_direct", () => {
    const { container } = render(
      <ApplyAssistPanel job={{ ...ext, can_apply_direct: false }} isAr={false} signedIn onQuickApply={() => {}} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("prepare success and refusal", async () => {
    mocks.apiRequest.mockResolvedValueOnce({ apply_url: ext.direct_apply_url, already_applied: false });
    const { unmount } = render(<ApplyAssistPanel job={ext} isAr={false} signedIn onQuickApply={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Prepare my details" }));
    expect(await screen.findByText("Your details are ready.")).toBeInTheDocument();
    unmount();
    mocks.apiRequest.mockRejectedValueOnce(new Error("403"));
    render(<ApplyAssistPanel job={ext} isAr={false} signedIn onQuickApply={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Prepare my details" }));
    await waitFor(() => expect(screen.getByText(/not available right now/)).toBeInTheDocument());
    expect(screen.getByRole("link")).toHaveAttribute("href", ext.direct_apply_url);
  });
});
