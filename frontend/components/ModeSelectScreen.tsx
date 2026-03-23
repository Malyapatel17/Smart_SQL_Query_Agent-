"use client";
import { useAppState } from "@/lib/store";
import { Mode } from "@/lib/api";

export default function ModeSelectScreen() {
  const { dispatch } = useAppState();

  return (
    <div className="h-full flex flex-col items-center justify-center gap-10 px-6 p-[5px]" style={{ background: "var(--bg-deep)" }}>
      <div className="text-center">
        <div className="font-display font-black text-3xl mb-2 tracking-tight" style={{ color: "var(--text-1)" }}>
          🗄 SQL<span style={{ color: "var(--accent)" }}>Agent</span>
        </div>
        <p className="text-sm" style={{ color: "var(--text-3)" }}>Natural language to SQL — powered by Gemini</p>
      </div>

      <div className="text-xs font-semibold tracking-widest uppercase" style={{ color: "var(--text-3)" }}>
        Select your mode
      </div>

      <div className="flex gap-5 w-full max-w-2xl">
        <ModeCard
          mode="user"
          icon="👤"
          title="User"
          subtitle="Streamlined experience"
          description="SQL is auto-approved after validation. Ask your question and get results instantly — no review steps."
          features={["Auto-approves validated SQL", "Instant results", "5 questions per session"]}
          onSelect={(m) => dispatch({ type: "SELECT_MODE", mode: m })}
        />
        <ModeCard
          mode="developer"
          icon="⚙️"
          title="Developer"
          subtitle="Full control"
          description="Review and approve every SQL query before it executes. Edit, regenerate, or reject queries."
          features={["Review SQL before execution", "Edit queries manually", "Regenerate with feedback"]}
          accent
          onSelect={(m) => dispatch({ type: "SELECT_MODE", mode: m })}
        />
      </div>

      <p className="text-xs" style={{ color: "var(--text-3)" }}>Mode cannot be changed during a session</p>
    </div>
  );
}

function ModeCard({ mode, icon, title, subtitle, description, features, accent, onSelect }: {
  mode: Mode; icon: string; title: string; subtitle: string;
  description: string; features: string[]; accent?: boolean;
  onSelect: (m: Mode) => void;
}) {
  return (
    <button
      onClick={() => onSelect(mode)}
      className="flex-1 text-left rounded-xl p-6 transition-all duration-200"
      style={{ background: "var(--bg-panel)", border: `1px solid ${accent ? "var(--accent)" : "var(--border)"}`, boxShadow: accent ? "0 0 30px var(--accent-glow)" : "none" }}
      onMouseEnter={e => { const el = e.currentTarget as HTMLElement; el.style.borderColor = "var(--accent)"; el.style.transform = "translateY(-2px)"; el.style.boxShadow = "0 8px 32px var(--accent-glow)"; }}
      onMouseLeave={e => { const el = e.currentTarget as HTMLElement; el.style.borderColor = accent ? "var(--accent)" : "var(--border)"; el.style.transform = "none"; el.style.boxShadow = accent ? "0 0 30px var(--accent-glow)" : "none"; }}
    >
      <div className="text-3xl mb-4">{icon}</div>
      <div className="font-display font-bold text-lg mb-1" style={{ color: accent ? "var(--accent)" : "var(--text-1)" }}>{title}</div>
      <div className="text-xs mb-3" style={{ color: "var(--text-3)" }}>{subtitle}</div>
      <p className="text-sm leading-relaxed mb-5" style={{ color: "var(--text-2)" }}>{description}</p>
      <div className="flex flex-col gap-2">
        {features.map(f => (
          <div key={f} className="flex items-center gap-2 text-xs" style={{ color: "var(--text-3)" }}>
            <span style={{ color: "var(--green)" }}>✓</span>{f}
          </div>
        ))}
      </div>
      <div className="mt-6 py-2 px-4 rounded-lg text-sm font-semibold text-center transition-all"
        style={{ background: accent ? "var(--accent)" : "var(--bg-hover)", color: accent ? "#fff" : "var(--text-2)", border: `1px solid ${accent ? "var(--accent)" : "var(--border)"}` }}>
        Select {title} Mode →
      </div>
    </button>
  );
}
