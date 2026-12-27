import { useCallback, useEffect, useRef, useState } from "react";
import {
  officeApi,
  WS_URL,
  type Agent,
  type DriverStatus,
  type Escalation,
  type Message,
  type OfficeSettings,
  type OfficeSnapshot,
  type OfficeTask,
  type Project,
} from "./officeApi";

export interface ToastNotice {
  id: string;
  kind: "hitl" | "handover" | "info" | "error";
  title: string;
  detail: string;
  taskId?: string;
}

export function useOfficeSocket() {
  const [connected, setConnected] = useState(false);
  const [projects, setProjects] = useState<Project[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [tasks, setTasks] = useState<OfficeTask[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [escalations, setEscalations] = useState<Escalation[]>([]);
  const [settings, setSettings] = useState<OfficeSettings>({
    default_driver: "auto",
    cli_command: "",
    api_base_url: "http://127.0.0.1:31415/v1",
    api_key: "",
    api_model: "auto",
    api_model_fast: "",
    api_model_balanced: "",
    api_model_powerful: "",
    budget_cap: "1000",
    max_retries: "3",
  });
  const [drivers, setDrivers] = useState<DriverStatus | null>(null);
  const [cost, setCost] = useState({ total_spent: 0, remaining_budget: 1000 });
  const [agentLogs, setAgentLogs] = useState<Record<string, string[]>>({});
  const [toasts, setToasts] = useState<ToastNotice[]>([]);
  const [error, setError] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);

  const pushToast = useCallback((t: Omit<ToastNotice, "id">) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setToasts((prev) => [{ ...t, id }, ...prev].slice(0, 5));
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id));
    }, 8000);
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const applySnapshot = useCallback((snap: OfficeSnapshot) => {
    setProjects(snap.projects);
    setAgents(snap.agents);
    setTasks(snap.tasks);
    setMessages(snap.messages);
    setEscalations(snap.escalations);
    setSettings(snap.settings);
    setDrivers(snap.drivers);
    setCost(snap.cost);

    // Non-destructively hydrate agentLogs from persisted task logs without clobbering newer live lines
    const hydratedByAgent: Record<string, string[]> = {};
    const orderedTasks = [...snap.tasks].reverse();
    for (const t of orderedTasks) {
      if (!t.assignee_agent_id || !Array.isArray(t.logs) || t.logs.length === 0) continue;
      const existing = hydratedByAgent[t.assignee_agent_id] ?? [];
      hydratedByAgent[t.assignee_agent_id] = [...existing, ...t.logs].slice(-80);
    }

    if (Object.keys(hydratedByAgent).length > 0) {
      setAgentLogs((prev) => {
        const next: Record<string, string[]> = { ...prev };
        for (const [agentId, hydratedLines] of Object.entries(hydratedByAgent)) {
          const liveLines = prev[agentId] ?? [];
          if (liveLines.length === 0) {
            next[agentId] = hydratedLines;
          } else {
            const seen = new Set(hydratedLines);
            const extraLive = liveLines.filter((line) => !seen.has(line));
            next[agentId] = [...hydratedLines, ...extraLive].slice(-80);
          }
        }
        return next;
      });
    }
  }, []);

  const refresh = useCallback(async () => {
    try {
      const snap = await officeApi.getState();
      applySnapshot(snap);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [applySnapshot]);

  useEffect(() => {
    let closed = false;
    let retryTimer: number | undefined;
    let reconnectAttempt = 0;

    const connect = () => {
      if (closed) return;
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;

      ws.onopen = () => {
        reconnectAttempt = 0;
        setConnected(true);
        setError(null);
      };

      ws.onclose = () => {
        setConnected(false);
        if (!closed) {
          const delay = Math.min(1000 * Math.pow(2, reconnectAttempt), 10000);
          reconnectAttempt += 1;
          retryTimer = window.setTimeout(connect, delay);
        }
      };

      ws.onerror = () => {
        setConnected(false);
      };

      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data) as { type: string; payload: any };
          switch (msg.type) {
            case "snapshot":
              applySnapshot(msg.payload as OfficeSnapshot);
              break;
            case "project_created":
              setProjects((prev) => [
                msg.payload as Project,
                ...prev.filter((p) => p.id !== msg.payload.id),
              ]);
              break;
            case "agent_created":
              setAgents((prev) => [
                ...prev.filter((a) => a.id !== msg.payload.id),
                msg.payload as Agent,
              ]);
              break;
            case "agent_updated":
              setAgents((prev) =>
                prev.map((a) => (a.id === msg.payload.id ? (msg.payload as Agent) : a))
              );
              break;
            case "agent_deleted":
              setAgents((prev) => prev.filter((a) => a.id !== msg.payload.id));
              break;
            case "task_updated":
              setTasks((prev) => {
                const updated = msg.payload as OfficeTask;
                const exists = prev.some((t) => t.task_id === updated.task_id);
                if (exists)
                  return prev.map((t) => (t.task_id === updated.task_id ? updated : t));
                return [updated, ...prev];
              });
              break;
            case "message_posted":
              setMessages((prev) => [...prev, msg.payload as Message].slice(-150));
              break;
            case "agent_log": {
              const { agent_id, line } = msg.payload as { agent_id: string; line: string };
              setAgentLogs((prev) => {
                const next = [...(prev[agent_id] ?? []), line].slice(-80);
                return { ...prev, [agent_id]: next };
              });
              break;
            }
            case "hitl_alert": {
              const esc = msg.payload as Escalation;
              setEscalations((prev) => [esc, ...prev]);
              pushToast({
                kind: "hitl",
                title: "Sojol's input needed!",
                detail: `${esc.task_id}: ${esc.blocker_description}`,
                taskId: esc.task_id,
              });
              break;
            }
            case "handover_ready": {
              const h = msg.payload as { task_id: string; title: string; agent_name: string };
              pushToast({
                kind: "handover",
                title: `${h.agent_name} finished a task!`,
                detail: h.title,
                taskId: h.task_id,
              });
              break;
            }
            case "system_error":
            case "brief_error": {
              const detail = String(msg.payload?.message ?? "Unexpected backend execution error.");
              pushToast({
                kind: "error",
                title: "Execution Error",
                detail,
              });
              break;
            }
            case "settings_updated":
              setSettings(msg.payload.settings as OfficeSettings);
              setDrivers(msg.payload.drivers as DriverStatus);
              break;
            case "cost_updated":
              setCost(msg.payload);
              break;
            default:
              break;
          }
        } catch {
          // ignore malformed frames
        }
      };
    };

    void refresh();
    connect();

    return () => {
      closed = true;
      if (retryTimer) window.clearTimeout(retryTimer);
      wsRef.current?.close();
    };
  }, [applySnapshot, pushToast, refresh]);

  return {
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
  };
}
