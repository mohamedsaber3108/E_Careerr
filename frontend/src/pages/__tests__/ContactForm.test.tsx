/** The contact form posts to the server (no more mailto-only) and shows each outcome. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const mocks = vi.hoisted(() => ({ send: vi.fn(), lang: "en" }));

vi.mock("@/services/contact", () => ({ sendContactMessage: mocks.send }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/components/Layout", () => ({ Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));

import Contact from "../Contact";

function open(path = "/contact") {
  return render(<MemoryRouter initialEntries={[path]}><Contact /></MemoryRouter>);
}

function fill() {
  fireEvent.change(screen.getByLabelText(/^(Name|الاسم)$/), { target: { value: "Mona Said" } });
  fireEvent.change(screen.getByLabelText(/^(Email|البريد الإلكتروني)$/), { target: { value: "mona@example.test" } });
  fireEvent.change(screen.getByLabelText(/^(Message|الرسالة)$/), { target: { value: "We need a quote for 20 posts." } });
}

describe("Contact form", () => {
  beforeEach(() => {
    mocks.send.mockReset();
    mocks.lang = "en";
  });

  it("sends the fields with the topic key and language, then confirms", async () => {
    mocks.send.mockResolvedValue({ ok: true });
    open();
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("We received your message"));
    expect(mocks.send).toHaveBeenCalledWith({
      name: "Mona Said", email: "mona@example.test", topic: "general", message: "We need a quote for 20 posts.", locale: "en", website: "",
    });
  });

  it("opens on Request a quote when asked", async () => {
    mocks.send.mockResolvedValue({ ok: true });
    open("/contact?topic=quote");
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));
    await waitFor(() => expect(mocks.send).toHaveBeenCalled());
    expect(mocks.send.mock.calls[0][0].topic).toBe("quote");
  });

  it("shows the server's field errors next to the fields", async () => {
    mocks.send.mockResolvedValue({ ok: false, kind: "invalid", fields: { email: ["Enter a valid email address."] } });
    open();
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveAttribute("aria-invalid", "true");
  });

  it("says so when throttled or unavailable and offers the mail app as a fallback", async () => {
    mocks.send.mockResolvedValue({ ok: false, kind: "throttled" });
    open();
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Try again later");
    expect(screen.getByRole("link", { name: /Open your email app/ }).getAttribute("href")).toMatch(/^mailto:support@usamif\.com\?/);
  });

  it("keeps the honeypot out of the way of real visitors", () => {
    open();
    const trap = document.getElementById("c-website")!;
    expect(trap.closest("[aria-hidden='true']")).not.toBeNull();
    expect(trap).toHaveAttribute("tabindex", "-1");
  });

  it("works in Arabic", async () => {
    mocks.lang = "ar";
    mocks.send.mockResolvedValue({ ok: true });
    open();
    fill();
    fireEvent.click(screen.getByRole("button", { name: "إرسال" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("وصلتنا رسالتك"));
    expect(mocks.send.mock.calls[0][0].locale).toBe("ar");
  });

  it("makes no service-level promise it cannot keep", () => {
    open();
    expect(document.body.textContent).not.toMatch(/within one business day|usually reply/i);
  });
});
