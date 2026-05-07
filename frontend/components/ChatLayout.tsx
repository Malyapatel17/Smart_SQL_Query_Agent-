"use client";
import { useState, useRef, useEffect } from "react";
import { useAppState } from "@/lib/store";
import { api } from "@/lib/api";
import Sidebar from "./Sidebar";
import MessageBubble from "./MessageBubble";
import ReviewPanel from "./ReviewPanel";

export default function ChatLayout() {
  const { state, dispatch } = useAppState();
  const session = state.session!;
  const [input, setInput]   = useState("");
  const bottomRef           = useRef<HTMLDivElement>(null);
  const textareaRef         = useRef<HTMLTextAreaElement>(null);

  // Auto-scroll to bottom on new message
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [state.turns, state.pendingReview, state.isLoading]);

  async function sendMessage(e?: React.FormEvent) {
    e?.preventDefault();
    const question = input.trim();
    if (!question || state.isLoading) return;

    setInput("");
    if (textareaRef.current) { textareaRef.current.style.height = "auto"; }
    dispatch({ type: "SET_PENDING_QUESTION", question });
    dispatch({ type: "SET_LOADING", loading: true });
    dispatch({ type: "SET_ERROR", error: null });

    try {
      const res = await api.query(session.session_id, question);

      // Developer mode: awaiting review
      if (res.awaiting_review) {
        dispatch({ type: "SET_PENDING_REVIEW", response: { ...res, question } });
        return;
      }

      // Normal response
      dispatch({
        type: "ADD_TURN",
        turn: {
          id: Date.now().toString(),
          question,
          response: res,
          timestamp: new Date(),
        },
      });

      if (res.turns_remaining !== undefined) {
        dispatch({ type: "UPDATE_SESSION", turns_remaining: res.turns_remaining, warn: res.warn });
      }
    } catch (err: any) {
      dispatch({ type: "SET_ERROR", error: err.message || "Request failed" });
    }
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  }

  const isExpired = session.turns_remaining === 0;
  const canSend   = !state.isLoading && !isExpired && !state.pendingReview;

  return (
    <div className="h-full flex flex-col">
      {/* Top bar */}
      <header
        className="flex items-center justify-between px-4"
        style={{
          height: "52px",
          background: "var(--bg-panel)",
          borderBottom: "1px solid var(--border)",
          flexShrink: 0,
        }}
      >
        <div className="font-display font-black text-base tracking-tight" style={{ color: "var(--text-1)" }}>
          🗄 SQL<span style={{ color: "var(--accent)" }}>Agent</span>
        </div>
        <div
          className="flex items-center gap-2 px-3 py-1 rounded-full font-mono text-xs"
          style={{ background: "var(--bg-card)", border: "1px solid var(--border)", color: "var(--text-2)" }}
        >
          <span
            className="w-1.5 h-1.5 rounded-full"
            style={{ background: "var(--green)", boxShadow: "0 0 5px var(--green)" }}
          />
          {session.database_type} · {session.database_name}
        </div>
      </header>

      {/* Body: sidebar + chat */}
      <div className="flex flex-1 min-h-0 overflow-hidden">
        <Sidebar />

        {/* Main chat column */}
        <div className="flex flex-col flex-1 min-h-0 overflow-hidden">
          {/* Messages */}
          <div
            className="flex-1 overflow-y-auto"
            style={{ scrollbarWidth: "thin", scrollbarColor: "var(--border) transparent" }}
          >
            <div className="max-w-3xl mx-auto px-8 py-6 flex flex-col gap-5">
            {/* Session welcome card */}
            <div
              className="rounded-xl p-4 text-sm leading-relaxed"
              style={{ background: "var(--bg-card)", border: "1px solid var(--border)", maxWidth: "600px" }}
            >
              <div className="font-display font-bold text-sm mb-2" style={{ color: "var(--text-1)" }}>
                🗄 Connected to {session.database_type} ({session.database_name})
              </div>
              <div style={{ color: "var(--text-2)" }}>
                Found{" "}
                <span className="font-semibold" style={{ color: "var(--accent)" }}>
                  {session.table_count} tables
                </span>
                . Ask me anything about your data.{" "}
                <span style={{ color: "var(--amber)" }}>{session.turn_limit} questions</span> available this session.
              </div>
              {session.mode === "developer" && (
                <div
                  className="mt-2 text-xs px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5"
                  style={{ background: "var(--accent-glow)", border: "1px solid rgba(59,130,246,0.3)", color: "var(--accent)" }}
                >
                  ⚙️ Developer mode — each SQL query will require your approval
                </div>
              )}
            </div>

            {/* Turn history */}
            {state.turns.map(turn => (
              <MessageBubble key={turn.id} turn={turn} sessionId={session.session_id} />
            ))}

            {/* Pending review (developer mode) */}
            {state.pendingReview && (
              <ReviewPanel pending={state.pendingReview} sessionId={session.session_id} />
            )}

            {/* Pending question — appears immediately on send */}
            {state.pendingQuestion && (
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
                  {state.pendingQuestion}
                </div>
              </div>
            )}

            {/* Loading indicator */}
            {state.isLoading && (
              <div className="flex gap-2.5 items-start">
                <div
                  className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0 font-display"
                  style={{ background: "var(--accent-glow)", border: "1px solid rgba(59,130,246,0.3)", color: "var(--accent)" }}
                >
                  S
                </div>
                <div
                  className="rounded-xl rounded-tl-sm px-4 py-3 flex items-center gap-2"
                  style={{ background: "var(--bg-card)", border: "1px solid var(--border)" }}
                >
                  <span className="text-xs" style={{ color: "var(--text-3)" }}>Generating SQL and querying…</span>
                  <LoadingDots />
                </div>
              </div>
            )}

            {/* Error */}
            {state.error && (
              <div
                className="rounded-xl px-4 py-3 text-sm max-w-lg"
                style={{ background: "rgba(239,68,68,0.08)", border: "1px solid rgba(239,68,68,0.3)", color: "var(--red)" }}
              >
                {state.error}
              </div>
            )}

            {/* Session expired */}
            {isExpired && (
              <div
                className="rounded-xl p-5 text-sm text-center max-w-md mx-auto"
                style={{ background: "var(--bg-card)", border: "1px solid var(--border)" }}
              >
                <div className="font-display font-bold mb-2" style={{ color: "var(--amber)" }}>
                  Session Limit Reached
                </div>
                <p className="text-xs mb-4" style={{ color: "var(--text-3)" }}>
                  You've used all {session.turn_limit} questions in this session.
                </p>
                <button
                  onClick={() => dispatch({ type: "RESET" })}
                  className="px-4 py-2 rounded-lg text-sm font-semibold"
                  style={{ background: "var(--accent)", color: "#fff" }}
                >
                  Start New Session
                </button>
              </div>
            )}

            <div ref={bottomRef} />
            </div> {/* end centered wrapper */}
          </div>

          {/* Warning banner */}
          {session.warn && !isExpired && (
            <div style={{ flexShrink: 0 }}>
              <div className="max-w-3xl mx-auto px-8 mb-1">
                <div
                  className="px-3 py-2 rounded-lg flex items-center gap-2 text-xs"
                  style={{ background: "var(--amber-dim, rgba(69,26,3,0.8))", border: "1px solid rgba(245,158,11,0.3)", color: "var(--amber)" }}
                >
                  ⚠ 1 question remaining in this session
                </div>
              </div>
            </div>
          )}

          {/* Input */}
          <div
            className="py-4"
            style={{ borderTop: "1px solid var(--border)", background: "var(--bg-panel)", flexShrink: 0 }}
          >
            <div className="max-w-3xl mx-auto px-8">
            <form onSubmit={sendMessage} className="flex gap-3 items-end">
              <textarea
                ref={textareaRef}
                value={input}
                onChange={e => {
                  setInput(e.target.value);
                  e.target.style.height = "auto";
                  e.target.style.height = Math.min(e.target.scrollHeight, 120) + "px";
                }}
                onKeyDown={handleKeyDown}
                disabled={!canSend}
                placeholder={
                  isExpired
                    ? "Session expired — start a new session"
                    : state.pendingReview
                    ? "Waiting for SQL review…"
                    : "Ask anything about your data… (Enter to send)"
                }
                rows={1}
                className="flex-1 rounded-xl px-4 py-3 text-sm resize-none outline-none transition-colors leading-relaxed disabled:opacity-50"
                style={{
                  background: "var(--bg-card)",
                  border: "1px solid var(--border)",
                  color: "var(--text-1)",
                  minHeight: "46px",
                  maxHeight: "120px",
                }}
                onFocus={e => (e.target.style.borderColor = "rgba(59,130,246,0.6)")}
                onBlur={e => (e.target.style.borderColor = "var(--border)")}
              />
              <button
                type="submit"
                disabled={!canSend || !input.trim()}
                className="rounded-xl flex items-center justify-center transition-all flex-shrink-0 disabled:opacity-40 disabled:cursor-default"
                style={{ width: "46px", height: "46px", background: "var(--accent)", border: "none" }}
                onMouseEnter={e => !(!canSend || !input.trim()) && ((e.currentTarget as HTMLElement).style.background = "var(--accent-dim)")}
                onMouseLeave={e => ((e.currentTarget as HTMLElement).style.background = "var(--accent)")}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="white">
                  <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
                </svg>
              </button>
            </form>
            </div> {/* end centered wrapper */}
          </div>
        </div>
      </div>
    </div>
  );
}

function LoadingDots() {
  return (
    <div className="flex gap-1">
      {[0, 1, 2].map(i => (
        <span
          key={i}
          className="w-1.5 h-1.5 rounded-full"
          style={{
            background: "var(--text-3)",
            animation: `pulse 1.2s ease-in-out ${i * 0.2}s infinite`,
          }}
        />
      ))}
      <style>{`
        @keyframes pulse {
          0%, 80%, 100% { opacity: 0.3; transform: scale(0.8); }
          40% { opacity: 1; transform: scale(1); }
        }
      `}</style>
    </div>
  );
}
