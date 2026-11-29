import { describe, it, expect, afterEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter, Routes, Route, Link } from "react-router-dom";
import { BackButton } from "@/components/BackButton";
import { parentRoute } from "@/lib/back-navigation";

function App({ start }: { start: string }) {
  return (
    <MemoryRouter initialEntries={[start]}>
      <Routes>
        <Route path="/a" element={<div><h1>Page A</h1><Link to="/b">go</Link></div>} />
        <Route path="/b" element={<div><h1>Page B</h1><BackButton /></div>} />
        <Route path="/app/jobs" element={<h1>Jobs list</h1>} />
        <Route path="/app/jobs/:id" element={<div><h1>Job 5</h1><BackButton /></div>} />
      </Routes>
    </MemoryRouter>
  );
}

afterEach(() => { document.documentElement.lang = ""; });

describe("BackButton", () => {
  it("goes to the previous in-app page", () => {
    render(<App start="/a" />);
    fireEvent.click(screen.getByText("go"));
    expect(screen.getByRole("heading", { name: "Page B" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /back/i }));
    expect(screen.getByRole("heading", { name: "Page A" })).toBeInTheDocument();
  });

  it("on a deep link goes to the parent route, not out of the site", () => {
    render(<App start="/app/jobs/5" />);
    fireEvent.click(screen.getByRole("button", { name: /back/i }));
    expect(screen.getByRole("heading", { name: "Jobs list" })).toBeInTheDocument();
  });

  it("shows an Arabic label on Arabic pages", () => {
    document.documentElement.lang = "ar";
    render(<App start="/app/jobs/5" />);
    expect(screen.getByRole("button", { name: "رجوع" })).toBeInTheDocument();
  });
});

describe("parentRoute", () => {
  it.each([
    ["/app/jobs/abc", "/app/jobs"],
    ["/app/companies/x", "/app/companies"],
    ["/app/employer/team", "/app/employer/dashboard"],
    ["/legal/privacy", "/legal"],
    ["/app/settings", "/app/dashboard"],
    ["/pricing", "/"],
  ])("%s -> %s", (from, to) => expect(parentRoute(from)).toBe(to));
});
