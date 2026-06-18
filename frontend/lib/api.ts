import { getAuth, type AuthUser } from "@/lib/auth";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function authHeaders(token?: string): Record<string, string> {
  const t = token ?? getAuth()?.token ?? "";
  return {
    Authorization: `Bearer ${t}`,
    "Content-Type": "application/json",
  };
}

export interface Source {
  rank: number;
  text_preview: string;
  source: string;
  filename: string | null;
  doc_type: string;
  rerank_score: number;
}

export interface QueryResponse {
  answer: string;
  sources: Source[];
  cached: boolean;
}

export interface IngestResponse {
  status: string;
  source: string;
  doc_type: string;
  chunks_stored: number;
}

// ── Auth ──────────────────────────────────────────────────────────────────────

export async function apiRegister(
  email: string,
  password: string,
  firstName?: string,
  lastName?: string,
): Promise<AuthUser> {
  const res = await fetch(`${API_URL}/api/v1/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, first_name: firstName || null, last_name: lastName || null }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Registration failed");
  }
  const data = await res.json();
  return { token: data.access_token, user_id: data.user_id, username: data.username, email: data.email, role: data.role };
}

export type LoginResult =
  | { requires_2fa: false; token: string; user_id: string; username: string; email: string; role: string }
  | { requires_2fa: true; temp_token: string };

export async function apiLogin(email: string, password: string): Promise<LoginResult> {
  const res = await fetch(`${API_URL}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Login failed");
  }
  const data = await res.json();
  if (data.requires_2fa) {
    return { requires_2fa: true, temp_token: data.temp_token };
  }
  return { requires_2fa: false, token: data.access_token, user_id: data.user_id, username: data.username, email: data.email, role: data.role };
}

export async function verify2FA(tempToken: string, code: string): Promise<AuthUser> {
  const res = await fetch(`${API_URL}/api/v1/auth/2fa/verify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ temp_token: tempToken, code }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Invalid code");
  }
  const data = await res.json();
  return { token: data.access_token, user_id: data.user_id, username: data.username, email: data.email, role: data.role };
}

// ── Profile ───────────────────────────────────────────────────────────────────

export interface UserProfile {
  user_id: string;
  username: string;
  email: string | null;
  first_name: string | null;
  last_name: string | null;
  avatar_url: string | null;
  role: string;
  two_fa_enabled: boolean;
}

export async function getMe(): Promise<UserProfile> {
  const res = await fetch(`${API_URL}/api/v1/auth/me`, { headers: authHeaders() });
  if (!res.ok) throw new Error("Failed to fetch profile");
  return res.json();
}

export async function getMeWithToken(token: string): Promise<UserProfile> {
  const res = await fetch(`${API_URL}/api/v1/auth/me`, {
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  });
  if (!res.ok) throw new Error("Failed to fetch profile");
  return res.json();
}

export function getOAuthUrl(provider: "google" | "github"): string {
  return `${API_URL}/api/v1/auth/${provider}`;
}

export async function updateProfile(data: {
  first_name?: string;
  last_name?: string;
  username?: string;
}): Promise<UserProfile> {
  const res = await fetch(`${API_URL}/api/v1/auth/me`, {
    method: "PATCH",
    headers: authHeaders(),
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Failed to update profile");
  }
  return res.json();
}

export async function uploadAvatar(file: File): Promise<{ avatar_url: string }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_URL}/api/v1/auth/me/avatar`, {
    method: "POST",
    headers: { Authorization: `Bearer ${getAuth()?.token ?? ""}` },
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Failed to upload avatar");
  }
  return res.json();
}

// ── 2FA management ────────────────────────────────────────────────────────────

export async function setup2FA(): Promise<{ secret: string; otpauth_uri: string }> {
  const res = await fetch(`${API_URL}/api/v1/auth/me/2fa/setup`, {
    method: "POST",
    headers: authHeaders(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Failed to set up 2FA");
  }
  return res.json();
}

export async function enable2FA(code: string): Promise<void> {
  const res = await fetch(`${API_URL}/api/v1/auth/me/2fa/enable`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({ code }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Failed to enable 2FA");
  }
}

export async function disable2FA(code: string): Promise<void> {
  const res = await fetch(`${API_URL}/api/v1/auth/me/2fa/disable`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({ code }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Failed to disable 2FA");
  }
}

// ── Query ─────────────────────────────────────────────────────────────────────

export async function queryRAG(
  question: string,
  sessionId: string,
  onToken: (token: string) => void,
  signal?: AbortSignal
): Promise<{ sources: Source[]; cached: boolean }> {
  const res = await fetch(`${API_URL}/api/v1/query`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({ question, session_id: sessionId, stream: true, use_cache: true }),
    signal,
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Query failed");
  }

  const reader = res.body!.getReader();
  const decoder = new TextDecoder();
  let sources: Source[] = [];
  let cached = false;
  let streamError: string | null = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    const chunk = decoder.decode(value, { stream: true });
    for (const line of chunk.split("\n")) {
      if (!line.startsWith("data: ")) continue;
      const data = line.slice(6);
      if (data === "[DONE]") break;
      if (data.startsWith("[ERROR]")) {
        streamError = data.slice(7); // e.g. "rate_limit: Try again in 16s."
      } else if (data.startsWith("[SOURCES]")) {
        try { sources = JSON.parse(data.slice(9)); } catch {}
      } else {
        // Tokens are JSON-encoded by the backend so embedded newlines survive SSE.
        // Fall back to raw string for legacy / non-JSON events.
        try { onToken(JSON.parse(data)); } catch { onToken(data); }
      }
    }
  }

  if (streamError) throw new Error(streamError);
  return { sources, cached };
}

// ── Ingest ────────────────────────────────────────────────────────────────────

export async function ingestText(content: string, source: string): Promise<IngestResponse> {
  const res = await fetch(`${API_URL}/api/v1/ingest/text`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({ content, source }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Ingestion failed");
  }
  return res.json();
}

export async function ingestURL(url: string): Promise<IngestResponse> {
  const res = await fetch(`${API_URL}/api/v1/ingest/url`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({ url }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Ingestion failed");
  }
  return res.json();
}

export async function ingestFile(file: File): Promise<IngestResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_URL}/api/v1/ingest/file`, {
    method: "POST",
    headers: { Authorization: `Bearer ${getAuth()?.token ?? ""}` },
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Upload failed");
  }
  return res.json();
}

// ── Documents ─────────────────────────────────────────────────────────────────

export interface DocumentItem {
  source: string;
  display_name: string;
  doc_type: string;
  chunk_count: number;
  owner: string | null;
}

export interface StorageInfo {
  used_chunks: number;
  max_chunks: number;
  used_pct: number;
}

export interface DocumentsResponse {
  documents: DocumentItem[];
  storage: StorageInfo | null; // null for admins
}

export async function listDocuments(): Promise<DocumentsResponse> {
  const res = await fetch(`${API_URL}/api/v1/documents`, { headers: authHeaders() });
  if (!res.ok) throw new Error("Failed to load documents");
  return res.json();
}

export async function getDocumentFileUrl(source: string): Promise<string> {
  const res = await fetch(`${API_URL}/api/v1/documents/file?source=${encodeURIComponent(source)}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error("File not available");
  const data = await res.json();
  return data.url; // presigned B2 URL — used directly in iframe, no blob needed
}

export async function downloadDocumentRaw(source: string): Promise<ArrayBuffer> {
  const res = await fetch(`${API_URL}/api/v1/documents/raw?source=${encodeURIComponent(source)}`, {
    headers: { Authorization: `Bearer ${getAuth()?.token ?? ""}` },
  });
  if (!res.ok) throw new Error("Failed to download document");
  return res.arrayBuffer();
}

export async function previewDocument(source: string): Promise<{ chunks: { index: number; text: string }[] }> {
  const res = await fetch(`${API_URL}/api/v1/documents/preview?source=${encodeURIComponent(source)}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error("Failed to load preview");
  return res.json();
}

export async function deleteDocument(source: string): Promise<void> {
  const res = await fetch(`${API_URL}/api/v1/documents`, {
    method: "DELETE",
    headers: authHeaders(),
    body: JSON.stringify({ source }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Delete failed");
  }
}

// ── Chat history ──────────────────────────────────────────────────────────────

export interface ChatHistoryMessage {
  role: "user" | "assistant";
  content: string;
  sources?: Source[] | null;
}

export interface ChatHistoryResponse {
  messages: ChatHistoryMessage[];
  total: number;
}

export interface ChatSession {
  id: string;
  title: string;
  created_at: string;
}

export async function getSessions(): Promise<ChatSession[]> {
  const res = await fetch(`${API_URL}/api/v1/chat/sessions`, { headers: authHeaders() });
  if (!res.ok) throw new Error("Failed to load sessions");
  const data = await res.json();
  return data.sessions;
}

export async function getChatHistory(
  sessionId: string,
  offset = 0,
  limit = 20,
): Promise<ChatHistoryResponse> {
  const res = await fetch(
    `${API_URL}/api/v1/chat/history?session_id=${sessionId}&offset=${offset}&limit=${limit}`,
    { headers: authHeaders() },
  );
  if (!res.ok) throw new Error("Failed to load chat history");
  return res.json();
}

export async function deleteSession(sessionId: string): Promise<void> {
  await fetch(`${API_URL}/api/v1/chat/sessions/${sessionId}`, { method: "DELETE", headers: authHeaders() });
}

// ── Misc ──────────────────────────────────────────────────────────────────────

export async function healthCheck(): Promise<boolean> {
  try {
    return (await fetch(`${API_URL}/health`)).ok;
  } catch {
    return false;
  }
}
