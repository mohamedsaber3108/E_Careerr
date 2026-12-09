import { ReactNode, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { BarChart3, Table2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

export interface ChartColumn<Row> {
  key: keyof Row & string;
  header: string;
  /** Format a cell. Default: the value as text. */
  format?: (value: Row[keyof Row & string], row: Row) => ReactNode;
}

export interface ChartWithTableProps<Row> {
  /** Names the chart and the table. Required for screen readers. */
  title: string;
  data: Row[];
  columns: ChartColumn<Row>[];
  /** The recharts chart (inside a ChartContainer). Gets the same `data` the table shows. */
  children: ReactNode;
  defaultView?: "chart" | "table";
}

/** A chart with a toggle to an accessible table of the same rows. */
export function ChartWithTable<Row extends object>({ title, data, columns, children, defaultView = "chart" }: ChartWithTableProps<Row>) {
  const { t } = useTranslation();
  const [view, setView] = useState<"chart" | "table">(defaultView);
  const id = useId();
  return (
    <figure className="w-full" aria-label={title}>
      <div className="mb-2 flex items-center justify-between gap-2">
        <figcaption className="text-sm font-medium">{title}</figcaption>
        <div role="group" aria-label={t("states.viewAs")} className="flex gap-1">
          <Button type="button" size="sm" variant={view === "chart" ? "secondary" : "ghost"} aria-pressed={view === "chart"} aria-controls={id} onClick={() => setView("chart")}>
            <BarChart3 className="me-2 h-4 w-4" aria-hidden="true" />
            {t("states.chartView")}
          </Button>
          <Button type="button" size="sm" variant={view === "table" ? "secondary" : "ghost"} aria-pressed={view === "table"} aria-controls={id} onClick={() => setView("table")}>
            <Table2 className="me-2 h-4 w-4" aria-hidden="true" />
            {t("states.tableView")}
          </Button>
        </div>
      </div>
      <div id={id}>
        {view === "chart" ? (
          children
        ) : (
          <Table>
            <TableCaption className="sr-only">{title}</TableCaption>
            <TableHeader>
              <TableRow>
                {columns.map((c) => (
                  <TableHead key={c.key} scope="col" className="text-start">
                    {c.header}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((row, i) => (
                <TableRow key={i}>
                  {columns.map((c, j) => {
                    const v = (row as Row)[c.key as keyof Row] as Row[keyof Row & string];
                    return j === 0 ? (
                      <TableHead key={c.key} scope="row" className="text-start font-medium">
                        {c.format ? c.format(v, row) : String(v ?? "")}
                      </TableHead>
                    ) : (
                      <TableCell key={c.key} className="text-start">
                        {c.format ? c.format(v, row) : String(v ?? "")}
                      </TableCell>
                    );
                  })}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </div>
    </figure>
  );
}
