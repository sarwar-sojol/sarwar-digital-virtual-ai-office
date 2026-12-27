/**
 * Thin fetch helper over the FastAPI backend (Task 6).
 *
 * The API base URL is overridable at build time via `VITE_API_BASE`
 * (see .env or the shell environment when running `vite build`); it
 * defaults to `http://localhost:8000`.
 */
export const API_BASE: string =
  import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

export type TaskStatus =
  | "backlog"
  | "assigned"
  | "in_progress"
  | "in_review"
  | "testing"
  | "blocked"
  | "needs_human"
  | "done";

export interface Task {
  task_id: string;
  status: string;
}

export interface CostReport {
  total_spent: number;
  remaining_budget: number;
}

export interface ResumeResponse {
  task_id: string;
  status: string;
  answer: string;
}

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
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
      // non-JSON error body: keep the statusText
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export function fetchTasks(): Promise<Task[]> {
  return request<{ tasks: Task[] }>("/tasks").then((d) => d.tasks);
}

export function fetchTask(taskId: string): Promise<Task> {
  return request<Task>(`/tasks/${encodeURIComponent(taskId)}`);
}

export function resumeTask(
  taskId: string,
  answer = ""
): Promise<ResumeResponse> {
  return request<ResumeResponse>(
    `/tasks/${encodeURIComponent(taskId)}/resume`,
    { method: "POST", body: JSON.stringify({ answer }) }
  );
}

export function fetchCost(): Promise<CostReport> {
  return request<CostReport>("/cost");
}
