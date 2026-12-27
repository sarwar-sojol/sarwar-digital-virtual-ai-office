import { useCallback, useEffect, useState } from "react";
import { ApiError, fetchTasks, type Task } from "../lib/api";

/** Column order: backlog → done, left to right (the state-machine chain). */
const COLUMNS: { status: string; label: string; accent: string }[] = [
  { status: "backlog", label: "Backlog", accent: "bg-slate-400" },
  { status: "assigned", label: "Assigned", accent: "bg-sky-500" },
  { status: "in_progress", label: "In Progress", accent: "bg-amber-500" },
  { status: "in_review", label: "In Review", accent: "bg-indigo-500" },
  { status: "testing", label: "Testing", accent: "bg-cyan-500" },
  { status: "blocked", label: "Blocked", accent: "bg-rose-500" },
  { status: "needs_human", label: "Needs Human", accent: "bg-fuchsia-500" },
  { status: "done", label: "Done", accent: "bg-emerald-500" },
];

interface KanbanBoardProps {
  /**
   * Optional tasks supplier (e.g. shared cache from the parent). When
   * omitted the board fetches `GET /tasks` itself.
   */
  tasks?: Task[];
}

export default function KanbanBoard({ tasks: externalTasks }: KanbanBoardProps) {
  const [internalTasks, setInternalTasks] = useState<Task[] | null>(null);
  const [loading, setLoading] = useState(!externalTasks);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setInternalTasks(await fetchTasks());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  // Fetch on mount only when no external tasks are supplied.
  useEffect(() => {
    if (externalTasks === undefined) void refresh();
  }, [externalTasks, refresh]);

  const tasks = externalTasks ?? internalTasks;
  const showLoader = loading && tasks === null;

  return (
    <section aria-label="Kanban board">
      <div className="mb-4 flex items-center justify-between">
        <h2 className="text-lg font-semibold text-slate-100">
          Task Board
        </h2>
        <button
          type="button"
          onClick={() => void refresh()}
          disabled={loading}
          className="rounded-md border border-slate-600 bg-slate-700 px-3 py-1.5 text-sm font-medium text-slate-100 transition hover:bg-slate-600 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {loading ? "Refreshing…" : "Refresh"}
        </button>
      </div>

      {error && (
        <div
          role="alert"
          className="mb-4 rounded-md border border-rose-700 bg-rose-900/40 px-4 py-3 text-sm text-rose-200"
        >
          Failed to load tasks: {error}
        </div>
      )}

      {showLoader ? (
        <p className="text-sm text-slate-400">Loading tasks…</p>
      ) : (
        <div className="flex gap-4 overflow-x-auto pb-2">
          {COLUMNS.map(({ status, label, accent }) => {
            const columnTasks = (tasks ?? []).filter((t) => t.status === status);
            // Unknown statuses (defensive) still render, grouped at the end.
            return (
              <div
                key={status}
                className="flex w-56 shrink-0 flex-col rounded-lg border border-slate-700 bg-slate-800/60"
              >
                <div className="flex items-center gap-2 border-b border-slate-700 px-3 py-2">
                  <span
                    className={`h-2.5 w-2.5 rounded-full ${accent}`}
                    aria-hidden="true"
                  />
                  <span className="text-sm font-semibold text-slate-200">
                    {label}
                  </span>
                  <span className="ml-auto rounded-full bg-slate-700 px-2 py-0.5 text-xs text-slate-300">
                    {columnTasks.length}
                  </span>
                </div>
                <div className="flex flex-col gap-2 p-2">
                  {columnTasks.length === 0 ? (
                    <p className="px-1 py-2 text-xs italic text-slate-500">
                      No tasks
                    </p>
                  ) : (
                    columnTasks.map((task) => (
                      <article
                        key={task.task_id}
                        className="rounded-md border border-slate-600 bg-slate-700/60 px-3 py-2"
                      >
                        <p className="break-all font-mono text-sm text-slate-100">
                          {task.task_id}
                        </p>
                      </article>
                    ))
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Defensive: surface tasks whose status is not in the known chain. */}
      {(tasks ?? [])
        .filter((t) => !COLUMNS.some((c) => c.status === t.status))
        .length > 0 && (
        <div className="mt-4 rounded-md border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-400">
          {`Tasks with unrecognised status: ` +
            (tasks ?? [])
              .filter((t) => !COLUMNS.some((c) => c.status === t.status))
              .map((t) => `${t.task_id} (${t.status})`)
              .join(", ")}
        </div>
      )}
    </section>
  );
}
