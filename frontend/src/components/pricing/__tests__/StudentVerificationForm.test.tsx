/** Spec 07 R4: the student proof upload form. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { I18nextProvider } from "react-i18next";
import i18n from "i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

const m = vi.hoisted(() => ({ get: vi.fn(), submit: vi.fn() }));
vi.mock("@/services/student", async (orig) => ({
  ...(await orig<typeof import("@/services/student")>()),
  getMyStudentVerification: m.get, submitStudentVerification: m.submit,
}));

import { StudentVerificationForm } from "../StudentVerificationForm";
import { ApiError } from "@/services/client";

const inst = i18n.createInstance();
inst.init({ lng: "en", resources: { en: { translation: en }, ar: { translation: ar } }, interpolation: { escapeValue: false } });

const wrap = () =>
  render(
    <I18nextProvider i18n={inst}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <StudentVerificationForm />
      </QueryClientProvider>
    </I18nextProvider>,
  );
const file = (name: string, type: string, size = 100) => {
  const f = new File(["x"], name, { type });
  Object.defineProperty(f, "size", { value: size });
  return f;
};
const none = { verification: null, verified: false };

beforeEach(() => { m.get.mockReset(); m.submit.mockReset(); inst.changeLanguage("en"); m.get.mockResolvedValue(none); });

describe("StudentVerificationForm", () => {
  it("shows nothing when the endpoint is off or unreachable", async () => {
    m.get.mockRejectedValue(new Error("404"));
    const { container } = wrap();
    await waitFor(() => expect(m.get).toHaveBeenCalled());
    expect(container.querySelector("section")).toBeNull();
  });

  it("sends the institution and the file, and needs both", async () => {
    m.submit.mockResolvedValue({});
    wrap();
    const send = await screen.findByRole("button", { name: "Send for review" });
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Institution"), { target: { value: "Cairo University" } });
    expect(send).toBeDisabled();
    const pdf = file("card.pdf", "application/pdf");
    fireEvent.change(screen.getByLabelText(/Proof of studying/), { target: { files: [pdf] } });
    expect(send).toBeEnabled();
    fireEvent.click(send);
    await waitFor(() => expect(m.submit).toHaveBeenCalledWith("Cairo University", pdf));
  });

  it("refuses a big or wrong-type file before sending", async () => {
    wrap();
    await screen.findByTestId("student-form");
    fireEvent.change(screen.getByLabelText(/Proof of studying/), { target: { files: [file("big.pdf", "application/pdf", 5 * 1024 * 1024 + 1)] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("larger than 5 MB");
    fireEvent.change(screen.getByLabelText(/Proof of studying/), { target: { files: [file("a.exe", "application/x-msdownload")] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Use a PDF, JPG or PNG file.");
    expect(screen.getByRole("button", { name: "Send for review" })).toBeDisabled();
    expect(m.submit).not.toHaveBeenCalled();
  });

  it("shows the server's reason when it refuses", async () => {
    m.submit.mockRejectedValue(new ApiError("unsupported_type", 415, { errors: { reason: "unsupported_type" } }));
    wrap();
    fireEvent.change(await screen.findByLabelText("Institution"), { target: { value: "AUC" } });
    fireEvent.change(screen.getByLabelText(/Proof of studying/), { target: { files: [file("c.png", "image/png")] } });
    fireEvent.click(screen.getByRole("button", { name: "Send for review" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Use a PDF, JPG or PNG file.");
  });

  it("shows pending, verified and rejected states, and Arabic text", async () => {
    m.get.mockResolvedValue({ verification: { status: "pending" }, verified: false });
    const first = wrap();
    expect(await screen.findByRole("status")).toHaveTextContent("being reviewed");
    first.unmount();
    m.get.mockResolvedValue({ verification: { status: "approved" }, verified: true });
    const second = wrap();
    expect(await screen.findByRole("status")).toHaveTextContent("verified as a student");
    second.unmount();
    inst.changeLanguage("ar");
    m.get.mockResolvedValue({ verification: { status: "rejected", note: "بطاقة غير واضحة" }, verified: false });
    wrap();
    expect(await screen.findByText(/تم رفض طلبك الأخير/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "أرسل للمراجعة" })).toBeInTheDocument();
  });
});
