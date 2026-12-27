import { useEffect, useMemo, useState } from "react";
import {
  officeApi,
  type Agent,
  type Escalation,
  type Message,
  type OfficeTask,
} from "../lib/officeApi";

export type DrawerTab = "inspector" | "kanban" | "chat" | "handover";
type BoardFilter = "all" | "active" | "needs_human" | "done";

interface SideDrawerProps {
  tab: DrawerTab;
  onTabChange: (t: DrawerTab) => void;
  onCollapse: () => void;
  agents: Agent[];
  selectedAgentId: string | null;
  onSelectAgent: (id: string) => void;
  tasks: OfficeTask[];
  selectedTaskId: string | null;
  onSelectTask: (id: string) => void;
  messages: Message[];
  escalations: Escalation[];
  agentLogs: Record<string, string[]>;
  onRefresh: () => void;
}

const STATUS_BADGE: Record<string, string> = {
  backlog: "bg-slate-600 text-slate-100",
  assigned: "bg-sky-600 text-white",
  in_progress: "bg-amber-600 text-white",
  in_review: "bg-indigo-600 text-white",
  testing: "bg-cyan-600 text-white",
  blocked: "bg-rose-700 text-white",
  needs_human: "bg-fuchsia-600 text-white",
  done: "bg-emerald-600 text-white",
};

export default function SideDrawer({
  tab,
  onTabChange,
  onCollapse,
  agents,
  selectedAgentId,
  onSelectAgent,
  tasks,
  selectedTaskId,
  onSelectTask,
  messages,
  escalations,
  agentLogs,
  onRefresh,
}: SideDrawerProps) {
  const [chatText, setChatText] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [answerText, setAnswerText] = useState("");
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [confirmRemoveId, setConfirmRemoveId] = useState<string | null>(null);
  const [requestChangesTaskId, setRequestChangesTaskId] = useState<string | null>(null);
  const [feedbackText, setFeedbackText] = useState("");
  const [busyAction, setBusyAction] = useState(false);
  const [boardFilter, setBoardFilter] = useState<BoardFilter>("all");

  // Reset inline confirm/feedback state when selection changes
  useEffect(() => {
    setConfirmRemoveId(null);
    setActionError(null);
  }, [selectedAgentId]);

  useEffect(() => {
    setRequestChangesTaskId(null);
    setFeedbackText("");
    setActionError(null);
  }, [selectedTaskId]);

  const agentRoleMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const a of agents) {
      map[a.id] = a.role;
    }
    return map;
  }, [agents]);

  const selectedAgent =
    agents.find((a) => a.id === selectedAgentId) ?? agents[0] ?? null;
  const selectedTask =
    tasks.find((t) => t.task_id === selectedTaskId) ??
    tasks.find((t) => t.status === "needs_human" || t.status === "done") ??
    tasks[0] ??
    null;

  const filteredTasks = useMemo(() => {
    if (boardFilter === "all") return tasks;
    if (boardFilter === "done") return tasks.filter((t) => t.status === "done");
    if (boardFilter === "needs_human")
      return tasks.filter((t) => t.status === "needs_human" || t.status === "blocked");
    return tasks.filter((t) => t.status !== "done" && t.status !== "needs_human");
  }, [boardFilter, tasks]);

  const openAlerts = escalations.filter((e) => !e.resolved).length;

  const sendDirectChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedAgent || !chatText.trim()) return;
    setChatBusy(true);
    setActionError(null);
    try {
      await officeApi.chatAgent(selectedAgent.id, chatText.trim());
      setChatText("");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setChatBusy(false);
    }
  };

  const handleCancel = async (taskId: string) => {
    setBusyAction(true);
    setActionError(null);
    try {
      await officeApi.cancelTask(taskId);
      setActionMsg(`Stopped task ${taskId}`);
      onRefresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const handleQuickRetry = async (taskId: string) => {
    setBusyAction(true);
    setActionError(null);
    try {
      await officeApi.resumeTask(taskId, "Retry requested by Sojol", true);
      setActionMsg(`Retrying task ${taskId}`);
      onRefresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const handleApprove = async (taskId: string, merge = false) => {
    setBusyAction(true);
    setActionError(null);
    try {
      const res = await officeApi.approveTask(taskId, merge);
      setActionMsg(
        res.merged && res.branch
          ? `Approved & merged branch ${res.branch} into repo!`
          : `Approved ${taskId}`
      );
      onRefresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const submitRequestChanges = async (taskId: string) => {
    const fb = feedbackText.trim();
    if (!fb) {
      setActionError("Please enter feedback describing the requested changes.");
      return;
    }
    setBusyAction(true);
    setActionError(null);
    try {
      const res = await officeApi.requestChanges(taskId, fb);
      setRequestChangesTaskId(null);
      setFeedbackText("");
      setActionMsg(
        res.revision_task_id
          ? `Feedback sent — revision task ${res.revision_task_id} queued`
          : `Feedback sent for ${taskId}`
      );
      onRefresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const handleResume = async (taskId: string, retry: boolean) => {
    setBusyAction(true);
    setActionError(null);
    try {
      await officeApi.resumeTask(taskId, answerText.trim() || "Approved by Sojol", retry);
      setAnswerText("");
      setActionMsg(retry ? `Sent ${taskId} back for retry` : `Resolved ${taskId}`);
      onRefresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const confirmFireAgent = async (agent: Agent) => {
    setBusyAction(true);
    setActionError(null);
    try {
      await officeApi.deleteAgent(agent.id);
      setConfirmRemoveId(null);
      onRefresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const tabs: { id: DrawerTab; label: string }[] = [
    { id: "inspector", label: "Inspector" },
    { id: "kanban", label: `Board (${tasks.length})` },
    { id: "chat", label: "Chat" },
    {
      id: "handover",
      label: openAlerts > 0 ? `Diff (${openAlerts}!)` : "Diff",
    },
  ];

  return (
    <aside className="flex h-full w-[400px] shrink-0 flex-col border-l border-gather-raised bg-gather-panel">
      <div className="flex items-stretch border-b border-gather-raised bg-gather-panel/90">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => onTabChange(t.id)}
            className={`flex-1 py-2.5 text-xs font-semibold transition ${
              tab === t.id
                ? "border-b-2 border-gather-accentHover bg-gather-raised/70 text-white"
                : "text-gather-muted hover:text-slate-200"
            }`}
          >
            {t.label}
          </button>
        ))}
        <button
          type="button"
          onClick={onCollapse}
          aria-label="Hide panel"
          title="Hide panel ( ] )"
          className="border-l border-gather-raised px-3 text-sm font-bold text-gather-muted transition hover:bg-gather-raised hover:text-white"
        >
          »
        </button>
      </div>

      <div className="flex-1 overflow-y-auto overflow-x-hidden p-3 text-xs">
        {actionError && (
          <div
            role="alert"
            className="mb-3 flex items-start justify-between gap-2 rounded-lg border border-rose-500/60 bg-rose-950/60 px-2.5 py-2 text-rose-200"
          >
            <span>{actionError}</span>
            <button
              type="button"
              onClick={() => setActionError(null)}
              className="shrink-0 text-rose-300 hover:text-white"
              aria-label="Dismiss error"
            >
              ✕
            </button>
          </div>
        )}

        {tab === "inspector" && (
          <div className="space-y-3">
            {/* Compact scrollable roster showing Role names */}
            <div className="max-h-36 overflow-y-auto pr-1">
              <div className="flex flex-wrap gap-1.5">
                {agents.map((a) => (
                  <button
                    key={a.id}
                    type="button"
                    onClick={() => onSelectAgent(a.id)}
                    title={a.role}
                    className={`flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] transition ${
                      selectedAgent?.id === a.id
                        ? "border-yellow-400 bg-gather-raised text-white"
                        : "border-gather-line bg-gather-raised/50 text-slate-300 hover:bg-gather-raised"
                    }`}
                  >
                    <span
                      className="h-2 w-2 rounded-full"
                      style={{ backgroundColor: a.color }}
                    />
                    <span className="font-medium">{a.role}</span>
                  </button>
                ))}
              </div>
            </div>

            {selectedAgent ? (
              <>
                <div className="rounded-lg border border-gather-line bg-gather-raised/60 p-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className="flex h-8 w-8 items-center justify-center rounded-md text-xs font-black text-gather-bg"
                        style={{ backgroundColor: selectedAgent.color }}
                      >
                        {selectedAgent.role
                          .split(" ")
                          .map((w) => w[0])
                          .join("")
                          .slice(0, 2)
                          .toUpperCase()}
                      </span>
                      <div>
                        <p className="text-sm font-bold text-white">
                          {selectedAgent.role}
                        </p>
                        <p className="text-[11px] text-gather-muted">
                          {selectedAgent.room.replace("_", " ")}
                        </p>
                      </div>
                    </div>
                    {confirmRemoveId === selectedAgent.id ? (
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => void confirmFireAgent(selectedAgent)}
                          className="rounded bg-rose-600 px-2 py-0.5 text-[11px] font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
                        >
                          Confirm
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmRemoveId(null)}
                          className="rounded border border-slate-600 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-gather-line"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmRemoveId(selectedAgent.id)}
                        className="text-[11px] text-rose-400 hover:text-rose-300"
                        title="Remove agent"
                      >
                        Remove
                      </button>
                    )}
                  </div>
                  <p className="mt-2 rounded bg-gather-panel/70 px-2 py-1 font-mono text-[11px] text-emerald-300">
                    {selectedAgent.state}: {selectedAgent.status_text}
                  </p>
                  {selectedAgent.system_prompt && (
                    <p className="mt-2 text-[11px] text-gather-muted line-clamp-3">
                      {selectedAgent.system_prompt}
                    </p>
                  )}
                </div>

                {/* Live agent terminal logs */}
                <div>
                  <p className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-gather-muted">
                    Live Activity Log
                  </p>
                  <div className="h-36 overflow-y-auto rounded-lg border border-gather-raised bg-black/70 p-2 font-mono text-[11px] leading-relaxed text-emerald-300">
                    {(agentLogs[selectedAgent.id] ?? []).length === 0 ? (
                      <p className="text-gather-muted">
                        Waiting for work… Click &ldquo;+ Give Work&rdquo; to assign a brief.
                      </p>
                    ) : (
                      (agentLogs[selectedAgent.id] ?? []).map((line, i) => (
                        <div key={i}>{line}</div>
                      ))
                    )}
                  </div>
                </div>

                {/* Direct chat with this agent */}
                <form onSubmit={(e) => void sendDirectChat(e)} className="space-y-1.5">
                  <label className="block text-[11px] font-semibold uppercase tracking-wider text-gather-muted">
                    Talk to {selectedAgent.name}
                  </label>
                  <div className="flex gap-1.5">
                    <input
                      value={chatText}
                      onChange={(e) => setChatText(e.target.value)}
                      placeholder={`Ask ${selectedAgent.name} something…`}
                      className="min-w-0 flex-1 rounded-md border border-gather-line bg-gather-raised px-2.5 py-1.5 text-xs text-white focus:border-gather-accentHover focus:outline-none"
                    />
                    <button
                      type="submit"
                      disabled={chatBusy}
                      className="rounded-md bg-gather-accent px-3 py-1.5 font-semibold text-white hover:bg-gather-accentHover disabled:opacity-50"
                    >
                      Send
                    </button>
                  </div>
                </form>
              </>
            ) : (
              <p className="text-gather-muted">No agents hired yet.</p>
            )}
          </div>
        )}

        {tab === "kanban" && (
          <div className="space-y-2">
            {tasks.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pb-1">
                {(
                  [
                    { id: "all", label: "All" },
                    { id: "active", label: "Active" },
                    { id: "needs_human", label: "Needs Input" },
                    { id: "done", label: "Done" },
                  ] as { id: BoardFilter; label: string }[]
                ).map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => setBoardFilter(f.id)}
                    className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold transition ${
                      boardFilter === f.id
                        ? "border-gather-accentHover bg-gather-accent/30 text-white"
                        : "border-gather-line bg-gather-raised/50 text-gather-muted hover:text-slate-200"
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            )}

            {filteredTasks.length === 0 ? (
              <p className="rounded-lg border border-dashed border-gather-line p-4 text-center text-gather-muted">
                {tasks.length === 0 ? (
                  <>
                    No tasks yet. Click <strong>+ Give Work</strong> to let the PM break down a project!
                  </>
                ) : (
                  "No tasks match the selected filter."
                )}
              </p>
            ) : (
              filteredTasks.map((t) => {
                const assigneeLabel = t.assignee_agent_id
                  ? agentRoleMap[t.assignee_agent_id] ?? t.assignee_agent_id
                  : null;
                const liveLogs =
                  t.logs && t.logs.length > 0
                    ? t.logs
                    : t.assignee_agent_id
                    ? agentLogs[t.assignee_agent_id] ?? []
                    : [];
                const latestLog = liveLogs.length > 0 ? liveLogs[liveLogs.length - 1] : "";
                const isRunning = ["in_progress", "in_review", "testing"].includes(t.status);
                const isPaused = ["needs_human", "blocked"].includes(t.status);
                return (
                  <div
                    key={t.task_id}
                    role="button"
                    tabIndex={0}
                    onClick={() => {
                      onSelectTask(t.task_id);
                      onTabChange("handover");
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        onSelectTask(t.task_id);
                        onTabChange("handover");
                      }
                    }}
                    className="block w-full cursor-pointer rounded-lg border border-gather-line bg-gather-raised/60 p-2.5 text-left transition hover:border-gather-accentHover"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] text-gather-muted">
                        {t.task_id}
                      </span>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                          STATUS_BADGE[t.status] ?? "bg-slate-600 text-white"
                        }`}
                      >
                        {t.status}
                      </span>
                    </div>
                    <p className="mt-1 font-medium text-slate-100">{t.title}</p>
                    {latestLog && (
                      <p className="mt-1 truncate rounded bg-black/40 px-1.5 py-0.5 font-mono text-[10px] text-emerald-300">
                        {latestLog}
                      </p>
                    )}
                    <div className="mt-1.5 flex items-center justify-between gap-2">
                      <p className="text-[11px] text-gather-muted">
                        Tries: {t.retry_count}/{t.max_retries}
                        {assigneeLabel ? ` · ${assigneeLabel}` : ""}
                      </p>
                      <div className="flex gap-1">
                        {isRunning && (
                          <button
                            type="button"
                            disabled={busyAction}
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleCancel(t.task_id);
                            }}
                            className="rounded border border-rose-500/60 bg-rose-950/60 px-2 py-0.5 text-[10px] font-semibold text-rose-200 hover:bg-rose-800/80 disabled:opacity-50"
                          >
                            Stop
                          </button>
                        )}
                        {isPaused && (
                          <button
                            type="button"
                            disabled={busyAction}
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleQuickRetry(t.task_id);
                            }}
                            className="rounded border border-sky-500/60 bg-sky-950/60 px-2 py-0.5 text-[10px] font-semibold text-sky-200 hover:bg-sky-800/80 disabled:opacity-50"
                          >
                            Retry
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        )}

        {tab === "chat" && (
          <div className="space-y-2">
            {messages.length === 0 ? (
              <p className="text-center text-gather-muted">
                Office chat is quiet. Give the team a requirement to watch them collaborate.
              </p>
            ) : (
              messages.map((m) => (
                <div
                  key={m.id}
                  className={`rounded-lg border p-2 ${
                    m.from_agent === "Sojol" || m.from_agent === "Boss"
                      ? "border-gather-accent/50 bg-violet-950/40"
                      : m.msg_type === "hitl"
                      ? "border-rose-500/60 bg-rose-950/40"
                      : "border-gather-line bg-gather-raised/60"
                  }`}
                >
                  <div className="flex items-center justify-between text-[11px] text-gather-muted">
                    <span className="font-bold text-slate-200">
                      {m.from_agent} → {m.to_agent}
                    </span>
                    <span className="uppercase">{m.msg_type}</span>
                  </div>
                  <p className="mt-1 whitespace-pre-wrap text-slate-100">
                    {m.content}
                  </p>
                </div>
              ))
            )}
          </div>
        )}

        {tab === "handover" && (
          <div className="space-y-3">
            {actionMsg && (
              <div className="flex items-center justify-between rounded border border-emerald-500/40 bg-emerald-950/40 px-2.5 py-1.5 text-emerald-200">
                <span>{actionMsg}</span>
                <button
                  type="button"
                  onClick={() => setActionMsg(null)}
                  className="text-emerald-300 hover:text-white"
                  aria-label="Dismiss notice"
                >
                  ✕
                </button>
              </div>
            )}

            {/* Open HITL Escalations */}
            {escalations
              .filter((e) => !e.resolved)
              .map((esc) => (
                <div
                  key={esc.id}
                  className="space-y-2 rounded-lg border border-rose-500/70 bg-rose-950/40 p-3"
                >
                  <p className="font-bold text-rose-200">
                    ⚠ Sojol's Input Needed ({esc.task_id})
                  </p>
                  <p className="text-rose-100">{esc.blocker_description}</p>
                  <input
                    value={answerText}
                    onChange={(e) => setAnswerText(e.target.value)}
                    placeholder="Type your guidance or decision…"
                    className="w-full min-w-0 rounded border border-rose-500/50 bg-gather-panel px-2 py-1.5 text-xs text-white"
                  />
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={busyAction}
                      onClick={() => void handleResume(esc.task_id, false)}
                      className="flex-1 rounded bg-emerald-600 py-1.5 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                    >
                      Approve &amp; Close
                    </button>
                    <button
                      type="button"
                      disabled={busyAction}
                      onClick={() => void handleResume(esc.task_id, true)}
                      className="flex-1 rounded bg-amber-600 py-1.5 font-semibold text-white hover:bg-amber-500 disabled:opacity-50"
                    >
                      Send Back to Retry
                    </button>
                  </div>
                </div>
              ))}

            {/* Selected Task Diff & Handover */}
            {selectedTask ? (
              <div className="space-y-2.5 rounded-lg border border-gather-line bg-gather-raised/60 p-3">
                <div className="flex items-center justify-between gap-2">
                  <p className="font-bold text-white">{selectedTask.title}</p>
                  <span
                    className={`shrink-0 rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                      STATUS_BADGE[selectedTask.status] ?? "bg-slate-600"
                    }`}
                  >
                    {selectedTask.status}
                  </span>
                </div>
                {selectedTask.handover_summary && (
                  <div className="rounded bg-gather-panel/80 p-2 text-[11px] whitespace-pre-wrap text-slate-200">
                    {selectedTask.handover_summary}
                  </div>
                )}
                <div>
                  <p className="mb-1 text-[11px] font-semibold uppercase text-gather-muted">
                    Git Diff / Deliverable
                  </p>
                  <pre className="max-h-56 overflow-auto rounded bg-black/80 p-2 font-mono text-[11px] leading-snug text-slate-200">
                    {selectedTask.diff_text
                      ? selectedTask.diff_text.split("\n").map((line, i) => (
                          <span
                            key={i}
                            className={
                              line.startsWith("+") && !line.startsWith("+++")
                                ? "block text-emerald-400"
                                : line.startsWith("-") && !line.startsWith("---")
                                ? "block text-rose-400"
                                : "block text-slate-300"
                            }
                          >
                            {line}
                          </span>
                        ))
                      : "No diff captured yet."}
                  </pre>
                </div>
                {selectedTask.test_output && (
                  <div>
                    <p className="mb-1 text-[11px] font-semibold uppercase text-gather-muted">
                      QA / Test Output
                    </p>
                    <pre className="max-h-28 overflow-auto rounded bg-black/70 p-2 font-mono text-[11px] text-cyan-200">
                      {selectedTask.test_output}
                    </pre>
                  </div>
                )}
                {["in_progress", "in_review", "testing"].includes(selectedTask.status) && (
                  <div className="flex gap-1.5 pt-1">
                    <button
                      type="button"
                      disabled={busyAction}
                      onClick={() => void handleCancel(selectedTask.task_id)}
                      className="rounded border border-rose-500/60 bg-rose-950/60 px-3 py-1.5 font-semibold text-rose-200 hover:bg-rose-800/80 disabled:opacity-50"
                    >
                      ■ Stop Task
                    </button>
                  </div>
                )}
                {selectedTask.status === "done" && (
                  <div className="space-y-2 pt-1">
                    <div className="flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => void handleApprove(selectedTask.task_id, true)}
                        className="flex-1 rounded bg-emerald-600 px-2 py-1.5 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                      >
                        ✓ Approve &amp; Merge
                      </button>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => void handleApprove(selectedTask.task_id, false)}
                        className="rounded border border-emerald-500/40 bg-emerald-950/50 px-2.5 py-1.5 font-semibold text-emerald-200 hover:bg-emerald-900/60 disabled:opacity-50"
                      >
                        Approve Only
                      </button>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => {
                          setRequestChangesTaskId(
                            requestChangesTaskId === selectedTask.task_id
                              ? null
                              : selectedTask.task_id
                          );
                          setFeedbackText("");
                          setActionError(null);
                        }}
                        className="rounded border border-slate-600 bg-gather-line px-2.5 py-1.5 font-semibold text-slate-100 hover:bg-slate-600 disabled:opacity-50"
                      >
                        Request Changes
                      </button>
                    </div>
                    {requestChangesTaskId === selectedTask.task_id && (
                      <div className="space-y-2 rounded-lg border border-amber-500/40 bg-gather-panel/80 p-2.5">
                        <label className="block text-[11px] font-semibold text-amber-200">
                          What changes should the team make?
                        </label>
                        <textarea
                          rows={2}
                          value={feedbackText}
                          onChange={(e) => setFeedbackText(e.target.value)}
                          placeholder="Describe the requested updates…"
                          className="w-full rounded border border-gather-line bg-gather-raised px-2 py-1.5 text-xs text-white focus:border-amber-500 focus:outline-none"
                        />
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              setRequestChangesTaskId(null);
                              setFeedbackText("");
                            }}
                            className="rounded border border-gather-line px-2.5 py-1 text-[11px] text-slate-300 hover:bg-gather-raised"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            disabled={busyAction}
                            onClick={() => void submitRequestChanges(selectedTask.task_id)}
                            className="rounded bg-amber-600 px-3 py-1 text-[11px] font-semibold text-white hover:bg-amber-500 disabled:opacity-50"
                          >
                            Send Feedback
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            ) : (
              <p className="text-center text-gather-muted">
                Select a task from the Board to inspect its diff and handover report.
              </p>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
