import { useState } from "react";
import KanbanBoard from "./components/KanbanBoard";
import CostMeter from "./components/CostMeter";
import HitlInbox from "./components/HitlInbox";
import { API_BASE } from "./lib/api";

type Tab = "board" | "cost" | "hitl";

const TABS: { id: Tab; label: string }[] = [
  { id: "board", label: "Kanban Board" },
  { id: "cost", label: "Cost Meter" },
  { id: "hitl", label: "HITL Inbox" },
];

/** Views named in the design doc that have no backing endpoint yet. */
const COMING_SOON = ["Agent Roster", "Communication Log", "Diff/Test Viewer"];

export default function App() {
  const [tab, setTab] = useState<Tab>("board");

  return (
    <div className="min-h-screen bg-slate-900 text-slate-100">
      <header className="border-b border-slate-700 bg-slate-800/80 px-6 py-4">
        <h1 className="text-xl font-bold">Virtual AI Office</h1>
        <p className="text-xs text-slate-400">
          Dashboard · API base: {API_BASE}
        </p>
      </header>

      <nav
        aria-label="Dashboard tabs"
        className="flex gap-1 border-b border-slate-700 bg-slate-800/40 px-6"
      >
        {TABS.map(({ id, label }) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            aria-current={tab === id ? "page" : undefined}
            className={`rounded-t-md px-4 py-2.5 text-sm font-medium transition ${
              tab === id
                ? "bg-slate-900 text-slate-100"
                : "text-slate-400 hover:bg-slate-800 hover:text-slate-200"
            }`}
          >
            {label}
          </button>
        ))}
      </nav>

      <main className="mx-auto max-w-7xl px-6 py-6">
        {tab === "board" && <KanbanBoard />}
        {tab === "cost" && <CostMeter />}
        {tab === "hitl" && <HitlInbox />}

        <section
          aria-label="Coming soon"
          className="mt-10 rounded-lg border border-dashed border-slate-700 bg-slate-800/30 px-4 py-3 text-sm text-slate-400"
        >
          <p className="font-semibold text-slate-300">Coming soon</p>
          <p>
            The following views from the design doc have no backing API
            endpoints yet: {COMING_SOON.join(", ")}.
          </p>
        </section>
      </main>
    </div>
  );
}
