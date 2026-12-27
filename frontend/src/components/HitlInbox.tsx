import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  fetchTasks,
  resumeTask,
  type Task,
} from "../lib/api";

export default function HitlInbox() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyTaskId, setBusyTaskId] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setTasks((await fetchTasks()).filter((t) => t.status === "needs_human"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const handleResume = async (task: Task) => {
    const answer = window.prompt(
      `Provide a human answer to resume task ${task.task_id}:`
    );
    if (answer === null) return; // cancelled
    setBusyTaskId(task.task_id);
    setError(null);
    try {
      await resumeTask(task.task_id, answer);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusyTaskId(null);
    }
  };

  return (
    <section aria-label="HITL inbox" className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold text-slate-100">
          HITL Inbox{" "}
          <span className="text-sm font-normal text-slate-400">
            ({tasks.length} waiting)
          </span>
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
          className="rounded-md border border-rose-700 bg-rose-900/40 px-4 py-3 text-sm text-rose-200"
        >
          {error}
        </div>
      )}

      {loading && tasks.length === 0 ? (
        <p className="text-sm text-slate-400">Loading…</p>
      ) : tasks.length === 0 ? (
        <p className="text-sm text-slate-400">
          No tasks are waiting for a human right now.
        </p>
      ) : (
        <ul className="space-y-2">
          {tasks.map((task) => (
            <li
              key={task.task_id}
              className="flex items-center justify-between rounded-md border border-slate-600 bg-slate-800/60 px-4 py-3"
            >
              <span className="break-all font-mono text-sm text-slate-100">
                {task.task_id}
              </span>
              <button
                type="button"
                onClick={() => void handleResume(task)}
                disabled={busyTaskId === task.task_id}
                className="shrink-0 rounded-md bg-fuchsia-600 px-3 py-1.5 text-sm font-medium text-white transition hover:bg-fuchsia-500 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {busyTaskId === task.task_id
                  ? "Resuming…"
                  : "Resume with Human Answer"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
