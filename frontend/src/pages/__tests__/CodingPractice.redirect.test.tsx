import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "@/hooks/use-theme";
import { MemoryRouter, Route, Routes } from "react-router-dom";

// Signed out: the page must redirect with <Navigate>, not call navigate() while rendering.
vi.mock("@/hooks/use-auth", () => ({
  useAuth: () => ({ user: null, isAuthenticated: false, isLoading: false }),
}));

import Page from "../CodingPractice";

describe("CodingPractice signed out", () => {
  it("redirects to /login once, without a render loop", () => {
    render(
      <QueryClientProvider client={new QueryClient()}><ThemeProvider><MemoryRouter initialEntries={["/app/coding-practice"]}>
        <Routes>
          <Route path="/app/coding-practice" element={<Page />} />
          <Route path="/login" element={<div>login screen</div>} />
        </Routes>
      </MemoryRouter></ThemeProvider></QueryClientProvider>,
    );
    expect(screen.getByText("login screen")).toBeTruthy();
  });
});
