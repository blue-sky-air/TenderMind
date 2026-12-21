"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { MatchStatus, RequirementCategory, RiskSeverity } from "./types";
import { CATEGORY_ORDER, SEVERITY_ORDER, STATUS_ORDER } from "./labels";

export type SortKey = "original" | "risk" | "status" | "category";
export type ReviewFilter = "all" | "unreviewed";
export type FocusFilter = "all" | "high_risk";
export type PageSize = 20 | 50 | 100;

export interface WorkbenchFilterState {
  category: RequirementCategory | "all";
  status: MatchStatus | "all";
  risk: RiskSeverity | "all";
  review: ReviewFilter;
  focus: FocusFilter;
  query: string;
  sort: SortKey;
  page: number;
  pageSize: PageSize;
  selectedId: string | null;
}

export const DEFAULT_FILTER_STATE: WorkbenchFilterState = {
  category: "all",
  status: "all",
  risk: "all",
  review: "all",
  focus: "all",
  query: "",
  sort: "original",
  page: 1,
  pageSize: 20,
  selectedId: null,
};

export const SORT_KEYS: SortKey[] = ["original", "risk", "status", "category"];
export const PAGE_SIZES: PageSize[] = [20, 50, 100];

function parseSearch(search: string): WorkbenchFilterState {
  const params = new URLSearchParams(search);
  const category = params.get("cat");
  const status = params.get("status");
  const risk = params.get("risk");
  const review = params.get("review");
  const focus = params.get("focus");
  const sort = params.get("sort");
  const pageRaw = Number.parseInt(params.get("page") ?? "", 10);
  const pageSizeRaw = Number.parseInt(params.get("pageSize") ?? "", 10);
  const pageSize = PAGE_SIZES.includes(pageSizeRaw as PageSize)
    ? (pageSizeRaw as PageSize)
    : DEFAULT_FILTER_STATE.pageSize;
  return {
    category: CATEGORY_ORDER.includes(category as RequirementCategory)
      ? (category as RequirementCategory)
      : "all",
    status: STATUS_ORDER.includes(status as MatchStatus) ? (status as MatchStatus) : "all",
    risk: SEVERITY_ORDER.includes(risk as RiskSeverity) ? (risk as RiskSeverity) : "all",
    review: review === "unreviewed" ? "unreviewed" : "all",
    focus: focus === "high_risk" ? "high_risk" : "all",
    query: params.get("q") ?? "",
    sort: SORT_KEYS.includes(sort as SortKey) ? (sort as SortKey) : "original",
    page: Number.isFinite(pageRaw) && pageRaw >= 1 ? pageRaw : 1,
    pageSize,
    selectedId: params.get("req"),
  };
}

export function buildSearch(state: WorkbenchFilterState): string {
  const params = new URLSearchParams();
  if (state.query.trim().length > 0) params.set("q", state.query);
  if (state.category !== "all") params.set("cat", state.category);
  if (state.status !== "all") params.set("status", state.status);
  if (state.risk !== "all") params.set("risk", state.risk);
  if (state.review !== "all") params.set("review", state.review);
  if (state.focus !== "all") params.set("focus", state.focus);
  if (state.sort !== "original") params.set("sort", state.sort);
  if (state.page !== 1) params.set("page", String(state.page));
  if (state.pageSize !== 20) params.set("pageSize", String(state.pageSize));
  if (state.selectedId) params.set("req", state.selectedId);
  const query = params.toString();
  return query.length > 0 ? `?${query}` : "";
}

export function useWorkbenchFilterState() {
  const [state, setState] = useState<WorkbenchFilterState>(() =>
    typeof window !== "undefined" ? parseSearch(window.location.search) : DEFAULT_FILTER_STATE,
  );
  const stateRef = useRef(state);
  stateRef.current = state;

  useEffect(() => {
    const handlePopState = () => {
      const next = parseSearch(window.location.search);
      stateRef.current = next;
      setState(next);
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  const update = useCallback((patch: Partial<WorkbenchFilterState>) => {
    const current = stateRef.current;
    const next: WorkbenchFilterState = { ...current, ...patch };
    if (!("page" in patch)) {
      next.page = 1;
    }
    stateRef.current = next;
    setState(next);
    if (typeof window !== "undefined") {
      window.history.replaceState(
        window.history.state,
        "",
        `${window.location.pathname}${buildSearch(next)}${window.location.hash}`,
      );
    }
  }, []);

  const resetFilters = useCallback(() => {
    const current = stateRef.current;
    const next: WorkbenchFilterState = {
      ...DEFAULT_FILTER_STATE,
      selectedId: current.selectedId,
    };
    stateRef.current = next;
    setState(next);
    if (typeof window !== "undefined") {
      window.history.replaceState(
        window.history.state,
        "",
        `${window.location.pathname}${buildSearch(next)}${window.location.hash}`,
      );
    }
  }, []);

  return { state, update, resetFilters };
}
