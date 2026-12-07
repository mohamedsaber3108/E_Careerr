import { describe, expect, it } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { ThemeProvider, useTheme } from "@/hooks/use-theme";
import { toast } from "@/hooks/use-toast";
import { Toaster } from "@/components/ui/toaster";

function Switch() {
  const { toggleLang } = useTheme();
  return <button onClick={toggleLang}>switch</button>;
}

describe("Toaster swipe direction", () => {
  it("follows a language switch without a reload", () => {
    render(
      <ThemeProvider>
        <Switch />
        <Toaster />
      </ThemeProvider>,
    );
    act(() => {
      toast({ title: "Saved" });
    });
    const swipe = () => screen.getByText("Saved").closest("li")?.getAttribute("data-swipe-direction");
    expect(swipe()).toBe("right");
    fireEvent.click(screen.getByText("switch"));
    expect(swipe()).toBe("left");
    fireEvent.click(screen.getByText("switch"));
    expect(swipe()).toBe("right");
  });
});
