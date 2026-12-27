import { useEffect, useState } from "react";
import { GiveWorkModal, HireAgentModal, SettingsModal } from "./components/Modals";
import SideDrawer, { type DrawerTab } from "./components/SideDrawer";
import TopBar from "./components/TopBar";
import { useOfficeSocket } from "./lib/useOfficeSocket";
import OfficeView from "./office/OfficeView";

const DRAWER_STORAGE_KEY = "vo.drawerOpen";

function readInitialDrawerOpen(): boolean {
  try {
    const saved = window.localStorage.getItem(DRAWER_STORAGE_KEY);
    if (saved === "true") return true;
    if (saved === "false") return false;
  } catch {
    // ignore storage errors
  }
  return window.innerWidth >= 1280;
}

export default function App() {
  const {
    connected,
    projects,
    agents,
    tasks,
    messages,
    escalations,
    settings,
    drivers,
    cost,
    agentLogs,
    toasts,
    error,
    refresh,
    dismissToast,
  } = useOfficeSocket();

  const [activeProjectId, setActiveProjectId] = useState("");
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("inspector");
  const [drawerOpen, setDrawerOpen] = useState<boolean>(readInitialDrawerOpen);
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [showGiveWork, setShowGiveWork] = useState(false);
  const [showHire, setShowHire] = useState(false);
  const [showSettings, setShowSettings] = useState(false);

  useEffect(() => {
    try {
      window.localStorage.setItem(DRAWER_STORAGE_KEY, String(drawerOpen));
    } catch {
      // ignore storage errors
    }
  }, [drawerOpen]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      const tag = el?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (document.querySelector('[role="dialog"]')) return;
      if (e.key === "]") {
        setDrawerOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const filteredTasks = activeProjectId
    ? tasks.filter((t) => t.project_id === activeProjectId)
    : tasks;
  const filteredMessages = activeProjectId
    ? messages.filter((m) => !m.project_id || m.project_id === activeProjectId)
    : messages;
  const alertCount = escalations.filter((e) => !e.resolved).length;
  const activeAgents = agents.filter((a) =>
    ["meeting", "coding", "reviewing", "testing"].includes(a.state)
  );

  return (
    <div className="gather-text flex h-screen flex-col overflow-hidden bg-gather-bg text-slate-100">
      <TopBar
        connected={connected}
        projects={projects}
        activeProjectId={activeProjectId}
        onSelectProject={setActiveProjectId}
        drivers={drivers}
        alertCount={alertCount}
        cost={cost}
        drawerOpen={drawerOpen}
        onToggleDrawer={() => setDrawerOpen((v) => !v)}
        onOpenGiveWork={() => setShowGiveWork(true)}
        onOpenHire={() => setShowHire(true)}
        onOpenSettings={() => setShowSettings(true)}
        onOpenAlerts={() => {
          setDrawerTab("handover");
          setDrawerOpen(true);
        }}
      />

      {error && (
        <div className="border-b border-rose-700 bg-rose-950/70 px-4 py-1.5 text-xs text-rose-200">
          Backend connection error: {error}. Make sure uvicorn is running on port 8000 (or double-click <code>start_office.bat</code>).
        </div>
      )}

      {activeAgents.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 border-b border-emerald-500/30 bg-emerald-950/40 px-4 py-1.5 text-[11px] text-emerald-100">
          <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-400" />
          <span className="font-semibold uppercase tracking-wide text-emerald-300">Live</span>
          {activeAgents.slice(0, 3).map((ag) => {
            const logs = agentLogs[ag.id] ?? [];
            const lastLog = logs.length > 0 ? logs[logs.length - 1] : "";
            return (
              <button
                key={ag.id}
                type="button"
                onClick={() => {
                  setSelectedAgentId(ag.id);
                  setDrawerTab("inspector");
                  setDrawerOpen(true);
                }}
                className="flex max-w-[420px] items-center gap-1.5 truncate rounded-full border border-emerald-500/30 bg-gather-panel/80 px-2.5 py-0.5 text-left transition hover:border-emerald-400 hover:text-white"
              >
                <span className="font-bold text-emerald-200">{ag.role}</span>
                <span className="text-gather-muted">•</span>
                <span className="truncate text-slate-200">{ag.status_text}</span>
                {lastLog && (
                  <>
                    <span className="text-gather-muted">•</span>
                    <span className="truncate font-mono text-[10px] text-emerald-300/90">
                      {lastLog.slice(0, 60)}
                    </span>
                  </>
                )}
              </button>
            );
          })}
        </div>
      )}

      <div className="relative flex min-h-0 flex-1">
        <OfficeView
          agents={agents}
          selectedAgentId={selectedAgentId}
          onSelectAgent={(id) => {
            setSelectedAgentId(id);
            setDrawerTab("inspector");
            setDrawerOpen(true);
          }}
        />

        {!drawerOpen && (
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            title="Show panel ( ] )"
            className="absolute right-0 top-1/2 z-30 flex -translate-y-1/2 items-center gap-1.5 rounded-l-xl border border-r-0 border-gather-line bg-gather-panel/95 px-3 py-2.5 text-xs font-bold text-white shadow-2xl backdrop-blur-md transition hover:bg-gather-raised"
          >
            <span>◀ Panel</span>
            {alertCount > 0 && (
              <span className="flex h-4 min-w-[16px] animate-pulse items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-bold text-white">
                {alertCount}
              </span>
            )}
          </button>
        )}

        <div
          className={`${drawerOpen ? "w-[400px]" : "w-0"} shrink-0 overflow-hidden`}
          style={{ transition: "width 200ms ease" }}
        >
          <SideDrawer
            tab={drawerTab}
            onTabChange={setDrawerTab}
            onCollapse={() => setDrawerOpen(false)}
            agents={agents}
            selectedAgentId={selectedAgentId}
            onSelectAgent={setSelectedAgentId}
            tasks={filteredTasks}
            selectedTaskId={selectedTaskId}
            onSelectTask={setSelectedTaskId}
            messages={filteredMessages}
            escalations={escalations}
            agentLogs={agentLogs}
            onRefresh={() => void refresh()}
          />
        </div>
      </div>

      {/* Live Toast Notifications */}
      <div
        className={`fixed bottom-4 z-40 flex flex-col gap-2 transition-all duration-200 ${
          drawerOpen ? "right-[26rem]" : "right-4"
        }`}
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            onClick={() => {
              if (t.kind !== "error") {
                if (t.taskId) setSelectedTaskId(t.taskId);
                setDrawerTab("handover");
                setDrawerOpen(true);
              }
              dismissToast(t.id);
            }}
            className={`cursor-pointer rounded-xl border px-3.5 py-2.5 text-xs shadow-xl backdrop-blur ${
              t.kind === "hitl" || t.kind === "error"
                ? "border-rose-500 bg-rose-950/95 text-rose-100"
                : "border-emerald-500 bg-emerald-950/95 text-emerald-100"
            }`}
          >
            <p className="font-bold">{t.title}</p>
            <p className="mt-0.5 text-[11px] opacity-90">{t.detail}</p>
          </div>
        ))}
      </div>

      {showGiveWork && (
        <GiveWorkModal
          projects={projects}
          activeProjectId={activeProjectId}
          drivers={drivers}
          onClose={() => setShowGiveWork(false)}
          onSubmitted={(pid) => {
            setActiveProjectId(pid);
            setDrawerTab("chat");
            setDrawerOpen(true);
            void refresh();
          }}
        />
      )}
      {showHire && (
        <HireAgentModal
          onClose={() => setShowHire(false)}
          onHired={() => void refresh()}
        />
      )}
      {showSettings && (
        <SettingsModal
          settings={settings}
          drivers={drivers}
          onClose={() => setShowSettings(false)}
          onSaved={() => void refresh()}
        />
      )}
    </div>
  );
}
