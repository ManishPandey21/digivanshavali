import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { useMe } from "./auth";
import { ApiError, api } from "../client";
import type { components } from "../schema";

export type TableItem = components["schemas"]["TableItemOut"];
export type TableDetail = components["schemas"]["TableDetailOut"];
export type TableColumn = components["schemas"]["ColumnOut"];
export type Cell = string | number | boolean | null;
export type Row = Record<string, Cell>;

/** A refusal is an answer, not a fault to try again. */
const retry = (count: number, error: unknown) => !(error instanceof ApiError && error.status < 500) && count < 2;

/** Who may come in, and to what: a holder of master_data.admin alone sees the suggestion lists only. */
export const useSystemSession = () => {
  const held = useMe().data?.platform_capabilities ?? [];
  const listsOnly = held.includes("master_data.admin") && !held.includes("system.read");
  const query = useQuery({
    queryKey: ["sysadmin", "session", listsOnly],
    queryFn: ({ signal }) => api.get<unknown>(listsOnly ? "/admin/master-data/session" : "/admin/system/session", undefined, signal),
    staleTime: 60_000,
    retry,
  });
  return { ...query, listsOnly };
};

export const useDataTables = () =>
  useQuery({
    queryKey: ["sysadmin", "tables"],
    queryFn: ({ signal }) => api.get<components["schemas"]["TableListOut"]>("/admin/system/tables", undefined, signal),
    staleTime: 60_000,
    retry,
  });

export const useDataTable = (name: string) =>
  useQuery({
    queryKey: ["sysadmin", "table", name],
    queryFn: ({ signal }) => api.get<TableDetail>(`/admin/system/tables/${encodeURIComponent(name)}`, undefined, signal),
    staleTime: 60_000,
    retry,
  });

/** One page of rows. Each request is recorded on the server, so none is made just for coming back to the tab. */
export const useTableRows = (name: string, q: string, where: string[], cursor: string | undefined) =>
  useQuery({
    queryKey: ["sysadmin", "rows", name, q, where, cursor],
    queryFn: ({ signal }) =>
      api.get<{ items: Row[]; next_cursor: string | null }>(`/admin/system/tables/${encodeURIComponent(name)}/rows`, { q: q || undefined, where, cursor }, signal),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    retry,
  });

/** One account by its full address. A POST, so the address never stands in a URL, a log or the history. */
export const useLookUpAccount = () =>
  useMutation({ mutationFn: (email: string) => api.post<components["schemas"]["AccountOut"]>("/admin/system/accounts/lookup", { email }), gcTime: 0 });

export const useActivity = (administrator: string, days: number, cursor: string | undefined) =>
  useQuery({
    queryKey: ["sysadmin", "activity", administrator, days, cursor],
    queryFn: ({ signal }) => api.get<components["schemas"]["ActivityPageOut"]>("/admin/system/activity", { administrator: administrator || undefined, days, cursor }, signal),
    placeholderData: keepPreviousData,
    staleTime: 0,
    retry,
  });

export type HealthPart = components["schemas"]["PartOut"];
/** How every part of the system is doing now; asked again each time the page is opened. */
export const useSystemHealth = () =>
  useQuery({ queryKey: ["sysadmin", "health"], queryFn: ({ signal }) => api.get<components["schemas"]["HealthOut"]>("/admin/system/health", undefined, signal), staleTime: 0, retry });

export type Reach = components["schemas"]["ReachOut"];
export const useReach = () =>
  useQuery({ queryKey: ["sysadmin", "reach"], queryFn: ({ signal }) => api.get<Reach>("/admin/system/reach", undefined, signal), retry });

export type SuggestionList = components["schemas"]["ListOut"];
export type SuggestionTerm = components["schemas"]["ListTermOut"];
export const useSuggestionLists = () =>
  useQuery({ queryKey: ["sysadmin", "lists"], queryFn: ({ signal }) => api.get<components["schemas"]["ListsOut"]>("/admin/system/lists", undefined, signal), retry });

export const useSuggestionList = (key: string) =>
  useQuery({ queryKey: ["sysadmin", "lists", key], queryFn: ({ signal }) => api.get<components["schemas"]["ListDetailOut"]>(`/admin/system/lists/${encodeURIComponent(key)}`, undefined, signal), retry });
