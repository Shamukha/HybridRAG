export type Role = "admin" | "manager" | "analyst";

export interface User {
  id: number;
  email: string;
  full_name: string | null;
  role: Role;
  is_active: boolean;
}

export interface AuthTokens {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface Citation {
  document_id: number;
  filename: string;
  chunk_id: string;
  snippet: string;
  score: number;
}

export interface MessageAttachment {
  name: string;
  size: number;
  type: string;
}

export interface Message {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  citations?: Citation[];
  suggestions?: string[];
  attachments?: MessageAttachment[];
  createdAt: string;
  isStreaming?: boolean;
}

export interface Thread {
  id: string;
  title: string;
  project_id?: string | null;
  team_id?: string | null;
  summary?: string | null;
  created_at: string;
  updated_at: string;
}

export interface Project {
  id: string;
  name: string;
  description?: string | null;
  summary?: string | null;
  summary_updated_at?: string | null;
  instructions?: string | null;
  created_at: string;
  updated_at: string;
}

export interface AdminThread {
  id: string;
  title: string;
  message_count: number;
  project_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface AdminMessage {
  id: number;
  role: string;
  content: string;
  attachments_json: { name: string; size: number; type: string }[] | null;
  created_at: string;
}

export interface AdminDocument {
  id: number;
  filename: string;
  content_type: string;
  status: string;
  allowed_roles: string[];
  created_at: string;
}

export interface UploadedFile {
  id: string;
  file: File;
  name: string;
  size: number;
  type: string;
  preview?: string;
  uploading?: boolean;
  progress?: number;
  docId?: number;
  status?: "uploading" | "processing" | "ready" | "failed";
}

export interface AnalyticsData {
  total_tokens: number;
  total_cost: number;
  total_queries: number;
  avg_tokens_per_request: number;
  avg_latency_ms: number;
  daily_usage: DailyUsage[];
  monthly_usage: MonthlyUsage[];
}

export interface UserAnalyticsEntry {
  user_id: number;
  email: string;
  full_name: string | null;
  role: Role;
  total_queries: number;
  total_tokens: number;
  total_cost: number;
  avg_tokens_per_request: number;
  avg_latency_ms: number;
}

export interface DailyUsage {
  date: string;
  tokens: number;
  queries: number;
  cost: number;
}

export interface MonthlyUsage {
  month: string;
  tokens: number;
  queries: number;
  cost: number;
}

export interface AdminUser {
  id: number;
  email: string;
  full_name: string | null;
  role: Role;
  is_active: boolean;
  created_at: string;
}

export interface Team {
  id: string;
  name: string;
  description: string | null;
  manager_id: number;
  created_at: string;
  member_count: number;
  document_count: number;
}

export interface Document {
  id: number;
  filename: string;
  content_type: string;
  status: string;
  allowed_roles: string[];
  created_at: string;
  celery_task_id?: string;
}

export interface IngestTask {
  task_id: string;
  status: string;
  result?: Record<string, unknown>;
}
