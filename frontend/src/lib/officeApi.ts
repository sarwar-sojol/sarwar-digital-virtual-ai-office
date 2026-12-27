import { API_BASE } from "./api";

export const WS_URL = API_BASE.replace(/^http/, "ws") + "/ws";

export interface Project {
  id: string;
  name: string;
  repo_path: string;
  test_command: string;
  driver_mode: string;
  status: string;
  created_at: string;
}

export interface Agent {
  id: string;
  name: string;
  role: string;
  system_prompt: string;
  driver: string;
  model: string;
  cli_command: string;
  color: string;
  desk_x: number;
  desk_y: number;
  room: string;
  state: string;
  status_text: string;
  current_task_id: string | null;
}

export interface OfficeTask {
  task_id: string;
  project_id: string | null;
  title: string;
  description: string;
  assignee_agent_id: string | null;
  status: string;
  priority: string;
  retry_count: number;
  max_retries: number;
  branch_name: string;
  diff_text: string;
  test_output: string;
  handover_summary: string;
  logs: string[];
  created_at: string;
  updated_at: string;
}

export interface Message {
  id: number;
  project_id: string | null;
  task_id: string | null;
  from_agent: string;
  to_agent: string;
  msg_type: string;
  content: string;
  created_at: string;
}

export interface Escalation {
  id: number;
  task_id: string;
  blocker_description: string;
  attempted_actions: string[];
  suggested_options: string[];
  human_answer: string;
  resolved: boolean;
  created_at: string;
}

export interface OfficeSettings {
  default_driver: string;
  cli_command: string;
  api_base_url: string;
  api_key: string;
  api_model: string;
  api_model_fast: string;
  api_model_balanced: string;
  api_model_powerful: string;
  budget_cap: string;
  max_retries: string;
}

export interface DriverStatus {
  claude: string | null;
  gemini: string | null;
  codex: string | null;
  git: string | null;
  custom_cli: string;
  cli_available: boolean;
  api_available: boolean;
  demo_available: boolean;
  default_driver: string;
  resolved_mode: string;
}

export interface OfficeSnapshot {
  projects: Project[];
  agents: Agent[];
  tasks: OfficeTask[];
  messages: Message[];
  escalations: Escalation[];
  settings: OfficeSettings;
  drivers: DriverStatus;
  cost: { total_spent: number; remaining_budget: number; total_tokens?: number };
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (body && typeof body.detail === "string") detail = body.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const officeApi = {
  getState: () => req<OfficeSnapshot>("/office/state"),
  createProject: (body: {
    name: string;
    repo_path: string;
    test_command: string;
    driver_mode: string;
  }) => req<Project>("/office/projects", { method: "POST", body: JSON.stringify(body) }),
  submitBrief: (projectId: string, requirement: string) =>
    req<{ accepted: boolean; project_id: string }>(
      `/office/projects/${encodeURIComponent(projectId)}/brief`,
      { method: "POST", body: JSON.stringify({ requirement }) }
    ),
  hireAgent: (body: {
    name: string;
    role: string;
    system_prompt: string;
    driver: string;
    model: string;
    cli_command: string;
    color: string;
    room: string;
  }) => req<Agent>("/office/agents", { method: "POST", body: JSON.stringify(body) }),
  deleteAgent: (id: string) =>
    req<{ deleted: boolean }>(`/office/agents/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
  chatAgent: (id: string, message: string) =>
    req<Message>(`/office/agents/${encodeURIComponent(id)}/chat`, {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  approveTask: (taskId: string, merge = false) =>
    req<{ approved: boolean; merged?: boolean; branch?: string }>(
      `/office/tasks/${encodeURIComponent(taskId)}/approve`,
      { method: "POST", body: JSON.stringify({ merge }) }
    ),
  requestChanges: (taskId: string, feedback: string) =>
    req<{ ok: boolean; task_id?: string; feedback?: string; revision_task_id?: string }>(
      `/office/tasks/${encodeURIComponent(taskId)}/request-changes`,
      {
        method: "POST",
        body: JSON.stringify({ feedback }),
      }
    ),
  resumeTask: (taskId: string, answer: string, retry = false) =>
    req<OfficeTask | { task_id: string; status: string; answer: string }>(
      `/office/tasks/${encodeURIComponent(taskId)}/resume`,
      {
        method: "POST",
        body: JSON.stringify({ answer, retry }),
      }
    ),
  cancelTask: (taskId: string) =>
    req<OfficeTask>(`/office/tasks/${encodeURIComponent(taskId)}/cancel`, {
      method: "POST",
    }),
  updateSettings: (body: Partial<OfficeSettings>) =>
    req<OfficeSettings>("/office/settings", { method: "PUT", body: JSON.stringify(body) }),
  fetchModels: (body: { api_base_url?: string; api_key?: string }) =>
    req<{ ok: boolean; models: string[]; error: string | null }>("/office/drivers/models", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  testModels: (body: { api_base_url?: string; api_key?: string }) =>
    req<{
      ok: boolean;
      results: Array<{
        model: string;
        ok: boolean;
        status: number;
        latency_ms: number;
        error: string | null;
      }>;
      recommended: Partial<OfficeSettings>;
      error: string | null;
    }>("/office/drivers/test-models", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  resetDefaultAgents: () =>
    req<{ added_count: number; agents: Agent[] }>("/office/agents/seed-defaults?reset=true", {
      method: "POST",
    }),
};
