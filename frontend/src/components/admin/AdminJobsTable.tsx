import { useState, useMemo, useEffect } from "react";
import {
  useReactTable, getCoreRowModel,
  flexRender,
  createColumnHelper, type SortingState, type ColumnFiltersState, type RowSelectionState,
} from "@tanstack/react-table";
import { Link } from "react-router-dom";
import { ArrowUpDown, ArrowUp, ArrowDown, CheckCircle, XCircle, Eye, History, Trash2, MoreHorizontal, Loader2 } from "lucide-react";
import { ReasonDialog, num } from "@/pages/admin/modules/common";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger, DropdownMenuSeparator } from "@/components/ui/dropdown-menu";
import { Card } from "@/components/ui/card";
import { BulkActionsBar, AnimatedStatusBadge } from "@/components/admin/AdminMotion";
import { useTheme } from "@/hooks/use-theme";
import { fetchJobs, type Job } from "@/services/jobs";
import { adminDeleteJob, adminPublishJob, adminArchiveJob, adminBulkModerateJobs } from "@/services/admin";
import { useToast } from "@/hooks/use-toast";
import { formatDate } from "@/lib/format";

const columnHelper = createColumnHelper<Job>();

export function AdminJobsTable({ search = "", onHistory }: { search?: string; onHistory?: (job: Job) => void } = {}) {
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const { toast } = useToast();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(true);
  const [sorting, setSorting] = useState<SortingState>([]);
  const [columnFilters, setColumnFilters] = useState<ColumnFiltersState>([]);
  const [rowSelection, setRowSelection] = useState<RowSelectionState>({});
  const [globalFilter, setGlobalFilter] = useState("");

  // P01: page, sort and search run on the server (GET /jobs/ ?page &page_size &ordering &q), not in the browser.
  const PAGE_SIZE = 10;
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const ordering = sorting[0] ? `${sorting[0].desc ? "-" : ""}${sorting[0].id}` : "-posted_at";

  const [bulk, setBulk] = useState<"approve" | "reject" | null>(null);

  const confirmBulk = async (reason: string) => {
    if (!bulk) return;
    const ids = Object.keys(rowSelection).map(Number);
    const res = await adminBulkModerateJobs(bulk, ids, reason);
    toast({ title: isAr ? `تم تحديث ${num(res.updated, isAr)} وظيفة` : `${res.updated} job(s) updated` });
    setRowSelection({});
    await load();
  };

  const load = async () => {
    setLoading(true);
    try {
      const res = await fetchJobs({ page, page_size: PAGE_SIZE, ordering, ...(globalFilter ? { q: globalFilter } : {}) });
      setJobs(res.results ?? []);
      setTotal(res.count ?? 0);
      setTotalPages(res.total_pages ?? 1);
    } catch { setJobs([]); setTotal(0); setTotalPages(1); }
    finally { setLoading(false); }
  };

  useEffect(() => { load(); }, [page, ordering, globalFilter]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setGlobalFilter(search); setPage(1); }, [search]);

  const handleDelete = async (slug: string) => {
    try {
      await adminArchiveJob(slug);
      toast({ title: isAr ? "تمت أرشفة الوظيفة" : "Job archived" });
      load();
    } catch { toast({ title: isAr ? "فشل التنفيذ" : "Failed", variant: "destructive" }); }
  };

  const handlePublish = async (slug: string) => {
    try {
      await adminPublishJob(slug);
      toast({ title: isAr ? "تم نشر الوظيفة" : "Job published" });
      load();
    } catch { toast({ title: isAr ? "فشل التنفيذ" : "Failed", variant: "destructive" }); }
  };

  const columns = useMemo(() => [
    columnHelper.display({
      id: "select",
      header: ({ table }) => (
        <Checkbox checked={table.getIsAllPageRowsSelected()}
          onCheckedChange={(v) => table.toggleAllPageRowsSelected(!!v)} aria-label={isAr ? "تحديد الكل" : "Select all"} />
      ),
      cell: ({ row }) => (
        <Checkbox checked={row.getIsSelected()}
          onCheckedChange={(v) => row.toggleSelected(!!v)} aria-label={isAr ? "تحديد الصف" : "Select row"} />
      ),
      size: 40,
    }),
    columnHelper.accessor("title", {
      header: ({ column }) => (
        <Button variant="ghost" size="sm" className="gap-1 -ms-3 text-caption font-medium"
          onClick={() => column.toggleSorting()}>
          {isAr ? "العنوان" : "Title"}
          {column.getIsSorted() === "asc" ? <ArrowUp className="h-3 w-3" /> :
           column.getIsSorted() === "desc" ? <ArrowDown className="h-3 w-3" /> :
           <ArrowUpDown className="h-3 w-3 opacity-40" />}
        </Button>
      ),
      cell: ({ row }) => (
        <Link to={`/app/jobs/${row.original.slug}`}
          className="font-medium hover:text-primary transition-colors">
          {row.original.title}
        </Link>
      ),
    }),
    columnHelper.accessor("company_name", {
      header: () => <span className="hidden md:inline">{isAr ? "الشركة" : "Company"}</span>,
      cell: ({ getValue }) => (
        <span className="hidden md:inline text-muted-foreground">{getValue()}</span>
      ),
    }),
    columnHelper.accessor("source_name", {
      header: () => <span className="hidden lg:inline">{isAr ? "المصدر" : "Source"}</span>,
      cell: ({ row }) => (
        <span className="hidden lg:flex items-center gap-1.5">
          {row.original.source_logo && <img src={row.original.source_logo} alt="" className="h-4 w-4 rounded" />}
          {row.original.source_name}
        </span>
      ),
    }),
    columnHelper.accessor("status", {
      header: () => <span>{isAr ? "الحالة" : "Status"}</span>,
      cell: ({ getValue }) => {
        const s = getValue();
        return (
          <AnimatedStatusBadge
            status={s === "active" ? "active" : s === "pending" ? "pending" : "expired"}
            label={s === "active" ? (isAr ? "نشطة" : "Active") : s === "pending" ? (isAr ? "قيد المراجعة" : "Pending") : (isAr ? "مؤرشفة" : "Archived")}
          />
        );
      },
    }),
    columnHelper.accessor("posted_at", {
      header: ({ column }) => (
        <Button variant="ghost" size="sm"
          className="gap-1 -ms-3 text-caption font-medium hidden sm:inline-flex"
          onClick={() => column.toggleSorting()}>
          {isAr ? "التاريخ" : "Date"}
          {column.getIsSorted() === "asc" ? <ArrowUp className="h-3 w-3" /> :
           column.getIsSorted() === "desc" ? <ArrowDown className="h-3 w-3" /> :
           <ArrowUpDown className="h-3 w-3 opacity-40" />}
        </Button>
      ),
      cell: ({ getValue }) => (
        <span className="hidden sm:inline text-muted-foreground">
          {formatDate(getValue(), isAr)}
        </span>
      ),
    }),
    columnHelper.display({
      id: "actions",
      size: 40,
      cell: ({ row }) => (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon" className="h-7 w-7" aria-label={isAr ? "خيارات أخرى" : "More options"}>
              <MoreHorizontal className="h-3.5 w-3.5" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem className="gap-2" asChild>
              <Link to={`/app/jobs/${row.original.slug}`}>
                <Eye className="h-3.5 w-3.5" /> {isAr ? "عرض" : "View"}
              </Link>
            </DropdownMenuItem>
            <DropdownMenuItem className="gap-2" onClick={() => handlePublish(row.original.slug)}>
              <CheckCircle className="h-3.5 w-3.5" /> {isAr ? "نشر" : "Publish"}
            </DropdownMenuItem>
            {onHistory && (
              <DropdownMenuItem className="gap-2" onClick={() => onHistory(row.original)}>
                <History className="h-3.5 w-3.5" /> {isAr ? "السجل" : "History"}
              </DropdownMenuItem>
            )}
            <DropdownMenuSeparator />
            <DropdownMenuItem className="gap-2 text-destructive" onClick={() => handleDelete(row.original.slug)}>
              <Trash2 className="h-3.5 w-3.5" /> {isAr ? "أرشفة" : "Archive"}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      ),
    }),
  ], [isAr]);

  const table = useReactTable({
    data: jobs,
    getRowId: (j) => String(j.id),
    columns,
    state: { sorting, columnFilters, rowSelection, globalFilter },
    manualPagination: true,
    manualSorting: true,
    manualFiltering: true,
    pageCount: totalPages,
    onSortingChange: (u) => { setSorting(u); setPage(1); },
    onColumnFiltersChange: setColumnFilters,
    onRowSelectionChange: setRowSelection,
    onGlobalFilterChange: setGlobalFilter,
    getCoreRowModel: getCoreRowModel(),

  });

  const selectedCount = Object.keys(rowSelection).length;

  if (loading) return (
    <div className="flex justify-center py-12">
      <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
    </div>
  );

  return (
    <div className="space-y-4">
      <BulkActionsBar visible={selectedCount > 0}>
        <Card className="border-primary/20">
          <div className="p-3 flex items-center gap-3">
            <span className="text-caption font-medium">{selectedCount} {isAr ? "محدد" : "selected"}</span>
            <Button size="sm" variant="outline" className="rounded-lg text-caption gap-1" onClick={() => setBulk("approve")}>
              <CheckCircle className="h-3 w-3" /> {isAr ? "موافقة" : "Approve"}
            </Button>
            <Button size="sm" variant="outline" className="rounded-lg text-caption gap-1 text-destructive" onClick={() => setBulk("reject")}>
              <XCircle className="h-3 w-3" /> {isAr ? "رفض" : "Reject"}
            </Button>
            <Button size="sm" variant="ghost" className="text-caption ms-auto" onClick={() => setRowSelection({})}>
              {isAr ? "إلغاء" : "Clear"}
            </Button>
          </div>
        </Card>
      </BulkActionsBar>
      <ReasonDialog
        open={bulk !== null}
        title={bulk === "approve"
          ? (isAr ? `الموافقة على ${num(selectedCount, isAr)} وظيفة` : `Approve ${selectedCount} job(s)`)
          : (isAr ? `رفض ${num(selectedCount, isAr)} وظيفة` : `Reject ${selectedCount} job(s)`)}
        effect={bulk === "approve"
          ? (isAr ? "ستصبح الوظائف المحددة نشطة ومرئية." : "The selected jobs become active and visible.")
          : (isAr ? "ستُؤرشف الوظائف المحددة وتُخفى." : "The selected jobs are archived and hidden.")}
        confirmLabel={isAr ? "تأكيد" : "Confirm"}
        onClose={() => setBulk(null)}
        onConfirm={confirmBulk}
      />

      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-caption">
            <thead>
              {table.getHeaderGroups().map((hg) => (
                <tr key={hg.id} className="border-b bg-surface-2">
                  {hg.headers.map((header) => (
                    <th key={header.id} className="p-3 text-start">
                      {header.isPlaceholder ? null : flexRender(header.column.columnDef.header, header.getContext())}
                    </th>
                  ))}
                </tr>
              ))}
            </thead>
            <tbody>
              {table.getRowModel().rows.map((row) => (
                <tr key={row.id}
                  className={`border-b transition-colors duration-150 ${row.getIsSelected() ? "bg-primary-muted/30" : "hover:bg-accent/30"}`}>
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className="p-3">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="p-3 border-t flex items-center justify-between">
          <span className="text-caption text-muted-foreground">
            {num(total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1, isAr)}–{num(Math.min(page * PAGE_SIZE, total), isAr)}{" "}
            {isAr ? "من" : "of"} {num(total, isAr)}
          </span>
          <div className="flex gap-1">
            <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              {isAr ? "السابق" : "Previous"}
            </Button>
            <Button variant="outline" size="sm" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>
              {isAr ? "التالي" : "Next"}
            </Button>
          </div>
        </div>
      </Card>
    </div>
  );
}
