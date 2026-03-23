"use client";
import { useState } from "react";
import { useAppState } from "@/lib/store";
import { api } from "@/lib/api";

const DB_TYPES = [
  { value: "postgresql", label: "PostgreSQL" },
  { value: "mysql",      label: "MySQL" },
  { value: "sqlite",     label: "SQLite" },
  { value: "mssql",      label: "SQL Server" },
];

const PLACEHOLDERS: Record<string, string> = {
  postgresql: "postgresql://user:password@localhost:5432/mydb",
  mysql:      "mysql+pymysql://user:password@localhost:3306/mydb",
  sqlite:     "sqlite:///path/to/database.db",
  mssql:      "mssql+pyodbc://user:password@host/db?driver=ODBC+Driver+17+for+SQL+Server",
};

export default function DbConnectScreen() {
  const { state, dispatch } = useAppState();
  const [dbType, setDbType]         = useState("postgresql");
  const [connStr, setConnStr]       = useState("");
  const [isConnecting, setConnecting] = useState(false);
  const [error, setError]           = useState<string | null>(null);

  async function handleConnect(e: React.FormEvent) {
    e.preventDefault();
    if (!connStr.trim()) { setError("Please enter a connection string"); return; }
    setConnecting(true);
    setError(null);

    try {
      const res = await api.startSession({
        database_connection: connStr.trim(),
        database_type: dbType,
        mode: state.mode ?? "user",
      });

      dispatch({
        type: "SESSION_STARTED",
        session: {
          session_id:      res.session_id,
          mode:            res.mode,
          database_type:   res.database_type,
          database_name:   res.database_name,
          table_count:     res.table_count,
          turn_limit:      res.turn_limit,
          turns_remaining: res.turn_limit,
          warn:            false,
        },
      });
    } catch (err: any) {
      setError(err.message || "Connection failed");
    } finally {
      setConnecting(false);
    }
  }

  return (
    <div className="h-full flex flex-col items-center justify-center px-6 p-[5px]" style={{ background: "var(--bg-deep)" }}>
      {/* Back */}
      <button
        onClick={() => dispatch({ type: "RESET" })}
        className="absolute top-6 left-6 text-xs flex items-center gap-1 transition-colors"
        style={{ color: "var(--text-3)" }}
        onMouseEnter={e => (e.currentTarget.style.color = "var(--text-1)")}
        onMouseLeave={e => (e.currentTarget.style.color = "var(--text-3)")}
      >
        ← Back
      </button>

      <div
        className="w-full max-w-lg rounded-2xl p-8"
        style={{ background: "var(--bg-panel)", border: "1px solid var(--border)", boxShadow: "0 8px 40px #00000060" }}
      >
        {/* Header */}
        <div className="mb-6">
          <div className="font-display font-black text-xl mb-1" style={{ color: "var(--text-1)" }}>
            Connect your database
          </div>
          <p className="text-sm leading-relaxed" style={{ color: "var(--text-3)" }}>
            Mode:{" "}
            <span
              className="font-semibold"
              style={{ color: state.mode === "developer" ? "var(--accent)" : "var(--green)" }}
            >
              {state.mode === "developer" ? "⚙️ Developer" : "👤 User"}
            </span>
            {" "}· {state.mode === "developer" ? "SQL review enabled" : "Auto-approved queries"}
          </p>
        </div>

        <form onSubmit={handleConnect} className="flex flex-col gap-4">
          {/* DB Type */}
          <div>
            <label className="block text-xs font-semibold uppercase tracking-wider mb-2" style={{ color: "var(--text-3)" }}>
              Database Type
            </label>
            <div className="grid grid-cols-4 gap-2">
              {DB_TYPES.map(({ value, label }) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => { setDbType(value); setConnStr(""); }}
                  className="py-2 px-2 rounded-lg text-xs font-semibold transition-all"
                  style={{
                    background: dbType === value ? "var(--accent)" : "var(--bg-card)",
                    border: `1px solid ${dbType === value ? "var(--accent)" : "var(--border)"}`,
                    color: dbType === value ? "#fff" : "var(--text-2)",
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* Connection string */}
          <div>
            <label className="block text-xs font-semibold uppercase tracking-wider mb-2" style={{ color: "var(--text-3)" }}>
              Connection String
            </label>
            <textarea
              value={connStr}
              onChange={e => setConnStr(e.target.value)}
              placeholder={PLACEHOLDERS[dbType]}
              rows={3}
              className="w-full rounded-lg px-3 py-2.5 text-xs resize-none outline-none transition-colors font-mono"
              style={{
                background: "var(--bg-card)",
                border: "1px solid var(--border)",
                color: "var(--text-code)",
              }}
              onFocus={e => (e.target.style.borderColor = "rgba(59,130,246,0.6)")}
              onBlur={e => (e.target.style.borderColor = "var(--border)")}
            />
            <p className="text-xs mt-1.5" style={{ color: "var(--text-3)" }}>
              Your connection string is held in memory only and never saved to disk.
            </p>
          </div>

          {/* Error */}
          {error && (
            <div className="rounded-lg px-3 py-2.5 text-xs" style={{ background: "rgba(239,68,68,0.1)", border: "1px solid rgba(239,68,68,0.3)", color: "var(--red)" }}>
              {error}
            </div>
          )}

          {/* Submit */}
          <button
            type="submit"
            disabled={isConnecting}
            className="w-full py-3 rounded-lg font-display font-bold text-sm transition-all disabled:opacity-60"
            style={{ background: "var(--accent)", color: "#fff" }}
            onMouseEnter={e => !isConnecting && ((e.currentTarget as HTMLElement).style.background = "var(--accent-dim)")}
            onMouseLeave={e => ((e.currentTarget as HTMLElement).style.background = "var(--accent)")}
          >
            {isConnecting ? "Connecting…" : "Start Session →"}
          </button>
        </form>

        {/* Info */}
        <div className="mt-4 flex items-center justify-between text-xs" style={{ color: "var(--text-3)" }}>
          <span>5 questions per session</span>
          <span>30 min idle timeout</span>
          <span>Read-only queries</span>
        </div>
      </div>
    </div>
  );
}
