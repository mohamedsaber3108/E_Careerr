import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { applyHref, checkedLabel, verifiedCheckedLabel } from "@/lib/apply-url";
import { DirectApplyText } from "@/components/DirectApplyBadge";

const listing = "https://board.example/listing/42";
const employer = "https://acme.example/careers/42";

describe("applyHref (O19-8.2)", () => {
  it("goes to the verified employer page", () => {
    expect(applyHref({ can_apply_direct: true, apply_url_verified: true, direct_apply_url: employer, source_url: listing })).toBe(employer);
  });

  it("never uses an unverified employer URL", () => {
    expect(applyHref({ apply_url_verified: false, direct_apply_url: employer, source_url: listing })).toBeNull();
  });

  it("gives no link unless the server says can_apply_direct", () => {
    expect(applyHref({ apply_url_verified: true, direct_apply_url: employer })).toBeNull();
    expect(applyHref({ can_apply_direct: false, apply_url_verified: true, direct_apply_url: employer })).toBeNull();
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
    expect(screen.getByText("لم نتحقق من رابط التقديم بعد")).toBeInTheDocument();
  });
});

describe("checkedLabel (O19-8.4)", () => {
  it("says when the apply link was checked, in English", () => {
    const label = checkedLabel("2026-11-28T10:00:00Z", false);
    expect(label).toMatch(/^Apply link checked on /);
    expect(label).toContain("2026");
  });

  it("says it in Arabic on Arabic pages", () => {
    expect(checkedLabel("2026-11-28T10:00:00Z", true)).toMatch(/^تم التحقق من رابط التقديم في /);
  });

  it("gives nothing for a bad date", () => {
    expect(checkedLabel("not a date", false)).toBeNull();
  });
});

describe("verifiedCheckedLabel (O19-8.4)", () => {
  const when = "2026-11-28T10:00:00Z";

  it("gives the label for a verified job with a check date", () => {
    expect(verifiedCheckedLabel({ apply_url_verified: true, direct_apply_url: employer, apply_url_checked_at: when }, false)).toMatch(/^Apply link checked on /);
  });

  it("gives nothing for an unverified job, even with a date", () => {
    expect(verifiedCheckedLabel({ apply_url_verified: false, direct_apply_url: employer, apply_url_checked_at: when }, false)).toBeNull();
  });

  it("gives nothing without a date or without a URL", () => {
    expect(verifiedCheckedLabel({ apply_url_verified: true, direct_apply_url: employer, apply_url_checked_at: null }, false)).toBeNull();
    expect(verifiedCheckedLabel({ apply_url_verified: true, direct_apply_url: "", apply_url_checked_at: when }, false)).toBeNull();
  });
});
