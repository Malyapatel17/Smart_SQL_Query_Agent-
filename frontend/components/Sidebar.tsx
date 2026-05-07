"use client";
import { useState } from "react";
import { useAppState } from "@/lib/store";
import { api } from "@/lib/api";

export default function Sidebar() {
  const { state, dispatch } = useAppState();
  const session = state.session!;
  const [changingDb, setChangingDb]   = useState(false);
  const [newConn, setNewConn]         = useState("");
  const [newType, setNewType]         = useState("postgresql");
  const [loading, setLoading]         = useState(false);
  const [err, setErr]                 = useState<string | null>(null);

  const used = session.turn_limit - session.turns_remaining;
  const pct  = (used / session.turn_limit) * 100;

  async function handleChangeDb(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true); setErr(null);
    try {
      const res = await api.changeDatabase(session.session_id, {
        database_connection: newConn.trim(),
        database_type: newType,
      });
      // Reset to new session
      dispatch({
        type: "SESSION_STARTED",
        session: {
          ...session,
          session_id:      res.new_session_id,
          database_type:   newType,
          database_name:   res.database_name ?? newType,
          turns_remaining: session.turn_limit,
          warn:            false,
        },
      });
      setChangingDb(false);
      setNewConn("");
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleEndSession() {
    await api.endSession(session.session_id).catch(() => {});
    dispatch({ type: "RESET" });
  }

  return (
    <aside
      className="flex flex-col min-h-0 overflow-hidden"
      style={{
        width: "240px",
        minWidth: "240px",
        background: "var(--bg-panel)",
        borderRight: "1px solid var(--border)",
      }}
    >
      {/* Session Info */}
      <div className="p-4" style={{ borderBottom: "1px solid var(--border)" }}>
        <div className="text-xs font-semibold uppercase tracking-widest mb-3" style={{ color: "var(--text-3)" }}>
          Active Session
        </div>

        <div className="rounded-lg p-3" style={{ background: "var(--bg-card)", border: "1px solid var(--border)" }}>
          {/* Session ID */}
          <div className="font-mono text-xs mb-2 break-all" style={{ color: "var(--text-code)" }}>
            {session.session_id}
          </div>

          {/* DB info */}
          <div className="flex items-center gap-1.5 text-xs mb-2" style={{ color: "var(--text-2)" }}>
            <span
              className="w-1.5 h-1.5 rounded-full flex-shrink-0"
              style={{ background: "var(--green)", boxShadow: "0 0 4px var(--green)" }}
            />
            {session.database_type} · {session.database_name}
          </div>

          {/* Mode badge */}
          <div
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold mb-3"
            style={{
              background: session.mode === "developer" ? "var(--accent-glow)" : "rgba(16,185,129,0.1)",
              border: `1px solid ${session.mode === "developer" ? "rgba(59,130,246,0.3)" : "rgba(16,185,129,0.3)"}`,
              color: session.mode === "developer" ? "var(--accent)" : "var(--green)",
            }}
          >
            {session.mode === "developer" ? "⚙️ Developer" : "👤 User"}
          </div>

          {/* Turn meter */}
          <div>
            <div className="flex justify-between text-xs mb-1.5" style={{ color: "var(--text-3)" }}>
              <span>Questions used</span>
              <span style={{ color: session.warn ? "var(--amber)" : "var(--text-2)", fontWeight: 600 }}>
                {used} / {session.turn_limit}
              </span>
            </div>
            <div className="h-1.5 rounded-full overflow-hidden" style={{ background: "var(--bg-hover)" }}>
              <div
                className="h-full rounded-full transition-all duration-500"
                style={{
                  width: `${pct}%`,
                  background: session.warn
                    ? "linear-gradient(90deg, var(--amber), var(--red))"
                    : "linear-gradient(90deg, var(--accent), var(--green))",
                }}
              />
            </div>
          </div>
        </div>
      </div>

      {/* History */}
      <div className="p-4 flex-1 overflow-y-auto" style={{ borderBottom: "1px solid var(--border)" }}>
        <div className="text-xs font-semibold uppercase tracking-widest mb-3" style={{ color: "var(--text-3)" }}>
          This Session
        </div>

        {state.turns.length === 0 ? (
          <div className="text-xs" style={{ color: "var(--text-3)" }}>No questions yet</div>
        ) : (
          <div className="flex flex-col gap-1">
            {state.turns.map((turn, i) => (
              <div
                key={turn.id}
                className="rounded-lg p-2.5 transition-colors"
                style={{ border: "1px solid transparent" }}
                onMouseEnter={e => {
                  (e.currentTarget as HTMLElement).style.background = "var(--bg-hover)";
                  (e.currentTarget as HTMLElement).style.borderColor = "var(--border)";
                }}
                onMouseLeave={e => {
                  (e.currentTarget as HTMLElement).style.background = "transparent";
                  (e.currentTarget as HTMLElement).style.borderColor = "transparent";
                }}
              >
                <div className="flex items-start gap-2">
                  <span className="font-mono text-xs flex-shrink-0 mt-0.5" style={{ color: "var(--text-3)" }}>
                    Q{i + 1}
                  </span>
                  <div>
                    <div className="text-xs leading-snug" style={{ color: "var(--text-2)" }}>
                      {turn.question.length > 50 ? turn.question.slice(0, 50) + "…" : turn.question}
                    </div>
                    <div className="font-mono text-xs mt-1" style={{ color: "var(--text-3)" }}>
                      ↳ {turn.response.total_rows} rows · {(turn.response.execution_time * 1000).toFixed(0)}ms
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Footer actions */}
      <div className="p-3 flex flex-col gap-2">
        {!changingDb ? (
          <>
            <button
              onClick={() => setChangingDb(true)}
              className="w-full py-2 rounded-lg text-xs font-semibold transition-all"
              style={{ background: "transparent", border: "1px solid var(--border)", color: "var(--text-2)" }}
              onMouseEnter={e => { (e.currentTarget as HTMLElement).style.borderColor = "var(--accent)"; (e.currentTarget as HTMLElement).style.color = "var(--accent)"; }}
              onMouseLeave={e => { (e.currentTarget as HTMLElement).style.borderColor = "var(--border)"; (e.currentTarget as HTMLElement).style.color = "var(--text-2)"; }}
            >
              + Change Database
            </button>
            <button
              onClick={handleEndSession}
              className="w-full py-2 rounded-lg text-xs font-semibold transition-all"
              style={{ background: "transparent", border: "1px solid var(--border)", color: "var(--text-3)" }}
              onMouseEnter={e => { (e.currentTarget as HTMLElement).style.borderColor = "var(--red)"; (e.currentTarget as HTMLElement).style.color = "var(--red)"; }}
              onMouseLeave={e => { (e.currentTarget as HTMLElement).style.borderColor = "var(--border)"; (e.currentTarget as HTMLElement).style.color = "var(--text-3)"; }}
            >
              End Session
            </button>
          </>
        ) : (
          <form onSubmit={handleChangeDb} className="flex flex-col gap-2">
            <div className="text-xs font-semibold" style={{ color: "var(--text-2)" }}>New Database</div>
            <select
              value={newType}
              onChange={e => setNewType(e.target.value)}
              className="w-full rounded px-2 py-1.5 text-xs outline-none"
              style={{ background: "var(--bg-card)", border: "1px solid var(--border)", color: "var(--text-1)" }}
            >
              <option value="postgresql">PostgreSQL</option>
              <option value="mysql">MySQL</option>
              <option value="sqlite">SQLite</option>
              <option value="mssql">SQL Server</option>
            </select>
            <input
              value={newConn}
              onChange={e => setNewConn(e.target.value)}
              placeholder="Connection string…"
              className="w-full rounded px-2 py-1.5 text-xs font-mono outline-none"
              style={{ background: "var(--bg-card)", border: "1px solid var(--border)", color: "var(--text-code)" }}
            />
            {err && <div className="text-xs" style={{ color: "var(--red)" }}>{err}</div>}
            <div className="flex gap-1.5">
              <button type="submit" disabled={loading} className="flex-1 py-1.5 rounded text-xs font-semibold" style={{ background: "var(--accent)", color: "#fff" }}>
                {loading ? "…" : "Connect"}
              </button>
              <button type="button" onClick={() => { setChangingDb(false); setErr(null); }} className="flex-1 py-1.5 rounded text-xs" style={{ background: "var(--bg-hover)", border: "1px solid var(--border)", color: "var(--text-2)" }}>
                Cancel
              </button>
            </div>
          </form>
        )}
      </div>
    </aside>
  );
}
