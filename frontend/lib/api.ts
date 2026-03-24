// lib/api.ts — All API calls to FastAPI backend

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export type Mode = "user" | "developer";

export type ResponseType =
  | "oneliner"
  | "small_table"
  | "medium_table"
  | "large_table"
  | "empty"
  | "error"
  | "generic";

export interface SessionStartResponse {
  session_id: string;
  mode: Mode;
  database_type: string;
  database_name: string;
  table_count: number;
  turn_limit: number;
  message: string;
}

export interface QueryResponse {
  status: string;
  response_type: ResponseType;
  explanation: string;
  result_summary: string;
  columns: string[];
  sample_rows: Record<string, unknown>[];
  full_data: Record<string, unknown>[];
  total_rows: number;
  generated_sql: string;
  execution_time: number;
  execution_id: string | null;
  turns_remaining: number;
  warn: boolean;
  error_message: string | null;
  // Developer mode
  awaiting_review: boolean;
  review_summary: string | null;
  llm_confidence: number | null;
  validation_warnings: string[];
}

export interface SessionStatus {
  session_id: string;
  status: string;
  mode: Mode;
  database_type: string;
  database_name: string;
  turn_count: number;
  turn_limit: number;
  turns_remaining: number;
  warn: boolean;
}

async function request<T>(
  path: string,
  options?: RequestInit
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `Request failed: ${res.status}`);
  }
  return res.json();
}

export const api = {
  startSession: (body: {
    database_connection: string;
    database_type: string;
    mode: Mode;
  }) =>
    request<SessionStartResponse>("/session/start", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getStatus: (sessionId: string) =>
    request<SessionStatus>(`/session/${sessionId}/status`),

  query: (sessionId: string, question: string) =>
    request<QueryResponse>(`/session/${sessionId}/query`, {
      method: "POST",
      body: JSON.stringify({ question }),
    }),

  submitReview: (
    sessionId: string,
    body: {
      decision: string;
      edited_sql?: string;
      feedback?: string;
    }
  ) =>
    request<QueryResponse>(`/session/${sessionId}/review`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  changeDatabase: (
    sessionId: string,
    body: { database_connection: string; database_type: string }
  ) =>
    request<{ new_session_id: string; message: string; database_name?: string; database_type?: string }>(
      `/session/${sessionId}/change-database`,
      { method: "POST", body: JSON.stringify(body) }
    ),

  endSession: (sessionId: string) =>
    request(`/session/${sessionId}`, { method: "DELETE" }),

  getExportUrl: (sessionId: string, executionId: string) =>
    `${API_BASE}/session/${sessionId}/export/${executionId}`,
};
