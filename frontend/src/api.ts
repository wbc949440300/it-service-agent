import type { Page, Ticket, User, WorkflowRun } from "./types";

const TOKEN_KEY = "it-service-agent/session/v1";

export function storedToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function storeToken(token: string | null): void {
  if (token) sessionStorage.setItem(TOKEN_KEY, token);
  else sessionStorage.removeItem(TOKEN_KEY);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = storedToken();
  const response = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init.headers,
    },
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401) storeToken(null);
    throw new Error(body?.error?.message ?? "请求失败，请稍后重试");
  }
  return body as T;
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; user: User }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  register: (payload: { email: string; password: string; full_name: string; department?: string }) =>
    request<User>("/api/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  me: () => request<User>("/api/auth/me"),
  tickets: (status = "") =>
    request<Page<Ticket>>(`/api/tickets?limit=100${status ? `&status=${status}` : ""}`),
  ticket: (id: string) => request<Ticket>(`/api/tickets/${id}`),
  submitTicket: (payload: { title: string; description: string; department?: string }) =>
    request<{ ticket_id: string; status: string }>("/api/agent/tickets", {
      method: "POST",
      body: JSON.stringify({ ...payload, attachments: [] }),
    }),
  approvals: () => request<Page<WorkflowRun>>("/api/agent/approvals?limit=100"),
  resume: (threadId: string, payload: { run_id: string; decision: string; comment: string }) =>
    request(`/api/agent/approvals/${threadId}/resume`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
