export type InputMode = "text" | "log_file" | "screenshot" | "prompt";
export type LLMProvider = "ollama" | "gemini" | "openai" | "anthropic" | "mock";

export interface VaultSummary {
  app_id: string;
  name: string;
  description: string;
  primary_language: string;
  source_path: string | null;
  docs_path: string | null;
  strict_local_only: boolean;
  created_at: string;
  last_indexed_at: string | null;
  chunk_count: number;
  file_count: number;
  bug_count: number;
}

export interface IngestResult {
  app_id: string;
  files_scanned: number;
  files_indexed: number;
  files_skipped_unchanged: number;
  chunks_created: number;
  languages: Record<string, number>;
  errors: string[];
}

export interface BugMemoryItem {
  id: number;
  title: string;
  error_signature: string;
  normalized_signature: string;
  stack_trace: string;
  root_cause: string;
  fix_summary: string;
  fix_diff: string;
  affected_files: string[];
  tags: string[];
  verified: boolean;
  ticket_ref: string;
  hit_count: number;
  created_at: string;
  updated_at: string;
}

export interface RedactionFinding {
  category: string;
  count: number;
}

export interface RedactionReport {
  redacted_text: string;
  total_redactions: number;
  findings: RedactionFinding[];
}

export interface CodeCitation {
  file_path: string;
  symbol_name: string;
  symbol_type: string;
  start_line: number;
  end_line: number;
  score: number;
  snippet: string;
}

export interface BugMatchResult {
  matched: boolean;
  match_type: "none" | "exact_signature" | "normalized_trace" | "semantic";
  confidence: number;
  bug: BugMemoryItem | null;
}

export interface DiagnosisProposal {
  root_cause: string;
  explanation: string;
  suggested_fix: string;
  proposed_diff: string;
  verification_steps: string[];
  confidence: number;
  uncertainty_notes: string;
  provider_used: string;
  model_used: string;
}

export interface TriageResponse {
  app_id: string;
  input_mode: InputMode;
  extracted_error_text: string;
  redacted_error_text: string;
  redaction_report: RedactionReport;
  detected_exceptions: string[];
  detected_frames: string[];
  bug_match: BugMatchResult;
  citations: CodeCitation[];
  diagnosis: DiagnosisProposal | null;
  resolution_source: "bug_memory" | "ai_diagnosis";
}

export interface AuthUser {
  id?: number;
  username: string;
  role: "admin" | "engineer" | "viewer";
  allowed_apps: string[];
  active?: boolean;
  created_at?: string;
}

export interface AuthStatus {
  auth_enabled: boolean;
  has_users: boolean;
  current_user: AuthUser | null;
}

export interface RuntimeSettings {
  redaction_enabled: boolean;
  strict_local_only: boolean;
  auth_enabled: boolean;
  llm_provider: LLMProvider;
  llm_model: string;
  vision_model: string;
  ollama_base_url: string;
  embedding_provider: string;
  has_gemini_key: boolean;
  has_openai_key: boolean;
  has_anthropic_key: boolean;
  ollama_reachable: boolean;
}

export interface IndexedFileEntry {
  file_path: string;
  language: string;
  size_bytes: number;
  indexed_at: string;
  chunk_count: number;
}

export interface AuditEvent {
  timestamp: string;
  event_type: string;
  [key: string]: unknown;
}

const TOKEN_KEY = "legacylens_token";

export function getAuthToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setAuthToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(TOKEN_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_KEY);
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getAuthToken();
  const headers = new Headers(init?.headers || {});
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(path, { ...init, headers });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore parse error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getAuthStatus: () => apiFetch<AuthStatus>("/api/auth/status"),
  setupInitialAdmin: (body: { username: string; password: string }) =>
    apiFetch<{ access_token: string; user: AuthUser }>("/api/auth/setup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...body, role: "admin", allowed_apps: ["*"] }),
    }),
  login: (body: { username: string; password: string }) =>
    apiFetch<{ access_token: string; user: AuthUser }>("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  listUsers: () => apiFetch<AuthUser[]>("/api/auth/users"),
  createUser: (body: {
    username: string;
    password: string;
    role: "admin" | "engineer" | "viewer";
    allowed_apps: string[];
  }) =>
    apiFetch<AuthUser>("/api/auth/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  deleteUser: (username: string) =>
    apiFetch<{ deleted: string }>(`/api/auth/users/${encodeURIComponent(username)}`, {
      method: "DELETE",
    }),

  getSettings: () => apiFetch<RuntimeSettings>("/api/settings"),
  updateSettings: (body: Partial<RuntimeSettings>) =>
    apiFetch<RuntimeSettings>("/api/settings", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),

  listVaults: () => apiFetch<VaultSummary[]>("/api/vaults"),
  bootstrapDemo: () =>
    apiFetch<VaultSummary>("/api/demo/bootstrap", { method: "POST" }),
  createVault: (body: {
    app_id: string;
    name: string;
    description: string;
    primary_language: string;
    source_path?: string;
    docs_path?: string;
    strict_local_only: boolean;
  }) =>
    apiFetch<VaultSummary>("/api/vaults", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  deleteVault: (appId: string) =>
    apiFetch<{ deleted: string }>(`/api/vaults/${encodeURIComponent(appId)}`, {
      method: "DELETE",
    }),

  ingestVault: (
    appId: string,
    body: { source_path?: string; docs_path?: string; force_reindex?: boolean }
  ) =>
    apiFetch<IngestResult>(`/api/vaults/${encodeURIComponent(appId)}/ingest`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),

  listFiles: (appId: string) =>
    apiFetch<IndexedFileEntry[]>(`/api/vaults/${encodeURIComponent(appId)}/files`),

  searchCode: (appId: string, q: string) =>
    apiFetch<CodeCitation[]>(
      `/api/vaults/${encodeURIComponent(appId)}/search?q=${encodeURIComponent(q)}`
    ),

  listBugs: (appId: string, q = "") =>
    apiFetch<BugMemoryItem[]>(
      `/api/vaults/${encodeURIComponent(appId)}/bugs?q=${encodeURIComponent(q)}`
    ),

  createBug: (
    appId: string,
    body: {
      title: string;
      error_signature: string;
      stack_trace: string;
      root_cause: string;
      fix_summary: string;
      fix_diff?: string;
      affected_files?: string[];
      tags?: string[];
      verified?: boolean;
      ticket_ref?: string;
    }
  ) =>
    apiFetch<BugMemoryItem>(`/api/vaults/${encodeURIComponent(appId)}/bugs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),

  deleteBug: (appId: string, bugId: number) =>
    apiFetch<{ deleted: number }>(
      `/api/vaults/${encodeURIComponent(appId)}/bugs/${bugId}`,
      { method: "DELETE" }
    ),

  triageTextOrPrompt: (
    appId: string,
    body: {
      input_mode: InputMode;
      content: string;
      extra_context?: string;
      llm_provider?: LLMProvider;
      redact_pii?: boolean;
    }
  ) =>
    apiFetch<TriageResponse>(`/api/vaults/${encodeURIComponent(appId)}/triage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),

  triageUpload: (
    appId: string,
    file: File,
    inputMode: "log_file" | "screenshot",
    extraContext: string,
    llmProvider?: LLMProvider,
    redactPii = true
  ) => {
    const form = new FormData();
    form.append("file", file);
    form.append("input_mode", inputMode);
    form.append("extra_context", extraContext);
    if (llmProvider) form.append("llm_provider", llmProvider);
    form.append("redact_pii", String(redactPii));
    return apiFetch<TriageResponse>(
      `/api/vaults/${encodeURIComponent(appId)}/triage/upload`,
      { method: "POST", body: form }
    );
  },

  getAudit: (appId: string) =>
    apiFetch<AuditEvent[]>(`/api/vaults/${encodeURIComponent(appId)}/audit`),
};
