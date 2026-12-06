/** Spec 05 task 2: the knowledge manager lists documents, saves only with a reason and can restore a version. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  getKnowledge: vi.fn(),
  getKnowledgeDoc: vi.fn(),
  createKnowledgeDoc: vi.fn(),
  uploadKnowledgeDoc: vi.fn(),
  updateKnowledgeDoc: vi.fn(),
  restoreKnowledgeVersion: vi.fn(),
  setKnowledgeCollectionActive: vi.fn(),
  buildKnowledge: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/rashidAdmin", () => ({ ...mocks }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import KnowledgeModule from "../modules/KnowledgeModule";
import { MODULES } from "../moduleRegistry";

const doc = (over = {}) => ({
  id: 7, collection: "cv_guides", title: "CV length", language: "en", source_label: "Handbook", source_url: "",
  as_of: null, version: 2, is_active: true, passages: 1, updated_at: "2026-12-05T10:00:00Z",
  content: "One page.", versions: [
    { version: 2, title: "CV length", created_at: "2026-12-05T10:00:00Z", changed_by: "a@x.test" },
    { version: 1, title: "CV length", created_at: "2026-12-04T10:00:00Z", changed_by: "a@x.test" },
  ], ...over,
});
const data = () => ({
  collections: [
    { kind: "cv_guides", title_en: "CV writing guides", title_ar: "أدلة السيرة", is_active: true, documents: [doc()] },
  ],
});
const wrap = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <KnowledgeModule />
    </QueryClientProvider>,
  );

describe("KnowledgeModule", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && (m as any).mockReset());
    mocks.lang = "en";
    mocks.getKnowledge.mockResolvedValue(data());
    mocks.getKnowledgeDoc.mockResolvedValue(doc());
  });

  it("is registered for the content.review permission", () => {
    const m = MODULES.find((x) => x.id === "rashid-kb");
    expect(m?.permission).toBe("content.review");
  });

  it("lists documents and disables one only after a reason", async () => {
    mocks.updateKnowledgeDoc.mockResolvedValue(doc({ is_active: false }));
    wrap();
    await screen.findByText("CV length");
    fireEvent.click(screen.getAllByRole("button", { name: "Disable" })[1]);
    const confirm = await screen.findByRole("button", { name: "Confirm" });
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "outdated advice" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(mocks.updateKnowledgeDoc).toHaveBeenCalledWith(7, { is_active: false }, "outdated advice"));
  });

  it("builds collections from platform data after a reason and shows the counts and built badges", async () => {
    mocks.getKnowledge.mockResolvedValue({ collections: [
      { kind: "company_facts", title_en: "Company facts", title_ar: "معلومات الشركات", is_active: true, documents: [
        doc({ id: 9, collection: "company_facts", title: "Company: Acme", built: true, retired: false,
          source_key: "company:1", source_label: "Company 1 (verified)" }),
        doc({ id: 10, collection: "company_facts", title: "Company: Gone", built: true, retired: true, is_active: false,
          source_key: "company:2" }),
      ] },
    ] });
    mocks.buildKnowledge.mockResolvedValue({ result: { company_facts: { created: 1, updated: 0, unchanged: 3, retired: 1 } } });
    wrap();
    expect(await screen.findByText("from platform data")).toBeInTheDocument();
    expect(screen.getByText("source no longer qualifies")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Build from platform data" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "monthly refresh" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(mocks.buildKnowledge).toHaveBeenCalledWith(null, "monthly refresh"));
    expect(await screen.findByTestId("kb-build-result")).toHaveTextContent("Company facts: 1 new · 0 updated · 3 unchanged · 1 retired");
  });

  it("restores an older version with a reason", async () => {
    mocks.restoreKnowledgeVersion.mockResolvedValue(doc({ version: 3 }));
    wrap();
    fireEvent.click(await screen.findByText("CV length"));
    fireEvent.click(await screen.findByRole("button", { name: "Restore" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "undo bad edit" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(mocks.restoreKnowledgeVersion).toHaveBeenCalledWith(7, 1, "undo bad edit"));
  });

  it("renders Arabic labels", async () => {
    mocks.lang = "ar";
    wrap();
    expect(await screen.findByText("قاعدة معرفة رشيد")).toBeTruthy();
  });
});
