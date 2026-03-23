"use client";
import { useState, useEffect, useMemo } from "react";

interface TableModalProps {
  isOpen: boolean;
  onClose: () => void;
  columns: string[];
  rows: Record<string, unknown>[];
  totalRows: number;
  title?: string;
  exportUrl?: string;
}

const PAGE_SIZE = 20;

export default function TableModal({ isOpen, onClose, columns, rows, totalRows, title, exportUrl }: TableModalProps) {
  const [search, setSearch]         = useState("");
  const [page, setPage]             = useState(1);
  const [sortCol, setSortCol]       = useState<string | null>(null);
  const [sortDir, setSortDir]       = useState<"asc" | "desc">("asc");

  // Reset on open
  useEffect(() => {
    if (isOpen) { setSearch(""); setPage(1); setSortCol(null); }
  }, [isOpen]);

  const filtered = useMemo(() => {
    let data = [...rows];
    if (search.trim()) {
      const q = search.toLowerCase();
      data = data.filter(row => Object.values(row).some(v => String(v ?? "").toLowerCase().includes(q)));
    }
    if (sortCol) {
      data.sort((a, b) => {
        const av = String(a[sortCol] ?? "");
        const bv = String(b[sortCol] ?? "");
        const n = av.localeCompare(bv, undefined, { numeric: true });
        return sortDir === "asc" ? n : -n;
      });
    }
    return data;
  }, [rows, search, sortCol, sortDir]);

  const totalPages = Math.ceil(filtered.length / PAGE_SIZE);
  const pageRows   = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  function toggleSort(col: string) {
    if (sortCol === col) setSortDir(d => d === "asc" ? "desc" : "asc");
    else { setSortCol(col); setSortDir("asc"); }
    setPage(1);
  }

  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ background: "rgba(0,0,0,0.7)", backdropFilter: "blur(4px)" }}
      onClick={e => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div
        className="flex flex-col rounded-2xl w-full overflow-hidden"
        style={{
          maxWidth: "900px",
          maxHeight: "85vh",
          background: "var(--bg-panel)",
          border: "1px solid var(--border)",
          boxShadow: "0 24px 80px rgba(0,0,0,0.6)",
        }}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4" style={{ borderBottom: "1px solid var(--border)", flexShrink: 0 }}>
          <div>
            <div className="font-display font-bold text-sm" style={{ color: "var(--text-1)" }}>
              📊 {title || "Query Results"}
            </div>
            <div className="text-xs mt-0.5 font-mono" style={{ color: "var(--text-3)" }}>
              {filtered.length} of {totalRows} rows
            </div>
          </div>
          <div className="flex items-center gap-2">
            <input
              value={search}
              onChange={e => { setSearch(e.target.value); setPage(1); }}
              placeholder="Search rows…"
              className="rounded-md px-3 py-1.5 text-xs outline-none transition-colors"
              style={{ background: "var(--bg-card)", border: "1px solid var(--border)", color: "var(--text-1)", width: "180px" }}
              onFocus={e => (e.target.style.borderColor = "rgba(59,130,246,0.6)")}
              onBlur={e => (e.target.style.borderColor = "var(--border)")}
            />
            {exportUrl && (
              <a
                href={exportUrl}
                className="px-3 py-1.5 rounded-md text-xs font-mono transition-all"
                style={{ background: "var(--bg-card)", border: "1px solid var(--border)", color: "var(--text-2)" }}
                onMouseEnter={e => { (e.currentTarget as HTMLElement).style.borderColor = "var(--green)"; (e.currentTarget as HTMLElement).style.color = "var(--green)"; }}
                onMouseLeave={e => { (e.currentTarget as HTMLElement).style.borderColor = "var(--border)"; (e.currentTarget as HTMLElement).style.color = "var(--text-2)"; }}
              >
                ⬇ Excel
              </a>
            )}
            <button
              onClick={onClose}
              className="px-3 py-1.5 rounded-md text-xs font-mono transition-all"
              style={{ background: "var(--bg-card)", border: "1px solid var(--border)", color: "var(--text-3)" }}
              onMouseEnter={e => { (e.currentTarget as HTMLElement).style.borderColor = "var(--red)"; (e.currentTarget as HTMLElement).style.color = "var(--red)"; }}
              onMouseLeave={e => { (e.currentTarget as HTMLElement).style.borderColor = "var(--border)"; (e.currentTarget as HTMLElement).style.color = "var(--text-3)"; }}
            >
              ✕ Close
            </button>
          </div>
        </div>

        {/* Table */}
        <div className="overflow-auto flex-1" style={{ scrollbarWidth: "thin", scrollbarColor: "var(--border) transparent" }}>
          <table className="w-full" style={{ borderCollapse: "collapse", fontSize: "12.5px" }}>
            <thead style={{ position: "sticky", top: 0, zIndex: 1 }}>
              <tr>
                {columns.map(col => (
                  <th
                    key={col}
                    onClick={() => toggleSort(col)}
                    className="cursor-pointer select-none text-left whitespace-nowrap"
                    style={{
                      background: "var(--bg-hover)",
                      padding: "10px 14px",
                      color: "var(--text-3)",
                      fontWeight: 600,
                      fontSize: "11px",
                      letterSpacing: "0.6px",
                      textTransform: "uppercase",
                      borderBottom: "1px solid var(--border)",
                    }}
                    onMouseEnter={e => (e.currentTarget.style.color = "var(--text-1)")}
                    onMouseLeave={e => (e.currentTarget.style.color = "var(--text-3)")}
                  >
                    {col}
                    {sortCol === col && <span className="ml-1">{sortDir === "asc" ? "↑" : "↓"}</span>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {pageRows.length === 0 ? (
                <tr>
                  <td colSpan={columns.length} className="text-center py-10" style={{ color: "var(--text-3)" }}>
                    No rows match your search
                  </td>
                </tr>
              ) : (
                pageRows.map((row, i) => (
                  <tr
                    key={i}
                    style={{ borderBottom: "1px solid rgba(30,45,69,0.5)" }}
                    onMouseEnter={e => (e.currentTarget.style.background = "var(--bg-hover)")}
                    onMouseLeave={e => (e.currentTarget.style.background = "transparent")}
                  >
                    {columns.map(col => {
                      const val = row[col];
                      const isNum = typeof val === "number";
                      return (
                        <td
                          key={col}
                          style={{
                            padding: "9px 14px",
                            color: isNum ? "var(--text-code)" : "var(--text-2)",
                            fontFamily: isNum ? "var(--font-mono)" : undefined,
                            maxWidth: "240px",
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {val === null || val === undefined ? (
                            <span style={{ color: "var(--text-3)", fontStyle: "italic" }}>null</span>
                          ) : (
                            String(val)
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Footer */}
        <div
          className="flex items-center justify-between px-5 py-3"
          style={{ borderTop: "1px solid var(--border)", flexShrink: 0 }}
        >
          <div className="text-xs font-mono" style={{ color: "var(--text-3)" }}>
            Showing{" "}
            <span style={{ color: "var(--accent)" }}>
              {Math.min((page - 1) * PAGE_SIZE + 1, filtered.length)}–{Math.min(page * PAGE_SIZE, filtered.length)}
            </span>{" "}
            of <span style={{ color: "var(--text-2)" }}>{filtered.length}</span> rows
          </div>

          {totalPages > 1 && (
            <div className="flex items-center gap-1">
              <PageBtn label="«" onClick={() => setPage(1)}         disabled={page === 1} />
              <PageBtn label="‹" onClick={() => setPage(p => p - 1)} disabled={page === 1} />
              {Array.from({ length: Math.min(7, totalPages) }, (_, i) => {
                const p = Math.max(1, Math.min(totalPages - 6, page - 3)) + i;
                return p <= totalPages ? (
                  <PageBtn key={p} label={String(p)} onClick={() => setPage(p)} active={page === p} />
                ) : null;
              })}
              <PageBtn label="›" onClick={() => setPage(p => p + 1)} disabled={page === totalPages} />
              <PageBtn label="»" onClick={() => setPage(totalPages)}  disabled={page === totalPages} />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function PageBtn({ label, onClick, active, disabled }: { label: string; onClick: () => void; active?: boolean; disabled?: boolean }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="w-7 h-7 rounded flex items-center justify-center text-xs font-mono transition-all disabled:opacity-30 disabled:cursor-default"
      style={{
        background: active ? "var(--accent)" : "var(--bg-card)",
        border: `1px solid ${active ? "var(--accent)" : "var(--border)"}`,
        color: active ? "#fff" : "var(--text-2)",
      }}
    >
      {label}
    </button>
  );
}
