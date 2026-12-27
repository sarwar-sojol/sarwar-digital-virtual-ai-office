import type { DriverStatus, Project } from "../lib/officeApi";

interface TopBarProps {
  connected: boolean;
  projects: Project[];
  activeProjectId: string;
  onSelectProject: (id: string) => void;
  drivers: DriverStatus | null;
  alertCount: number;
  cost: { total_spent: number; remaining_budget: number; total_tokens?: number };
  drawerOpen: boolean;
  onToggleDrawer: () => void;
  onOpenGiveWork: () => void;
  onOpenHire: () => void;
  onOpenSettings: () => void;
  onOpenAlerts: () => void;
}

export default function TopBar({
  connected,
  projects,
  activeProjectId,
  onSelectProject,
  drivers,
  alertCount,
  cost,
  drawerOpen,
  onToggleDrawer,
  onOpenGiveWork,
  onOpenHire,
  onOpenSettings,
  onOpenAlerts,
}: TopBarProps) {
  const mode = drivers?.resolved_mode ?? "demo";
  const modeColor =
    mode === "cli"
      ? "bg-emerald-500/20 text-emerald-300 border-emerald-500/40"
      : mode === "api"
      ? "bg-sky-500/20 text-sky-300 border-sky-500/40"
      : "bg-amber-500/20 text-amber-300 border-amber-500/40";

  return (
    <header className="flex flex-wrap items-center gap-3 border-b border-gather-raised/90 bg-gather-panel/95 px-4 py-2.5 backdrop-blur">
      <div className="flex items-center gap-2.5">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-gather-accentHover via-fuchsia-500 to-amber-400 text-sm font-black text-gather-bg shadow-lg shadow-gather-accentHover/20">
          SD
        </div>
        <div>
          <h1 className="bg-gradient-to-r from-white via-violet-100 to-amber-200 bg-clip-text text-sm font-bold tracking-wide text-transparent">
            Sarwar Digital
          </h1>
          <div className="flex items-center gap-1.5 text-[11px] text-gather-muted">
            <span>CEO: Sojol</span>
            <span>·</span>
            <span
              className={`h-2 w-2 rounded-full ${
                connected ? "bg-emerald-400" : "bg-rose-400"
              }`}
            />
            <span>{connected ? "Live" : "Reconnecting…"}</span>
            <span>·</span>
            <span>{(cost.total_tokens ?? Math.round(cost.total_spent)).toLocaleString()} tok</span>
          </div>
        </div>
      </div>

      <select
        aria-label="Active project"
        value={activeProjectId}
        onChange={(e) => onSelectProject(e.target.value)}
        className="ml-2 rounded-md border border-gather-line bg-gather-raised px-2.5 py-1.5 text-xs text-slate-100 focus:border-gather-accentHover focus:outline-none"
      >
        <option value="">All Projects</option>
        {projects.map((p) => (
          <option key={p.id} value={p.id}>
            📁 {p.name}
          </option>
        ))}
      </select>

      <span
        className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wider ${modeColor}`}
      >
        {mode === "demo" ? "Demo Mode" : mode === "cli" ? "Local CLI" : "API Mode"}
      </span>

      <div className="ml-auto flex items-center gap-2">
        <button
          type="button"
          onClick={onOpenGiveWork}
          className="rounded-xl bg-gather-accent px-3.5 py-1.5 text-xs font-bold text-white shadow transition hover:bg-gather-accentHover"
        >
          + Give Work
        </button>
        <button
          type="button"
          onClick={onOpenHire}
          className="rounded-xl border border-gather-line bg-gather-raised px-3 py-1.5 text-xs font-bold text-slate-100 transition hover:bg-gather-line"
        >
          + Hire Agent
        </button>
        <button
          type="button"
          onClick={onOpenSettings}
          className="rounded-xl border border-gather-line bg-gather-raised px-3 py-1.5 text-xs font-semibold text-slate-200 transition hover:bg-gather-line"
        >
          ⚡ FreeLLMAPI / Settings
        </button>
        <button
          type="button"
          onClick={onToggleDrawer}
          aria-pressed={drawerOpen}
          title="Toggle panel ( ] )"
          className={`rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
            drawerOpen
              ? "border-gather-accentHover bg-gather-accent text-white"
              : "border-gather-line bg-gather-raised text-slate-200 hover:bg-gather-line"
          }`}
        >
          {drawerOpen ? "Hide Panel" : "Show Panel"}
        </button>
        <button
          type="button"
          onClick={onOpenAlerts}
          aria-label="Notifications"
          className="relative rounded-md border border-gather-line bg-gather-raised px-2.5 py-1.5 text-xs text-slate-200 transition hover:bg-gather-line"
        >
          🔔
          {alertCount > 0 && (
            <span className="absolute -right-1.5 -top-1.5 flex h-4 min-w-[16px] animate-pulse items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-bold text-white">
              {alertCount}
            </span>
          )}
        </button>
      </div>
    </header>
  );
}
