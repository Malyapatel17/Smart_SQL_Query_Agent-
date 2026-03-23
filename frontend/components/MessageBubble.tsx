"use client";
import { useState } from "react";
import { QueryResponse } from "@/lib/api";
import { TurnRecord } from "@/lib/store";
import TableModal from "./TableModal";

interface MessageBubbleProps {
  turn: TurnRecord;
  sessionId: string;
}

export default function MessageBubble({ turn, sessionId }: MessageBubbleProps) {
  const r = turn.response;
  return (
    <div className="flex flex-col gap-3">
      {/* User message */}
      <div className="flex flex-row-reverse gap-2.5 items-start">
        <div
          className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0"
          style={{ background: "var(--bg-hover)", border: "1px solid var(--border)", color: "var(--text-2)" }}
        >
          U
        </div>
        <div
          className="rounded-xl rounded-tr-sm px-4 py-2.5 text-sm leading-relaxed"
          style={{ background: "var(--accent)", color: "#fff", maxWidth: "80%" }}
        >
          {turn.question}
        </div>
      </div>

      {/* Agent response */}
      <div className="flex gap-2.5 items-start">
        <div
          className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0 font-display"
          style={{ background: "var(--accent-glow)", border: "1px solid rgba(59,130,246,0.3)", color: "var(--accent)" }}
        >
          S
        </div>
        <div
          className="rounded-xl rounded-tl-sm px-4 py-3 flex-1"
          style={{
            background: "var(--bg-card)",
            border: "1px solid var(--border)",
            maxWidth: "calc(100% - 44px)",
          }}
        >
          <ResultContent response={r} sessionId={sessionId} />
        </div>
      </div>
    </div>
  );
}

function ResultContent({ response: r, sessionId }: { response: QueryResponse; sessionId: string }) {
  const type = r.response_type;

  if (type === "error") return <ErrorResult message={r.explanation} />;
  if (type === "empty") return <EmptyResult message={r.explanation} />;
  if (type === "generic") return <GenericResult r={r} />;
  if (type === "oneliner") return <OnelineResult r={r} sessionId={sessionId} />;
  if (type === "small_table") return <SmallTableResult r={r} sessionId={sessionId} />;
  if (type === "medium_table") return <MediumTableResult r={r} sessionId={sessionId} />;
  if (type === "large_table") return <LargeTableResult r={r} sessionId={sessionId} />;
  return <div style={{ color: "var(--text-2)", fontSize: "13px" }}>{r.explanation}</div>;
}

// ── Error ──
function ErrorResult({ message }: { message: string }) {
  return (
    <div className="text-sm" style={{ color: "var(--red)" }}>
      <div className="font-semibold mb-1">Error</div>
      <div style={{ color: "var(--text-2)" }}>{message}</div>
    </div>
  );
}

// ── Empty ──
function EmptyResult({ message }: { message: string }) {
  return (
    <div className="text-sm" style={{ color: "var(--text-2)" }}>
      <div className="mb-1" style={{ color: "var(--amber)" }}>No results found</div>
      {message}
    </div>
  );
}

// ── Generic (no DB) ──
function GenericResult({ r }: { r: QueryResponse }) {
  const [showSql, setShowSql] = useState(false);
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm leading-relaxed" style={{ color: "var(--text-2)" }}>{r.explanation}</p>
      <SqlToggle sql={r.generated_sql} open={showSql} onToggle={() => setShowSql(s => !s)} />
    </div>
  );
}

// ── Oneliner ──
function OnelineResult({ r, sessionId }: { r: QueryResponse; sessionId: string }) {
  const [showSql, setShowSql] = useState(false);
  const row = r.sample_rows?.[0] ?? {};
  const entries = Object.entries(row);

  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm leading-relaxed" style={{ color: "var(--text-2)" }}>{r.explanation}</p>

      {entries.length > 0 && (
        <div
          className="rounded-lg p-3 flex gap-4 flex-wrap"
          style={{ background: "var(--bg-hover)", borderLeft: "3px solid var(--green)" }}
        >
          {entries.map(([key, val]) => (
            <div key={key} className="flex flex-col">
              <span className="text-xs uppercase tracking-wider mb-0.5" style={{ color: "var(--text-3)" }}>{key}</span>
              <span className="font-display font-bold text-xl" style={{ color: "var(--green)" }}>
                {formatValue(val)}
              </span>
            </div>
          ))}
        </div>
      )}

      <ActionRow showSql={showSql} onToggleSql={() => setShowSql(s => !s)} />
      {showSql && <SqlBlock sql={r.generated_sql} />}
      <ExecMeta time={r.execution_time} rows={r.total_rows} />
    </div>
  );
}

// ── Small Table (2-5 rows) ──
function SmallTableResult({ r, sessionId }: { r: QueryResponse; sessionId: string }) {
  const [showSql, setShowSql] = useState(false);

  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm leading-relaxed" style={{ color: "var(--text-2)" }}>{r.explanation}</p>
      {r.full_data?.length > 0 && <InlineTable columns={r.columns} rows={r.full_data} />}
      <ActionRow
        showSql={showSql}
        onToggleSql={() => setShowSql(s => !s)}
        exportUrl={r.execution_id ? `/api/export?session=${sessionId}&exec=${r.execution_id}` : undefined}
        exportLabel="⬇ Excel"
        sessionId={sessionId}
        executionId={r.execution_id ?? undefined}
      />
      {showSql && <SqlBlock sql={r.generated_sql} />}
      <ExecMeta time={r.execution_time} rows={r.total_rows} />
    </div>
  );
}

// ── Medium Table (6-100 rows) ──
function MediumTableResult({ r, sessionId }: { r: QueryResponse; sessionId: string }) {
  const [showSql, setShowSql]     = useState(false);
  const [modalOpen, setModalOpen] = useState(false);

  // Build export URL pointing directly to FastAPI
  const exportUrl = r.execution_id
    ? `${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/session/${sessionId}/export/${r.execution_id}`
    : undefined;

  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm leading-relaxed" style={{ color: "var(--text-2)" }}>{r.explanation}</p>

      {/* 5-row preview */}
      {r.sample_rows?.length > 0 && <InlineTable columns={r.columns} rows={r.sample_rows} preview />}

      <ActionRow
        showSql={showSql}
        onToggleSql={() => setShowSql(s => !s)}
        onViewTable={() => setModalOpen(true)}
        exportUrl={exportUrl}
        exportLabel="⬇ Excel"
        sessionId={sessionId}
        executionId={r.execution_id ?? undefined}
      />
      {showSql && <SqlBlock sql={r.generated_sql} />}
      <ExecMeta time={r.execution_time} rows={r.total_rows} />

      <TableModal
        isOpen={modalOpen}
        onClose={() => setModalOpen(false)}
        columns={r.columns}
        rows={r.full_data ?? r.sample_rows ?? []}
        totalRows={r.total_rows}
        title={`Query Results`}
        exportUrl={exportUrl}
      />
    </div>
  );
}

// ── Large Table (>100 rows) ──
function LargeTableResult({ r, sessionId }: { r: QueryResponse; sessionId: string }) {
  const [showSql, setShowSql] = useState(false);
  const exportUrl = r.execution_id
    ? `${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/session/${sessionId}/export/${r.execution_id}`
    : undefined;

  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm leading-relaxed" style={{ color: "var(--text-2)" }}>{r.explanation}</p>

      {/* Large result notice */}
      <div
        className="rounded-lg p-3"
        style={{ background: "var(--amber-dim, rgba(69,26,3,0.8))", border: "1px solid rgba(245,158,11,0.3)" }}
      >
        <div className="flex items-center gap-2 mb-1.5">
          <span style={{ color: "var(--amber)" }}>⚠</span>
          <span className="text-xs font-semibold" style={{ color: "var(--amber)" }}>
            {r.total_rows.toLocaleString()} rows returned — too large to display inline
          </span>
        </div>
        <p className="text-xs leading-relaxed" style={{ color: "var(--text-3)" }}>
          Use the Excel export to download the full dataset. The export is available for 10 minutes.
        </p>
      </div>

      <div className="flex items-center gap-2 flex-wrap">
        {exportUrl && (
          <a
            href={exportUrl}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all"
            style={{ background: "var(--green)", color: "#fff" }}
            onMouseEnter={e => ((e.currentTarget as HTMLElement).style.opacity = "0.85")}
            onMouseLeave={e => ((e.currentTarget as HTMLElement).style.opacity = "1")}
          >
            ⬇ Export to Excel ({r.total_rows.toLocaleString()} rows)
          </a>
        )}
        <button
          onClick={() => setShowSql(s => !s)}
          className="px-3 py-1.5 rounded-lg text-xs font-mono transition-all"
          style={{ background: "var(--bg-hover)", border: "1px solid var(--border)", color: "var(--text-2)" }}
        >
          {showSql ? "Hide SQL" : "{ } View SQL"}
        </button>
      </div>

      {showSql && <SqlBlock sql={r.generated_sql} />}
      <ExecMeta time={r.execution_time} rows={r.total_rows} />
    </div>
  );
}

// ── Shared sub-components ──

function InlineTable({ columns, rows, preview }: { columns: string[]; rows: Record<string, unknown>[]; preview?: boolean }) {
  return (
    <div className="rounded-lg overflow-hidden" style={{ border: "1px solid var(--border)" }}>
      {preview && (
        <div className="px-3 py-1.5 text-xs font-mono" style={{ background: "var(--bg-hover)", borderBottom: "1px solid var(--border)", color: "var(--text-3)" }}>
          Preview — first 5 rows
        </div>
      )}
      <div className="overflow-x-auto">
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "12px" }}>
          <thead>
            <tr>
              {columns.map(col => (
                <th key={col} style={{ background: "var(--bg-hover)", padding: "7px 10px", textAlign: "left", color: "var(--text-3)", fontWeight: 600, fontSize: "10px", letterSpacing: "0.6px", textTransform: "uppercase", borderBottom: "1px solid var(--border)", whiteSpace: "nowrap" }}>
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} style={{ borderBottom: i < rows.length - 1 ? "1px solid rgba(30,45,69,0.5)" : "none" }}>
                {columns.map(col => {
                  const val = row[col];
                  const isNum = typeof val === "number";
                  return (
                    <td key={col} style={{ padding: "6px 10px", color: isNum ? "var(--text-code)" : "var(--text-2)", fontFamily: isNum ? "var(--font-mono)" : undefined, maxWidth: "200px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {val === null || val === undefined ? <span style={{ color: "var(--text-3)", fontStyle: "italic" }}>null</span> : String(val)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function ActionRow({ showSql, onToggleSql, onViewTable, exportUrl, exportLabel, sessionId, executionId }: {
  showSql: boolean; onToggleSql: () => void;
  onViewTable?: () => void; exportUrl?: string;
  exportLabel?: string; sessionId?: string; executionId?: string;
}) {
  return (
    <div className="flex gap-2 flex-wrap">
      {onViewTable && (
        <button
          onClick={onViewTable}
          className="px-3 py-1.5 rounded-lg text-xs font-mono transition-all"
          style={{ background: "var(--accent-glow)", border: "1px solid rgba(59,130,246,0.4)", color: "var(--accent)" }}
          onMouseEnter={e => { (e.currentTarget as HTMLElement).style.background = "var(--accent)"; (e.currentTarget as HTMLElement).style.color = "#fff"; }}
          onMouseLeave={e => { (e.currentTarget as HTMLElement).style.background = "var(--accent-glow)"; (e.currentTarget as HTMLElement).style.color = "var(--accent)"; }}
        >
          ↗ View Full Table
        </button>
      )}
      {exportUrl && (
        <a
          href={exportUrl}
          className="px-3 py-1.5 rounded-lg text-xs font-mono transition-all"
          style={{ background: "var(--bg-hover)", border: "1px solid var(--border)", color: "var(--text-2)", textDecoration: "none" }}
          onMouseEnter={e => { (e.currentTarget as HTMLElement).style.borderColor = "var(--green)"; (e.currentTarget as HTMLElement).style.color = "var(--green)"; }}
          onMouseLeave={e => { (e.currentTarget as HTMLElement).style.borderColor = "var(--border)"; (e.currentTarget as HTMLElement).style.color = "var(--text-2)"; }}
        >
          {exportLabel || "⬇ Export"}
        </a>
      )}
      <button
        onClick={onToggleSql}
        className="px-3 py-1.5 rounded-lg text-xs font-mono transition-all"
        style={{ background: "var(--bg-hover)", border: "1px solid var(--border)", color: "var(--text-2)" }}
        onMouseEnter={e => { (e.currentTarget as HTMLElement).style.borderColor = "var(--border-light)"; (e.currentTarget as HTMLElement).style.color = "var(--text-1)"; }}
        onMouseLeave={e => { (e.currentTarget as HTMLElement).style.borderColor = "var(--border)"; (e.currentTarget as HTMLElement).style.color = "var(--text-2)"; }}
      >
        {showSql ? "Hide SQL" : "{ } SQL"}
      </button>
    </div>
  );
}

function SqlBlock({ sql }: { sql: string }) {
  const [copied, setCopied] = useState(false);
  function copy() {
    navigator.clipboard.writeText(sql);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }
  return (
    <div className="rounded-lg overflow-hidden" style={{ border: "1px solid var(--border)" }}>
      <div className="flex items-center justify-between px-3 py-1.5" style={{ background: "var(--bg-hover)", borderBottom: "1px solid var(--border)" }}>
        <span className="text-xs font-mono" style={{ color: "var(--text-3)" }}>SQL</span>
        <button onClick={copy} className="text-xs font-mono transition-colors" style={{ color: copied ? "var(--green)" : "var(--text-3)" }}>
          {copied ? "Copied!" : "Copy"}
        </button>
      </div>
      <pre className="p-3 text-xs overflow-x-auto font-mono leading-relaxed" style={{ background: "var(--bg-deep)", color: "var(--text-code)", margin: 0 }}>
        {sql}
      </pre>
    </div>
  );
}

function SqlToggle({ sql, open, onToggle }: { sql: string; open: boolean; onToggle: () => void }) {
  return (
    <div className="flex flex-col gap-2">
      <button
        onClick={onToggle}
        className="self-start px-3 py-1.5 rounded-lg text-xs font-mono transition-all"
        style={{ background: "var(--bg-hover)", border: "1px solid var(--border)", color: "var(--text-2)" }}
      >
        {open ? "Hide SQL" : "{ } View SQL"}
      </button>
      {open && <SqlBlock sql={sql} />}
    </div>
  );
}

function ExecMeta({ time, rows }: { time: number; rows: number }) {
  if (!time && !rows) return null;
  return (
    <div className="text-xs font-mono flex gap-3" style={{ color: "var(--text-3)" }}>
      {rows > 0 && <span>{rows.toLocaleString()} rows</span>}
      {time > 0 && <span>{(time * 1000).toFixed(0)}ms</span>}
    </div>
  );
}

function formatValue(val: unknown): string {
  if (val === null || val === undefined) return "—";
  if (typeof val === "number") return val.toLocaleString();
  return String(val);
}
