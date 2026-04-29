import type { AdminUser, AnalyticsData, AuthTokens, Citation, Document, Thread, User } from "@/types";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

function getToken(): string | null {
  if (typeof window === "undefined") return null;
  // First try from auth store if it's already hydrated
  try {
    const { useAuthStore } = require("@/store/auth");
    const storeToken = useAuthStore.getState().accessToken;
    if (storeToken) return storeToken;
  } catch (e) {
    // Fallback if store not initialized yet
  }
  // Fallback to localStorage
  return localStorage.getItem("access_token");
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  auth = true
): Promise<T> {
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string>),
  };

  if (auth) {
    const token = getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;
  }

  if (!(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(`${BASE}${path}`, { ...options, headers });

  if (!res.ok) {
    // Handle 401 Unauthorized properly
    if (res.status === 401) {
      // Clear invalid auth state
      try {
        const { useAuthStore } = require("@/store/auth");
        useAuthStore.getState().logout();
      } catch (e) {
        if (typeof window !== "undefined") {
          localStorage.removeItem("access_token");
          localStorage.removeItem("refresh_token");
        }
      }
      // Only redirect if we're on client side
      if (typeof window !== "undefined" && !path.startsWith("/auth/")) {
        window.location.href = "/login";
      }
    }
    
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Request failed");
  }

  if (res.status === 204) return undefined as T;
  return res.json();
}

// ── Auth ───────────────────────────────────────────────────────────────────────

export async function signup(email: string, password: string, fullName: string): Promise<User> {
  return request<User>("/auth/signup", {
    method: "POST",
    body: JSON.stringify({ email, password, full_name: fullName }),
  }, false);
}

export async function login(email: string, password: string): Promise<AuthTokens> {
  return request<AuthTokens>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  }, false);
}

export async function getGoogleAuthUrl(redirectUri: string): Promise<{ url: string; state: string }> {
  return request<{ url: string; state: string }>(
    `/auth/google/url?redirect_uri=${encodeURIComponent(redirectUri)}`,
    {},
    false
  );
}

export async function googleCodeExchange(code: string, redirectUri: string): Promise<AuthTokens> {
  return request<AuthTokens>("/auth/google/code", {
    method: "POST",
    body: JSON.stringify({ code, redirect_uri: redirectUri }),
  }, false);
}

export async function getMe(): Promise<User> {
  return request<User>("/auth/me");
}

export async function logout(refreshToken: string): Promise<void> {
  await request("/auth/logout", {
    method: "POST",
    body: JSON.stringify({ refresh_token: refreshToken }),
  });
}

// ── Threads ────────────────────────────────────────────────────────────────────

export async function getThreads(): Promise<Thread[]> {
  return request<Thread[]>("/chat/threads");
}

export async function createThread(title?: string): Promise<Thread> {
  return request<Thread>("/chat/threads", {
    method: "POST",
    body: JSON.stringify({ title: title ?? "New Chat" }),
  });
}

export async function deleteThread(threadId: string): Promise<void> {
  await request(`/chat/threads/${threadId}`, { method: "DELETE" });
}

export async function getMessages(threadId: string) {
  return request<{
    id: number;
    role: string;
    content: string;
    citations_json: unknown[] | null;
    attachments_json: { name: string; size: number; type: string }[] | null;
    created_at: string;
  }[]>(`/chat/threads/${threadId}/messages`);
}

// ── Streaming chat ─────────────────────────────────────────────────────────────

export interface StreamCallbacks {
  onToken: (token: string) => void;
  onDone: () => void;
  onError: (err: string) => void;
  onCitations?: (citations: Citation[]) => void;
  onSuggestions?: (suggestions: string[]) => void;
}

/** Returns true when the stream should stop. */
function handleSseLine(line: string, cbs: StreamCallbacks): boolean {
  if (!line.startsWith("data: ")) return false;
  const raw = line.slice(6);
  const trimmed = raw.trim();
  if (!trimmed) return false;
  if (trimmed === "[DONE]") return true;
  if (trimmed.startsWith("[CITATIONS]:")) {
    try { cbs.onCitations?.(JSON.parse(trimmed.slice(12))); } catch { /* ignore */ }
    return false;
  }
  if (trimmed.startsWith("[SUGGESTIONS]:")) {
    try { cbs.onSuggestions?.(JSON.parse(trimmed.slice(14))); } catch { /* ignore */ }
    return false;
  }
  // Tokens are JSON-encoded on the backend to preserve \n inside markdown.
  try { cbs.onToken(JSON.parse(raw)); } catch { cbs.onToken(raw); }
  return false;
}

async function readSseStream(reader: ReadableStreamDefaultReader<Uint8Array>, cbs: StreamCallbacks): Promise<void> {
  const decoder = new TextDecoder();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    const lines = decoder.decode(value, { stream: true }).split("\n");
    const finished = lines.some((line) => handleSseLine(line, cbs));
    if (finished) { cbs.onDone(); return; }
  }
  cbs.onDone();
}

export async function streamMessage(
  threadId: string,
  message: string,
  cbs: StreamCallbacks,
  attachments?: { name: string; size: number; type: string }[],
): Promise<void> {
  const token = getToken();
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers["Authorization"] = `Bearer ${token}`;

  try {
    const res = await fetch(`${BASE}/chat/threads/${threadId}/message/stream`, {
      method: "POST",
      headers,
      body: JSON.stringify({ message, attachments: attachments?.length ? attachments : null }),
    });

    if (!res.ok || !res.body) throw new Error("Stream failed");
    await readSseStream(res.body.getReader(), cbs);
  } catch (e) {
    cbs.onError(e instanceof Error ? e.message : "Stream error");
  }
}

// ── Ingest ─────────────────────────────────────────────────────────────────────

export async function uploadFile(
  file: File,
  allowedRoles?: string,
  threadId?: string
): Promise<Document> {
  const form = new FormData();
  form.append("file", file);
  if (allowedRoles) form.append("allowed_roles", allowedRoles);
  if (threadId) form.append("thread_id", threadId);

  return request<Document>("/ingest/upload", { method: "POST", body: form });
}

export async function getDocumentStatus(docId: number): Promise<Document> {
  return request<Document>(`/ingest/documents/${docId}/status`);
}

export async function getThreadDocuments(threadId: string): Promise<Document[]> {
  return request<Document[]>(`/ingest/threads/${threadId}/documents`);
}

export async function getDocuments(): Promise<Document[]> {
  return request<Document[]>("/ingest/documents");
}

// ── Analytics ──────────────────────────────────────────────────────────────────

export async function getAnalytics(): Promise<AnalyticsData> {
  return request<AnalyticsData>("/admin/analytics");
}

export async function getMyAnalytics(): Promise<AnalyticsData> {
  return request<AnalyticsData>("/admin/analytics/me");
}

export async function getUsersAnalytics(): Promise<import("@/types").UserAnalyticsEntry[]> {
  return request("/admin/analytics/users");
}

// ── Admin ──────────────────────────────────────────────────────────────────────

export async function getAdminUsers(): Promise<AdminUser[]> {
  return request<AdminUser[]>("/admin/users");
}

export async function updateUserRole(userId: number, role: string): Promise<AdminUser> {
  return request<AdminUser>(`/admin/users/${userId}/role`, {
    method: "PUT",
    body: JSON.stringify({ role }),
  });
}

export async function assignUserRole(email: string, role: string): Promise<AdminUser> {
  return request<AdminUser>("/admin/users/assign", {
    method: "POST",
    body: JSON.stringify({ email, role }),
  });
}

export async function deactivateUser(userId: number): Promise<void> {
  await request(`/admin/users/${userId}`, { method: "DELETE" });
}
