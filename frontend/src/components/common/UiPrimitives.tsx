import { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, ArrowUpDown, Search, X } from "lucide-react";
import { classNames } from "../../utils/format";

export type BadgeTone = "primary" | "secondary" | "success" | "warning" | "danger" | "neutral";

const TONE_MAP: Record<BadgeTone, string> = {
  primary: "bg-primary-container text-on-primary-container",
  secondary: "bg-secondary-container text-on-secondary-container",
  success: "bg-success-container text-on-success-container",
  warning: "bg-warning-container text-on-warning-container",
  danger: "bg-danger-container text-on-danger-container",
  neutral: "bg-surface-subtle text-on-surface-variant",
};

export function StatusBadge({
  label,
  tone = "neutral",
  dot = false,
}: {
  label: string;
  tone?: BadgeTone;
  dot?: boolean;
}) {
  return (
    <span
      className={classNames(
        "inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium whitespace-nowrap",
        TONE_MAP[tone]
      )}
    >
      {dot && <span className="w-1.5 h-1.5 rounded-full bg-current opacity-80" />}
      {label}
    </span>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-on-surface">{title}</h1>
        {subtitle && <p className="text-sm text-on-surface-variant mt-1">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function StatCard({
  label,
  value,
  subtext,
  icon,
  tone = "primary",
  onClick,
}: {
  label: string;
  value: string;
  subtext?: string;
  icon?: React.ReactNode;
  tone?: "primary" | "secondary" | "success" | "warning" | "danger";
  onClick?: () => void;
}) {
  const iconBg =
    tone === "secondary"
      ? "bg-secondary-container text-secondary-dark"
      : tone === "success"
        ? "bg-success-container text-success"
        : tone === "warning"
          ? "bg-warning-container text-warning"
          : tone === "danger"
            ? "bg-danger-container text-danger"
            : "bg-primary-container text-primary";

  const Wrapper = onClick ? "button" : "div";
  return (
    <Wrapper
      type={onClick ? "button" : undefined}
      onClick={onClick}
      className={classNames(
        "bg-surface-card border border-outline rounded-md p-4 text-left w-full shadow-[0_1px_2px_rgba(24,59,86,0.04)]",
        onClick && "hover:border-primary hover:bg-surface-subtle/40 transition-colors cursor-pointer"
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-xs font-medium text-on-surface-variant">{label}</div>
          <div className="text-xl font-semibold text-on-surface mt-1 tabular-nums">{value}</div>
          {subtext && <div className="text-xs text-text-secondary mt-1">{subtext}</div>}
        </div>
        {icon && (
          <div className={classNames("w-9 h-9 rounded flex items-center justify-center shrink-0", iconBg)}>
            {icon}
          </div>
        )}
      </div>
    </Wrapper>
  );
}

export function Card({
  title,
  subtitle,
  headerAction,
  children,
  className,
}: {
  title?: string;
  subtitle?: string;
  headerAction?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section
      className={classNames(
        "bg-surface-card border border-outline rounded-md shadow-[0_1px_2px_rgba(24,59,86,0.04)]",
        className
      )}
    >
      {(title || headerAction) && (
        <div className="px-5 py-4 border-b border-outline flex flex-wrap items-center justify-between gap-3">
          <div>
            {title && <h2 className="text-base font-semibold text-on-surface">{title}</h2>}
            {subtitle && <p className="text-xs text-on-surface-variant mt-0.5">{subtitle}</p>}
          </div>
          {headerAction && <div className="flex items-center gap-2">{headerAction}</div>}
        </div>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  maxWidth = "max-w-lg",
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  maxWidth?: string;
  children: React.ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-primary/35 p-4"
      role="dialog"
      aria-modal="true"
    >
      <div
        className={classNames(
          "bg-surface-card border border-outline rounded-lg shadow-xl w-full max-h-[90vh] flex flex-col",
          maxWidth
        )}
      >
        <div className="px-5 py-4 border-b border-outline flex items-start justify-between gap-3">
          <div>
            <h3 className="text-base font-semibold text-on-surface">{title}</h3>
            {subtitle && <p className="text-xs text-on-surface-variant mt-0.5">{subtitle}</p>}
          </div>
          <button
            type="button"
            aria-label="Close modal"
            onClick={onClose}
            className="p-1 rounded text-on-surface-variant hover:bg-surface-subtle hover:text-on-surface"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-5 overflow-y-auto">{children}</div>
      </div>
    </div>
  );
}

export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  message,
  confirmLabel = "Confirm",
  danger = false,
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  message: string;
  confirmLabel?: string;
  danger?: boolean;
}) {
  return (
    <Modal open={open} onClose={onClose} title={title} maxWidth="max-w-sm">
      <p className="text-sm text-on-surface-variant">{message}</p>
      <div className="flex justify-end gap-2 mt-5">
        <button
          type="button"
          onClick={onClose}
          className="px-3.5 py-2 text-sm rounded border border-outline-strong bg-surface-card text-on-surface hover:bg-surface-subtle"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={() => {
            onConfirm();
            onClose();
          }}
          className={classNames(
            "px-4 py-2 text-sm font-medium rounded text-white",
            danger ? "bg-danger hover:bg-on-danger-container" : "bg-primary hover:bg-on-primary-container"
          )}
        >
          {confirmLabel}
        </button>
      </div>
    </Modal>
  );
}

export interface TableColumn<T> {
  key: string;
  header: string;
  align?: "left" | "right" | "center";
  sortValue?: (row: T) => string | number;
  render: (row: T) => React.ReactNode;
}

export function DataTable<T>({
  data,
  columns,
  rowKey,
  searchPlaceholder = "Search...",
  searchFilter,
  filterSlot,
  pageSize = 8,
  emptyMessage = "No matching records found.",
  selectable = false,
  selectedKeys,
  onSelectionChange,
}: {
  data: T[];
  columns: TableColumn<T>[];
  rowKey: (row: T) => string;
  searchPlaceholder?: string;
  searchFilter?: (row: T, query: string) => boolean;
  filterSlot?: React.ReactNode;
  pageSize?: number;
  emptyMessage?: string;
  selectable?: boolean;
  selectedKeys?: Set<string>;
  onSelectionChange?: (next: Set<string>) => void;
}) {
  const [query, setQuery] = useState("");
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [page, setPage] = useState(1);

  useEffect(() => {
    setPage(1);
  }, [query, data.length]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q || !searchFilter) return data;
    return data.filter((row) => searchFilter(row, q));
  }, [data, query, searchFilter]);

  const sorted = useMemo(() => {
    if (!sortKey) return filtered;
    const col = columns.find((c) => c.key === sortKey);
    if (!col?.sortValue) return filtered;
    const getter = col.sortValue;
    return [...filtered].sort((a, b) => {
      const av = getter(a);
      const bv = getter(b);
      if (av < bv) return sortDir === "asc" ? -1 : 1;
      if (av > bv) return sortDir === "asc" ? 1 : -1;
      return 0;
    });
  }, [filtered, sortKey, sortDir, columns]);

  const totalPages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const paged = sorted.slice((safePage - 1) * pageSize, safePage * pageSize);

  const toggleSort = (key: string) => {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir("asc");
    }
  };

  const toggleAll = () => {
    if (!onSelectionChange || !selectedKeys) return;
    const pageIds = paged.map(rowKey);
    const allSelected = pageIds.length > 0 && pageIds.every((id) => selectedKeys.has(id));
    const next = new Set(selectedKeys);
    if (allSelected) {
      pageIds.forEach((id) => next.delete(id));
    } else {
      pageIds.forEach((id) => next.add(id));
    }
    onSelectionChange(next);
  };

  const toggleRow = (id: string) => {
    if (!onSelectionChange || !selectedKeys) return;
    const next = new Set(selectedKeys);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    onSelectionChange(next);
  };

  return (
    <div className="bg-surface-card border border-outline rounded-md shadow-[0_1px_2px_rgba(24,59,86,0.04)] overflow-hidden">
      {(searchFilter || filterSlot) && (
        <div className="px-4 py-3 border-b border-outline flex flex-wrap items-center justify-between gap-3">
          {searchFilter ? (
            <div className="relative w-full sm:w-72">
              <Search className="w-4 h-4 text-on-surface-variant absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="search"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setPage(1);
                }}
                placeholder={searchPlaceholder}
                className="w-full pl-9 pr-3 py-1.5 text-sm rounded border border-outline-strong bg-surface focus:bg-surface-card focus:border-primary focus:outline-none"
              />
            </div>
          ) : (
            <div />
          )}
          {filterSlot && <div className="flex flex-wrap items-center gap-2">{filterSlot}</div>}
        </div>
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-sm text-left">
          <thead className="bg-surface-subtle/70 border-b border-outline text-xs font-semibold uppercase tracking-wide text-on-surface-variant">
            <tr>
              {selectable && (
                <th className="px-4 py-3 w-10">
                  <input
                    type="checkbox"
                    aria-label="Select all rows on page"
                    checked={paged.length > 0 && paged.every((r) => selectedKeys?.has(rowKey(r)))}
                    onChange={toggleAll}
                    className="rounded border-outline-strong"
                  />
                </th>
              )}
              {columns.map((col) => (
                <th
                  key={col.key}
                  className={classNames(
                    "px-4 py-3 whitespace-nowrap",
                    col.align === "right" ? "text-right" : col.align === "center" ? "text-center" : "text-left"
                  )}
                >
                  {col.sortValue ? (
                    <button
                      type="button"
                      onClick={() => toggleSort(col.key)}
                      className="inline-flex items-center gap-1 hover:text-on-surface"
                    >
                      <span>{col.header}</span>
                      <ArrowUpDown className="w-3 h-3 opacity-60" />
                    </button>
                  ) : (
                    col.header
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-outline">
            {paged.length === 0 ? (
              <tr>
                <td
                  colSpan={columns.length + (selectable ? 1 : 0)}
                  className="px-4 py-10 text-center text-sm text-on-surface-variant"
                >
                  {emptyMessage}
                </td>
              </tr>
            ) : (
              paged.map((row) => {
                const id = rowKey(row);
                return (
                  <tr key={id} className="hover:bg-surface-subtle/40 transition-colors">
                    {selectable && (
                      <td className="px-4 py-3">
                        <input
                          type="checkbox"
                          aria-label={`Select row ${id}`}
                          checked={selectedKeys?.has(id) ?? false}
                          onChange={() => toggleRow(id)}
                          className="rounded border-outline-strong"
                        />
                      </td>
                    )}
                    {columns.map((col) => (
                      <td
                        key={col.key}
                        className={classNames(
                          "px-4 py-3",
                          col.align === "right" ? "text-right" : col.align === "center" ? "text-center" : "text-left"
                        )}
                      >
                        {col.render(row)}
                      </td>
                    ))}
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {sorted.length > pageSize && (
        <div className="px-4 py-3 border-t border-outline flex items-center justify-between text-xs text-on-surface-variant">
          <span>
            Showing {(safePage - 1) * pageSize + 1}–{Math.min(safePage * pageSize, sorted.length)} of {sorted.length}
          </span>
          <div className="flex items-center gap-1">
            <button
              type="button"
              disabled={safePage <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="p-1.5 rounded border border-outline bg-surface-card disabled:opacity-40 hover:bg-surface-subtle"
              aria-label="Previous page"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
            </button>
            <span className="px-2 font-medium text-on-surface">
              Page {safePage} / {totalPages}
            </span>
            <button
              type="button"
              disabled={safePage >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="p-1.5 rounded border border-outline bg-surface-card disabled:opacity-40 hover:bg-surface-subtle"
              aria-label="Next page"
            >
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export function SvgBarChart({
  data,
}: {
  data: Array<{ label: string; primary: number; secondary?: number }>;
}) {
  const maxVal = Math.max(1, ...data.flatMap((d) => [d.primary, d.secondary ?? 0]));
  return (
    <div className="w-full">
      <div className="flex items-end gap-3 h-44 pt-4">
        {data.map((d) => {
          const pPct = Math.max(4, Math.round((d.primary / maxVal) * 100));
          const sPct = d.secondary !== undefined ? Math.max(4, Math.round((d.secondary / maxVal) * 100)) : 0;
          return (
            <div key={d.label} className="flex-1 flex flex-col items-center gap-1.5 h-full justify-end">
              <div className="w-full flex items-end justify-center gap-1 h-full">
                <div
                  className="w-3.5 sm:w-4 rounded-t bg-primary transition-all"
                  style={{ height: `${pPct}%` }}
                  title={`${d.label}: ${d.primary}`}
                />
                {d.secondary !== undefined && (
                  <div
                    className="w-3.5 sm:w-4 rounded-t bg-secondary transition-all"
                    style={{ height: `${sPct}%` }}
                    title={`${d.label} secondary: ${d.secondary}`}
                  />
                )}
              </div>
              <span className="text-[11px] text-on-surface-variant font-medium">{d.label}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
