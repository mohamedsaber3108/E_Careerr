import { Inbox, Loader2 } from "lucide-react";
import { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { ErrorState } from "./ErrorState";
import { NoPermissionState } from "./NoPermissionState";
import { StaleState } from "./StaleState";
import { StateShell } from "./StateShell";

/** The part of a TanStack Query result that QueryState reads. Any useQuery result fits. */
export interface QueryStateResult<T> {
  data: T | undefined;
  error: unknown;
  isPending: boolean;
  isError: boolean;
  isFetching: boolean;
  dataUpdatedAt: number;
  refetch: () => unknown;
}

export interface QueryStateProps<T> {
  query: QueryStateResult<T>;
  children: (data: T) => ReactNode;
  /** Decides "empty". Default: null/undefined, or an empty array. */
  isEmpty?: (data: T) => boolean;
  loading?: ReactNode;
  empty?: ReactNode;
  /** Show the stale banner when the data is older than this many ms (and the query is not refetching). */
  staleAfterMs?: number;
  compact?: boolean;
}

/** True for 401 and 403 from the API client (ApiError.status in services/client.ts). */
export function isPermissionError(error: unknown): boolean {
  const status = (error as { status?: number } | null)?.status;
  return status === 401 || status === 403;
}

const defaultIsEmpty = (data: unknown) => data == null || (Array.isArray(data) && data.length === 0);

/**
 * One place to decide what a query shows: loading, no-permission (401/403), error with Retry,
 * empty, or the data (with a stale banner when a refresh failed or the data is old).
 * A failed query never reaches `children`, so a failure cannot show up as 0 or an empty list.
 */
export function QueryState<T>({ query, children, isEmpty = defaultIsEmpty, loading, empty, staleAfterMs, compact }: QueryStateProps<T>) {
  const { t } = useTranslation();
  const { data, error, isPending, isError, isFetching, dataUpdatedAt, refetch } = query;
  const hasData = data !== undefined;

  if (isError && isPermissionError(error)) return <NoPermissionState compact={compact} />;

  if (isError && !hasData) return <ErrorState onRetry={refetch} retrying={isFetching} compact={compact} />;

  if (!hasData) {
    return (
      <>
        {loading ?? (
          <div role="status" className="flex items-center justify-center gap-2 py-10 text-muted-foreground">
            <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
            <span className="sr-only">{t("states.loading")}</span>
          </div>
        )}
      </>
    );
  }

  if (isEmpty(data as T)) {
    return (
      <>
        {empty ?? (
          <StateShell testId="empty-state" icon={Inbox} title={t("states.emptyTitle")} description={t("states.emptyDesc")} compact={compact} />
        )}
      </>
    );
  }

  const failed = isError;
  const old = !!staleAfterMs && !isFetching && Date.now() - dataUpdatedAt > staleAfterMs;
  return (
    <>
      {(failed || old) && <StaleState updatedAt={dataUpdatedAt} onRefresh={refetch} refreshing={isFetching} failed={failed} className="mb-3" />}
      {children(data as T)}
    </>
  );
}
