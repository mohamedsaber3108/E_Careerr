/** SHC-06: ErrorState, StaleState, NoPermissionState, QueryState and ChartWithTable, in English and Arabic. */
import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { I18nextProvider } from "react-i18next";
import i18n from "i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { ApiError } from "@/services/client";
import { ErrorState } from "../ErrorState";
import { StaleState } from "../StaleState";
import { NoPermissionState } from "../NoPermissionState";
import { QueryState, QueryStateResult } from "../QueryState";
import { ChartWithTable } from "../ChartWithTable";

const inst = (lng: "en" | "ar") => {
  const i = i18n.createInstance();
  i.init({ lng, resources: { en: { translation: en }, ar: { translation: ar } }, interpolation: { escapeValue: false } });
  return i;
};
const wrap = (ui: React.ReactNode, lng: "en" | "ar" = "en") => render(<I18nextProvider i18n={inst(lng)}>{ui}</I18nextProvider>);

const result = <T,>(over: Partial<QueryStateResult<T>>): QueryStateResult<T> => ({
  data: undefined, error: null, isPending: false, isError: false, isFetching: false, dataUpdatedAt: 0, refetch: vi.fn(), ...over,
});

describe("ErrorState", () => {
  it("calls the refetch prop from Retry (en)", () => {
    const retry = vi.fn();
    wrap(<ErrorState onRetry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent(en.states.errorTitle);
    fireEvent.click(screen.getByRole("button", { name: en.states.retry }));
    expect(retry).toHaveBeenCalledTimes(1);
  });
  it("renders in Arabic, and has no button without onRetry", () => {
    wrap(<ErrorState />, "ar");
    expect(screen.getByText(ar.states.errorTitle)).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("disables Retry while retrying", () => {
    wrap(<ErrorState onRetry={vi.fn()} retrying />);
    expect(screen.getByRole("button", { name: en.states.retry })).toBeDisabled();
  });
});

describe("StaleState", () => {
  it("shows the last updated time and refreshes", () => {
    const refresh = vi.fn();
    wrap(<StaleState updatedAt={Date.UTC(2026, 11, 9, 10, 30)} onRefresh={refresh} />);
    expect(screen.getByTestId("stale-state").textContent).toMatch(/Last updated .*2026/);
    fireEvent.click(screen.getByRole("button", { name: en.states.refresh }));
    expect(refresh).toHaveBeenCalledTimes(1);
  });
  it("renders in Arabic", () => {
    wrap(<StaleState updatedAt={Date.UTC(2026, 11, 9, 10, 30)} failed onRefresh={vi.fn()} />, "ar");
    expect(screen.getByTestId("stale-state").textContent).toContain("تعذّر تحديث هذه البيانات");
    expect(screen.getByRole("button", { name: ar.states.refresh })).toBeInTheDocument();
  });
});

describe("NoPermissionState", () => {
  it("renders in English and Arabic with no retry", () => {
    const { unmount } = wrap(<NoPermissionState />);
    expect(screen.getByText(en.states.noPermissionTitle)).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
    unmount();
    wrap(<NoPermissionState />, "ar");
    expect(screen.getByText(ar.states.noPermissionTitle)).toBeInTheDocument();
  });
});

describe("QueryState", () => {
  const show = (d: number[]) => <p data-testid="data">{d.length} items</p>;

  it("shows loading while there is no data", () => {
    wrap(<QueryState query={result<number[]>({ isPending: true, isFetching: true })}>{show}</QueryState>);
    expect(screen.getByRole("status")).toHaveTextContent(en.states.loading);
  });
  it("shows empty for an empty list", () => {
    wrap(<QueryState query={result<number[]>({ data: [] })}>{show}</QueryState>);
    expect(screen.getByTestId("empty-state")).toBeInTheDocument();
  });
  it("shows error with a working Retry and never calls children", () => {
    const refetch = vi.fn();
    const children = vi.fn(show);
    wrap(<QueryState query={result<number[]>({ isError: true, error: new ApiError("boom", 500), refetch })}>{children}</QueryState>);
    expect(children).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: en.states.retry }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });
  it.each([401, 403])("shows no-permission for %i", (status) => {
    wrap(<QueryState query={result<number[]>({ isError: true, error: new ApiError("no", status) })}>{show}</QueryState>);
    expect(screen.getByTestId("no-permission-state")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("keeps old data and shows the stale banner when a refresh failed", () => {
    wrap(<QueryState query={result<number[]>({ data: [1, 2], isError: true, error: new ApiError("x", 500), dataUpdatedAt: Date.UTC(2026, 11, 9) })}>{show}</QueryState>);
    expect(screen.getByTestId("data")).toHaveTextContent("2 items");
    expect(screen.getByTestId("stale-state")).toBeInTheDocument();
  });
  it("shows the stale banner for old data when staleAfterMs passed", () => {
    wrap(<QueryState staleAfterMs={1000} query={result<number[]>({ data: [1], dataUpdatedAt: Date.now() - 5000 })}>{show}</QueryState>);
    expect(screen.getByTestId("stale-state")).toBeInTheDocument();
  });
  it("renders data with no banner when fresh; a zero is data, not an error", () => {
    wrap(<QueryState isEmpty={() => false} query={result<number>({ data: 0, dataUpdatedAt: Date.now() })}>{(n) => <p data-testid="n">{n}</p>}</QueryState>);
    expect(screen.getByTestId("n")).toHaveTextContent("0");
    expect(screen.queryByTestId("stale-state")).toBeNull();
  });
  it("renders the error in Arabic", () => {
    wrap(<QueryState query={result<number[]>({ isError: true, error: new Error("x") })}>{show}</QueryState>, "ar");
    expect(screen.getByText(ar.states.errorTitle)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: ar.states.retry })).toBeInTheDocument();
  });
  it("works with a real useQuery that fails with 403", async () => {
    const Probe = () => {
      const q = useQuery({ queryKey: ["p"], queryFn: () => Promise.reject(new ApiError("no", 403)), retry: false });
      return <QueryState query={q}>{show}</QueryState>;
    };
    wrap(
      <QueryClientProvider client={new QueryClient()}>
        <Probe />
      </QueryClientProvider>,
    );
    expect(await screen.findByTestId("no-permission-state")).toBeInTheDocument();
  });
});

describe("ChartWithTable", () => {
  const data = [{ month: "Jan", n: 3 }, { month: "Feb", n: 5 }];
  const columns = [{ key: "month" as const, header: "Month" }, { key: "n" as const, header: "Count" }];

  it("toggles from the chart to a table of the same rows", () => {
    wrap(
      <ChartWithTable title="Applications" data={data} columns={columns}>
        <div data-testid="chart" />
      </ChartWithTable>,
    );
    expect(screen.getByTestId("chart")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: new RegExp(en.states.tableView) }));
    expect(screen.queryByTestId("chart")).toBeNull();
    const table = screen.getByRole("table", { name: "Applications" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Month", "Count"]);
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(within(table).getByText("5")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: new RegExp(en.states.tableView) })).toHaveAttribute("aria-pressed", "true");
  });
  it("labels the toggle in Arabic", () => {
    wrap(
      <ChartWithTable title="الطلبات" data={data} columns={columns} defaultView="table">
        <div />
      </ChartWithTable>,
      "ar",
    );
    expect(screen.getByRole("button", { name: new RegExp(ar.states.chartView) })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "الطلبات" })).toBeInTheDocument();
  });
});
