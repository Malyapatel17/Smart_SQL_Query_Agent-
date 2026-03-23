"use client";
import { useState } from "react";
import { QueryResponse } from "@/lib/api";
import { useAppState } from "@/lib/store";
import { api } from "@/lib/api";

interface ReviewPanelProps {
  pending: QueryResponse & { question: string };
  sessionId: string;
}

export default function ReviewPanel({ pending, sessionId }: ReviewPanelProps) {
  const { dispatch } = useAppState();
  const [editedSql, setEditedSql]   = useState(pending.generated_sql);
  const [feedback, setFeedback]     = useState("");
  const [mode, setMode]             = useState<"view" | "edit" | "regen">("view");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError]           = useState<string | null>(null);

  const confidence = pending.llm_confidence ?? 0;
  const confColor  = confidence >= 0.8 ? "var(--green)" : confidence >= 0.6 ? "var(--amber)" : "var(--red)";
  const confDot    = confidence >= 0.8 ? "🟢" : confidence >= 0.6 ? "🟡" : "🔴";

  async function submit(decision: string) {
    setSubmitting(true);
    setError(null);
    try {
      const body: any = { decision, feedback: feedback || undefined };
      if (decision === "edited") body.edited_sql = editedSql;
      const res = await api.submitReview(sessionId, body);

      if (res.awaiting_review) {
        // Shouldn't happen after review, but handle gracefully
        return;
      }

      dispatch({
        type: "ADD_TURN",
        turn: {
          id: Date.now().toString(),
          question: pending.question,
          response: res,
          timestamp: new Date(),
        },
      });

      if (res.turns_remaining !== undefined) {
        dispatch({ type: "UPDATE_SESSION", turns_remaining: res.turns_remaining, warn: res.warn });
      }

      dispatch({ type: "SET_PENDING_REVIEW", response: null });
    } catch (err: any) {
      setError(err.message || "Failed to submit review");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex flex-col gap-3">
      {/* User question */}
      <div className="flex flex-row-reverse gap-2.5 items-start">
        <div
          className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0"
          style={{ background: "var(--bg-hover)", border: "1px solid var(--border)", color: "var(--text-2)" }}
        >
          U
        </div>
        <div className="rounded-xl rounded-tr-sm px-4 py-2.5 text-sm leading-relaxed" style={{ background: "var(--accent)", color: "#fff" }}>
          {pending.question}
        </div>
      </div>

      {/* Review panel */}
      <div className="flex gap-2.5 items-start">
        <div
          className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0 font-display"
          style={{ background: "var(--accent-glow)", border: "1px solid rgba(59,130,246,0.3)", color: "var(--accent)" }}
        >
          S
        </div>

        <div
          className="rounded-xl rounded-tl-sm flex-1 overflow-hidden"
          style={{ background: "var(--bg-card)", border: "1px solid var(--accent)40" }}
        >
          {/* Review header */}
          <div
            className="px-4 py-3 flex items-center justify-between"
            style={{ background: "rgba(59,130,246,0.06)", borderBottom: "1px solid var(--border)" }}
          >
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--accent)" }}>
                ⏸ SQL Review Required
              </div>
              <div className="text-xs mt-0.5" style={{ color: "var(--text-3)" }}>
                Developer mode — review before execution
              </div>
            </div>
            <div className="text-xs font-mono flex items-center gap-1.5" style={{ color: "var(--text-3)" }}>
              {confDot}{" "}
              <span style={{ color: confColor }}>{(confidence * 100).toFixed(0)}% confidence</span>
            </div>
          </div>

          <div className="p-4 flex flex-col gap-4">
            {/* Explanation */}
            {pending.explanation && (
              <p className="text-sm leading-relaxed" style={{ color: "var(--text-2)" }}>
                {pending.explanation}
              </p>
            )}

            {/* SQL display / edit */}
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-xs font-mono uppercase tracking-wider" style={{ color: "var(--text-3)" }}>
                  Generated SQL
                </span>
                <button
                  onClick={() => setMode(mode === "edit" ? "view" : "edit")}
                  className="text-xs font-mono transition-colors"
                  style={{ color: mode === "edit" ? "var(--amber)" : "var(--text-3)" }}
                >
                  {mode === "edit" ? "Cancel edit" : "Edit ✎"}
                </button>
              </div>

              {mode === "edit" ? (
                <textarea
                  value={editedSql}
                  onChange={e => setEditedSql(e.target.value)}
                  rows={8}
                  className="w-full rounded-lg p-3 text-xs font-mono resize-y outline-none transition-colors"
                  style={{ background: "var(--bg-deep)", border: "1px solid var(--amber)60", color: "var(--text-code)", lineHeight: "1.6" }}
                />
              ) : (
                <pre
                  className="rounded-lg p-3 text-xs font-mono overflow-x-auto leading-relaxed"
                  style={{ background: "var(--bg-deep)", border: "1px solid var(--border)", color: "var(--text-code)", margin: 0 }}
                >
                  {pending.generated_sql}
                </pre>
              )}
            </div>

            {/* Warnings */}
            {pending.validation_warnings && pending.validation_warnings.length > 0 && (
              <div className="rounded-lg p-3" style={{ background: "rgba(69,26,3,0.8)", border: "1px solid rgba(245,158,11,0.3)" }}>
                <div className="text-xs font-semibold mb-2" style={{ color: "var(--amber)" }}>
                  ⚠ Validation Warnings
                </div>
                {pending.validation_warnings.map((w, i) => (
                  <div key={i} className="text-xs" style={{ color: "var(--text-2)" }}>• {w}</div>
                ))}
              </div>
            )}

            {/* Regenerate feedback */}
            {mode === "regen" && (
              <div>
                <label className="block text-xs font-mono uppercase tracking-wider mb-1.5" style={{ color: "var(--text-3)" }}>
                  Feedback for regeneration
                </label>
                <textarea
                  value={feedback}
                  onChange={e => setFeedback(e.target.value)}
                  placeholder="e.g. Add a GROUP BY, filter by status = active..."
                  rows={3}
                  className="w-full rounded-lg px-3 py-2 text-sm resize-none outline-none"
                  style={{ background: "var(--bg-hover)", border: "1px solid var(--border)", color: "var(--text-1)" }}
                />
              </div>
            )}

            {/* Error */}
            {error && (
              <div className="text-xs rounded-lg px-3 py-2" style={{ background: "rgba(239,68,68,0.1)", border: "1px solid rgba(239,68,68,0.3)", color: "var(--red)" }}>
                {error}
              </div>
            )}

            {/* Action buttons */}
            <div className="flex gap-2 flex-wrap">
              <ReviewBtn
                label={mode === "edit" ? "✓ Execute Edited SQL" : "✓ Approve & Execute"}
                color="var(--green)"
                disabled={submitting}
                onClick={() => submit(mode === "edit" ? "edited" : "approved")}
              />
              {mode !== "edit" && (
                <ReviewBtn
                  label="↺ Regenerate"
                  color="var(--accent)"
                  disabled={submitting}
                  onClick={() => {
                    if (mode === "regen") submit("regenerate");
                    else setMode("regen");
                  }}
                />
              )}
              <ReviewBtn
                label="✕ Reject"
                color="var(--red)"
                disabled={submitting}
                onClick={() => submit("rejected")}
              />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function ReviewBtn({ label, color, disabled, onClick }: { label: string; color: string; disabled: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="px-4 py-2 rounded-lg text-xs font-semibold transition-all disabled:opacity-50 disabled:cursor-default"
      style={{ background: `${color}20`, border: `1px solid ${color}60`, color }}
      onMouseEnter={e => !disabled && ((e.currentTarget as HTMLElement).style.background = color)}
      onMouseLeave={e => ((e.currentTarget as HTMLElement).style.background = `${color}20`)}
      
    >
      {disabled ? "…" : label}
    </button>
  );
}
