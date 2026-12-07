import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { I18nextProvider } from "react-i18next";
import i18n from "i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

const mocks = vi.hoisted(() => ({
  createJobPosting: vi.fn(),
  updateJobPosting: vi.fn(),
  publishJobPosting: vi.fn(),
  getJobPosting: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("../../../services/employer", () => ({
  createJobPosting: mocks.createJobPosting,
  updateJobPosting: mocks.updateJobPosting,
  publishJobPosting: mocks.publishJobPosting,
  getJobPosting: mocks.getJobPosting,
}));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/components/shells/AppShell", () => ({ AppShell: ({ children }: any) => <div>{children}</div> }));
vi.mock("@/components/BackButton", () => ({ useBack: () => () => {} }));

import JobPostingForm from "../JobPostingForm";
import { applyUrlErrorCode } from "@/lib/apply-method-errors";
import { ApplyMethodSection } from "@/components/employer/ApplyMethodSection";

function renderForm(jobId?: number) {
  // The form's texts come from the translation files (P07), so the test renders with the real ones.
  const inst = i18n.createInstance();
  inst.init({ lng: mocks.lang, resources: { en: { translation: en }, ar: { translation: ar } }, interpolation: { escapeValue: false } });
  return render(
    <I18nextProvider i18n={inst}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter><JobPostingForm jobId={jobId} /></MemoryRouter>
      </QueryClientProvider>
    </I18nextProvider>,
  );
}

function fillBasics() {
  const set = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
  const texts = Array.from(document.querySelectorAll("input[type=text]")) as HTMLInputElement[];
  set(texts[0], "Backend Engineer");  // the title is the first text field in either language
  const textareas = document.querySelectorAll("textarea");
  set(textareas[0] as HTMLElement, "Build APIs");
  set(textareas[1] as HTMLElement, "Python");
  const inputs = Array.from(document.querySelectorAll("input[type=text]")) as HTMLInputElement[];
  set(inputs.find((i) => /cairo|location/i.test(i.placeholder)) ?? inputs[1], "Cairo");
}

describe("JobPostingForm apply method", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && (m as any).mockReset());
    mocks.lang = "en";
    mocks.createJobPosting.mockResolvedValue({ id: 7 });
    mocks.publishJobPosting.mockResolvedValue({});
  });

  it("starts on quick apply with no URL field", () => {
    renderForm();
    expect((screen.getByLabelText(/Quick apply on E-Career/) as HTMLInputElement).checked).toBe(true);
    expect(screen.queryByLabelText(/Application page URL/)).toBeNull();
  });

  it("quick apply saves with apply_method quick and an empty URL", async () => {
    renderForm();
    fillBasics();
    fireEvent.click(screen.getByRole("button", { name: /save as draft/i }));
    await waitFor(() => expect(mocks.createJobPosting).toHaveBeenCalled());
    const sent = mocks.createJobPosting.mock.calls[0][0];
    expect(sent.apply_method).toBe("quick");
    expect(sent.apply_url).toBe("");
  });

  it("external apply needs a URL and says so in English", async () => {
    renderForm();
    fillBasics();
    fireEvent.click(screen.getByLabelText(/Your own application page/));
    fireEvent.click(screen.getByRole("button", { name: /save as draft/i }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Enter the application page URL/);
    expect(mocks.createJobPosting).not.toHaveBeenCalled();
  });

  it("shows the server's aggregator error in Arabic", async () => {
    mocks.lang = "ar";
    mocks.createJobPosting.mockRejectedValue(Object.assign(new Error("[apply_url_aggregator] Job boards ..."), { status: 400 }));
    renderForm();
    fillBasics();
    fireEvent.click(screen.getByLabelText(/صفحة التقديم الخاصة بشركتك/));
    fireEvent.change(screen.getByLabelText(/رابط صفحة التقديم/), { target: { value: "https://www.linkedin.com/jobs/view/1" } });
    fireEvent.click(screen.getByRole("button", { name: /حفظ كمسودة/ }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/LinkedIn/);
    expect(alert.textContent).toMatch(/لا يمكن أن تكون صفحة التقديم/);
  });

  it("sends external with the URL when chosen", async () => {
    renderForm();
    fillBasics();
    fireEvent.click(screen.getByLabelText(/Your own application page/));
    fireEvent.change(screen.getByLabelText(/Application page URL/), { target: { value: "https://acme.com/careers/1" } });
    fireEvent.click(screen.getByRole("button", { name: /save as draft/i }));
    await waitFor(() => expect(mocks.createJobPosting).toHaveBeenCalled());
    expect(mocks.createJobPosting.mock.calls[0][0]).toMatchObject({ apply_method: "external", apply_url: "https://acme.com/careers/1" });
  });

  it("editing an external posting shows its check status", async () => {
    mocks.getJobPosting.mockResolvedValue({
      id: 3, title: "T", description: "d", requirements: "r", employment_type: "full_time", experience_level: "mid",
      remote_type: "onsite", location: "Cairo", salary_currency: "EGP", apply_url: "https://acme.com/careers/1",
      apply_url_status: "pending", custom_form_fields: [],
    });
    renderForm(3);
    expect((await screen.findByTestId("apply-url-status")).textContent).toMatch(/no Apply button until the check passes/);
  });
});

describe("ApplyMethodSection and error codes", () => {
  it.each([
    ["apply_url_required", "Enter the application page URL", "أدخل رابط صفحة التقديم"],
    ["apply_url_invalid", "full web address", "عنواناً كاملاً"],
    ["apply_url_aggregator", "Job boards such as LinkedIn", "لا يمكن أن تكون صفحة التقديم"],
    ["apply_url_not_company_domain", "company's own domain", "نطاق شركتك"],
    ["company_domain_missing", "Add your company website", "أضف موقع شركتك"],
  ] as const)("%s has English and Arabic text", (code, en, ar) => {
    const { unmount } = render(<ApplyMethodSection isAr={false} method="external" url="" errorCode={code} onMethod={() => {}} onUrl={() => {}} />);
    expect(screen.getByRole("alert").textContent).toContain(en);
    unmount();
    render(<ApplyMethodSection isAr method="external" url="" errorCode={code} onMethod={() => {}} onUrl={() => {}} />);
    expect(screen.getByRole("alert").textContent).toContain(ar);
    expect(screen.getByTestId("apply-method-section").getAttribute("dir")).toBe("rtl");
  });

  it("reads the code from an API error message or its data", () => {
    expect(applyUrlErrorCode(new Error("[apply_url_aggregator] x"))).toBe("apply_url_aggregator");
    expect(applyUrlErrorCode({ message: "Bad request", data: { errors: { apply_url: ["[company_domain_missing] y"] } } })).toBe("company_domain_missing");
    expect(applyUrlErrorCode(new Error("boom"))).toBeNull();
    expect(applyUrlErrorCode(null)).toBeNull();
  });

  it("shows the check status for each state", () => {
    for (const [status, text] of [["pending", /Checking the link/], ["verified", /Link verified/], ["failed", /did not pass/]] as const) {
      const { unmount } = render(<ApplyMethodSection isAr={false} method="external" url="u" status={status} onMethod={() => {}} onUrl={() => {}} />);
      expect(screen.getByTestId("apply-url-status").textContent).toMatch(text);
      unmount();
    }
  });
});
