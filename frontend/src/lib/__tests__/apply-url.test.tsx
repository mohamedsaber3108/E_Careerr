import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { applyHref } from "@/lib/apply-url";
import { DirectApplyText } from "@/components/DirectApplyBadge";

const listing = "https://board.example/listing/42";
const employer = "https://acme.example/careers/42";

describe("applyHref (O19-8.2)", () => {
  it("goes to the verified employer page", () => {
    expect(applyHref({ apply_url_verified: true, direct_apply_url: employer, source_url: listing })).toBe(employer);
  });

  it("never uses an unverified employer URL", () => {
    expect(applyHref({ apply_url_verified: false, direct_apply_url: employer, source_url: listing })).toBeNull();
  });

  it("gives no link when the verified URL is empty", () => {
    expect(applyHref({ apply_url_verified: true, direct_apply_url: "", source_url: listing })).toBeNull();
  });
});

describe("DirectApplyText labels", () => {
  it("speaks Arabic on Arabic pages", () => {
    render(<DirectApplyText isVerified isAr />);
    expect(screen.getByText("قدّم مباشرة في موقع الشركة")).toBeInTheDocument();
  });

  it("says not verified, never direct, when not verified", () => {
    render(<DirectApplyText isVerified={false} isAr />);
    expect(screen.getByText("لسه ما اتحققناش من رابط التقديم")).toBeInTheDocument();
  });
});
