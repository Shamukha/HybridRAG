import type { AdminDocument, AdminMessage, AdminThread, AdminUser, AnalyticsData, AuthTokens, Citation, Document, Project, Team, Thread, User } from "@/types";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

function getToken(): string | null {
  if (globalThis.window === undefined) return null;
  try {
    const { useAuthStore } = require("@/store/auth");
    const storeToken = useAuthStore.getState().accessToken;
    if (storeToken) return storeToken;
  } catch {
    // store not yet initialised — fall through to localStorage
  }
  return localStorage.getItem("access_token");
}

function clearAuth(): void {
  try {
    const { useAuthStore } = require("@/store/auth");
    useAuthStore.getState().logout();
  } catch {
    if (globalThis.window !== undefined) {
      localStorage.removeItem("access_token");
      localStorage.removeItem("refresh_token");
    }
  }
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
    if (res.status === 401) {
      clearAuth();
      // Don't hard-redirect here — clearing the store causes page-level
      // useEffect guards to pick up the missing token and do a soft
      // router.replace("/login"), which avoids aborting sibling requests.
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

// ── Projects ───────────────────────────────────────────────────────────────────

export async function getProjects(): Promise<Project[]> {
  return request<Project[]>("/chat/projects");
}

export async function createProject(name: string, description?: string): Promise<Project> {
  return request<Project>("/chat/projects", {
    method: "POST",
    body: JSON.stringify({ name, description }),
  });
}

export async function updateProject(projectId: string, name?: string, description?: string, instructions?: string): Promise<Project> {
  return request<Project>(`/chat/projects/${projectId}`, {
    method: "PATCH",
    body: JSON.stringify({ name, description, instructions }),
  });
}

export async function deleteProject(projectId: string): Promise<void> {
  await request(`/chat/projects/${projectId}`, { method: "DELETE" });
}

export async function getProjectSummary(projectId: string): Promise<{ project_id: string; summary: string | null; summary_updated_at: string | null }> {
  return request(`/chat/projects/${projectId}/summary`);
}

export async function regenerateProjectSummary(projectId: string): Promise<{ project_id: string; summary: string | null; summary_updated_at: string | null }> {
  return request(`/chat/projects/${projectId}/summary/regenerate`, { method: "POST" });
}

// ── Threads ────────────────────────────────────────────────────────────────────

export async function getThreads(): Promise<Thread[]> {
  return request<Thread[]>("/chat/threads");
}

export async function createThread(title?: string, projectId?: string): Promise<Thread> {
  return request<Thread>("/chat/threads", {
    method: "POST",
    body: JSON.stringify({ title: title ?? "New Chat", project_id: projectId ?? null }),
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

function handleSseLine(line: string, cbs: StreamCallbacks): boolean {
  if (!line.startsWith("data: ")) return false;
  const raw = line.slice(6);
  const trimmed = raw.trim();
  if (!trimmed) return false;
  if (trimmed === "[DONE]") return true;
  if (trimmed.startsWith("[CITATIONS]:")) {
    try { cbs.onCitations?.(JSON.parse(trimmed.slice(12))); } catch { /* non-fatal */ }
    return false;
  }
  if (trimmed.startsWith("[SUGGESTIONS]:")) {
    try { cbs.onSuggestions?.(JSON.parse(trimmed.slice(14))); } catch { /* non-fatal */ }
    return false;
  }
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

export async function getAdminUserThreads(userId: number): Promise<AdminThread[]> {
  return request<AdminThread[]>(`/admin/users/${userId}/threads`);
}

export async function getAdminUserMessages(userId: number, threadId: string): Promise<AdminMessage[]> {
  return request<AdminMessage[]>(`/admin/users/${userId}/threads/${threadId}/messages`);
}

export async function getAdminUserDocuments(userId: number): Promise<AdminDocument[]> {
  return request<AdminDocument[]>(`/admin/users/${userId}/documents`);
}

// ── Teams ──────────────────────────────────────────────────────────────────────

// Re-export so existing imports from "@/lib/api" continue to work
export type { Team };

export interface TeamMember {
  user_id: number;
  email: string;
  full_name: string | null;
  added_at: string;
}

export interface TeamDocument {
  document_id: number;
  filename: string;
  status: string;
  added_at: string;
  restricted: boolean;
}

export interface TeamDetail extends Team {
  members: TeamMember[];
  documents: TeamDocument[];
}

export interface MyAccess {
  own_documents: TeamDocument[];
  team_documents: TeamDocument[];
}

export async function listTeams(): Promise<Team[]> {
  return request<Team[]>("/teams");
}

export async function createTeam(name: string, description?: string): Promise<Team> {
  return request<Team>("/teams", {
    method: "POST",
    body: JSON.stringify({ name, description }),
  });
}

export async function deleteTeam(teamId: string): Promise<void> {
  await request<void>(`/teams/${teamId}`, { method: "DELETE" });
}

export async function getTeam(teamId: string): Promise<TeamDetail> {
  return request<TeamDetail>(`/teams/${teamId}`);
}

export async function addTeamMember(teamId: string, email: string): Promise<TeamMember> {
  return request<TeamMember>(`/teams/${teamId}/members`, {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export async function removeTeamMember(teamId: string, userId: number): Promise<void> {
  return request<void>(`/teams/${teamId}/members/${userId}`, { method: "DELETE" });
}

export async function uploadTeamDocument(teamId: string, file: File): Promise<TeamDocument> {
  const fd = new FormData();
  fd.append("file", file);
  return request<TeamDocument>(`/teams/${teamId}/documents/upload`, {
    method: "POST",
    body: fd,
  });
}

export async function removeTeamDocument(teamId: string, docId: number): Promise<void> {
  return request<void>(`/teams/${teamId}/documents/${docId}`, { method: "DELETE" });
}

export async function addTeamRestriction(teamId: string, userId: number, documentId: number): Promise<void> {
  await request<unknown>(`/teams/${teamId}/restrictions`, {
    method: "POST",
    body: JSON.stringify({ user_id: userId, document_id: documentId }),
  });
}

export async function removeTeamRestriction(teamId: string, userId: number, documentId: number): Promise<void> {
  await request<unknown>(`/teams/${teamId}/restrictions`, {
    method: "DELETE",
    body: JSON.stringify({ user_id: userId, document_id: documentId }),
  });
}

export async function createTeamThread(teamId: string): Promise<Thread> {
  return request<Thread>(`/teams/${teamId}/threads`, { method: "POST" });
}

export async function listTeamThreads(teamId: string): Promise<Thread[]> {
  return request<Thread[]>(`/teams/${teamId}/threads`);
}

export interface RestrictionEntry {
  user_id: number;
  document_id: number;
}

export async function getTeamRestrictions(teamId: string): Promise<RestrictionEntry[]> {
  return request<RestrictionEntry[]>(`/teams/${teamId}/restrictions`);
}

export async function getMyAccess(): Promise<MyAccess> {
  return request<MyAccess>("/teams/me/access");
}
