"use client";
import { useState } from "react";
import {
  MessageSquare,
  FileText,
  ChevronRight,
  ChevronLeft,
  User,
  Paperclip,
} from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { getAdminUserThreads, getAdminUserMessages, getAdminUserDocuments } from "@/lib/api";
import type { AdminDocument, AdminMessage, AdminThread, AdminUser } from "@/types";

interface Props {
  readonly users: AdminUser[];
}

type View = "threads" | "messages" | "documents";

function roleBadge(role: string) {
  const map: Record<string, string> = {
    admin: "bg-red-100 text-red-700",
    manager: "bg-blue-100 text-blue-700",
    analyst: "bg-green-100 text-green-700",
  };
  return map[role] ?? "bg-gray-100 text-gray-600";
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1048576) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1048576).toFixed(1)} MB`;
}

export default function UserActivityPanel({ users }: Props) {
  const [selectedUser, setSelectedUser] = useState<AdminUser | null>(null);
  const [view, setView] = useState<View>("threads");

  const [threads, setThreads] = useState<AdminThread[]>([]);
  const [threadsLoading, setThreadsLoading] = useState(false);

  const [selectedThread, setSelectedThread] = useState<AdminThread | null>(null);
  const [messages, setMessages] = useState<AdminMessage[]>([]);
  const [messagesLoading, setMessagesLoading] = useState(false);

  const [documents, setDocuments] = useState<AdminDocument[]>([]);
  const [docsLoading, setDocsLoading] = useState(false);

  const selectUser = async (u: AdminUser) => {
    setSelectedUser(u);
    setSelectedThread(null);
    setMessages([]);
    setView("threads");
    setThreadsLoading(true);
    try {
      const t = await getAdminUserThreads(u.id);
      setThreads(t);
    } finally {
      setThreadsLoading(false);
    }
  };

  const selectThread = async (t: AdminThread) => {
    if (!selectedUser) return;
    setSelectedThread(t);
    setMessagesLoading(true);
    try {
      const msgs = await getAdminUserMessages(selectedUser.id, t.id);
      setMessages(msgs);
    } finally {
      setMessagesLoading(false);
    }
  };

  const loadDocuments = async () => {
    if (!selectedUser) return;
    setView("documents");
    setDocsLoading(true);
    try {
      const docs = await getAdminUserDocuments(selectedUser.id);
      setDocuments(docs);
    } finally {
      setDocsLoading(false);
    }
  };

  // Left panel: user list
  const UserList = () => (
    <div className="w-64 border-r border-gray-100 overflow-y-auto shrink-0">
      <p className="px-4 py-3 text-[10px] font-semibold uppercase tracking-wider text-text-muted border-b border-gray-100">
        Users
      </p>
      {users.map((u) => (
        <button
          key={u.id}
          onClick={() => selectUser(u)}
          className={`w-full flex items-center gap-2.5 px-4 py-3 text-left transition-colors border-b border-gray-50 ${
            selectedUser?.id === u.id
              ? "bg-primary-50"
              : "hover:bg-gray-50"
          }`}
        >
          <div className="w-7 h-7 rounded-full bg-gradient-primary flex items-center justify-center shrink-0">
            <User className="w-3.5 h-3.5 text-white" />
          </div>
          <div className="flex-1 min-w-0">
            <p className="text-xs font-medium text-text-primary truncate">
              {u.full_name ?? u.email}
            </p>
            <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium capitalize ${roleBadge(u.role)}`}>
              {u.role}
            </span>
          </div>
          <ChevronRight className="w-3 h-3 text-text-muted shrink-0" />
        </button>
      ))}
    </div>
  );

  // Right panel when no user selected
  if (!selectedUser) {
    return (
      <div className="flex h-[500px]">
        <UserList />
        <div className="flex-1 flex items-center justify-center text-text-muted">
          <div className="text-center">
            <User className="w-10 h-10 mx-auto opacity-30 mb-2" />
            <p className="text-sm">Select a user to view their activity</p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-[560px]">
      <UserList />

      {/* Detail panel */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Sub-header */}
        <div className="flex items-center gap-2 px-5 py-3 border-b border-gray-100 bg-gray-50">
          <div className="flex-1 min-w-0">
            <p className="text-sm font-semibold text-text-primary truncate">
              {selectedUser.full_name ?? selectedUser.email}
            </p>
            <p className="text-[11px] text-text-muted">{selectedUser.email}</p>
          </div>
          <div className="flex gap-1.5">
            <button
              onClick={() => { setView("threads"); setSelectedThread(null); }}
              className={`flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                view === "threads" ? "bg-primary-100 text-primary-700" : "text-text-muted hover:bg-gray-100"
              }`}
            >
              <MessageSquare className="w-3 h-3" />
              Chats
            </button>
            <button
              onClick={loadDocuments}
              className={`flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                view === "documents" ? "bg-primary-100 text-primary-700" : "text-text-muted hover:bg-gray-100"
              }`}
            >
              <FileText className="w-3 h-3" />
              Documents
            </button>
          </div>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto">
          {view === "threads" && !selectedThread && (
            threadsLoading ? (
              <div className="p-4 space-y-2">
                {[1, 2, 3].map((i) => <Skeleton key={i} className="h-12 rounded-xl" />)}
              </div>
            ) : threads.length === 0 ? (
              <div className="flex items-center justify-center h-full text-text-muted text-sm">No chats found</div>
            ) : (
              <ul className="divide-y divide-gray-50">
                {threads.map((t) => (
                  <li key={t.id}>
                    <button
                      onClick={() => selectThread(t)}
                      className="w-full flex items-center gap-3 px-5 py-3 hover:bg-gray-50 text-left transition-colors"
                    >
                      <MessageSquare className="w-3.5 h-3.5 text-text-muted shrink-0" />
                      <div className="flex-1 min-w-0">
                        <p className="text-xs font-medium text-text-primary truncate">{t.title}</p>
                        <p className="text-[10px] text-text-muted">{t.message_count} messages · {formatDate(t.updated_at)}</p>
                      </div>
                      <ChevronRight className="w-3 h-3 text-text-muted shrink-0" />
                    </button>
                  </li>
                ))}
              </ul>
            )
          )}

          {view === "threads" && selectedThread && (
            <div className="flex flex-col h-full">
              <button
                onClick={() => { setSelectedThread(null); setMessages([]); }}
                className="flex items-center gap-1.5 px-5 py-2.5 text-xs text-primary-600 hover:text-primary-700 border-b border-gray-100 bg-gray-50"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
                Back to chats
              </button>
              <div className="px-3 py-2 border-b border-gray-100">
                <p className="text-xs font-semibold text-text-primary truncate">{selectedThread.title}</p>
              </div>
              <div className="flex-1 overflow-y-auto p-3 space-y-3">
                {messagesLoading ? (
                  <div className="space-y-2">
                    {[1, 2, 3].map((i) => <Skeleton key={i} className="h-16 rounded-xl" />)}
                  </div>
                ) : messages.length === 0 ? (
                  <p className="text-center text-sm text-text-muted py-8">No messages</p>
                ) : (
                  messages.map((m) => (
                    <div
                      key={m.id}
                      className={`rounded-xl p-3 text-xs ${
                        m.role === "user"
                          ? "bg-primary-50 border border-primary-100 ml-8"
                          : "bg-gray-50 border border-gray-100 mr-8"
                      }`}
                    >
                      <div className="flex items-center justify-between mb-1.5">
                        <span className={`font-semibold capitalize text-[10px] ${m.role === "user" ? "text-primary-700" : "text-text-muted"}`}>
                          {m.role}
                        </span>
                        <span className="text-[10px] text-text-muted">{formatDate(m.created_at)}</span>
                      </div>
                      <p className="text-text-secondary leading-relaxed whitespace-pre-wrap line-clamp-6">{m.content}</p>
                      {m.attachments_json && m.attachments_json.length > 0 && (
                        <div className="mt-1.5 flex flex-wrap gap-1">
                          {m.attachments_json.map((a, i) => (
                            <span key={i} className="flex items-center gap-1 text-[10px] bg-white border border-gray-200 rounded px-1.5 py-0.5 text-text-muted">
                              <Paperclip className="w-2.5 h-2.5" />
                              {a.name} ({formatSize(a.size)})
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          {view === "documents" && (
            docsLoading ? (
              <div className="p-4 space-y-2">
                {[1, 2, 3].map((i) => <Skeleton key={i} className="h-12 rounded-xl" />)}
              </div>
            ) : documents.length === 0 ? (
              <div className="flex items-center justify-center h-full text-text-muted text-sm">No documents uploaded</div>
            ) : (
              <ul className="divide-y divide-gray-50">
                {documents.map((d) => (
                  <li key={d.id} className="flex items-center gap-3 px-5 py-3">
                    <FileText className="w-3.5 h-3.5 text-text-muted shrink-0" />
                    <div className="flex-1 min-w-0">
                      <p className="text-xs font-medium text-text-primary truncate">{d.filename}</p>
                      <p className="text-[10px] text-text-muted">{d.content_type} · {formatDate(d.created_at)}</p>
                    </div>
                    <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium capitalize ${
                      d.status === "ready" ? "bg-green-100 text-green-700" :
                      d.status === "processing" ? "bg-yellow-100 text-yellow-700" :
                      d.status === "failed" ? "bg-red-100 text-red-700" :
                      "bg-gray-100 text-gray-600"
                    }`}>
                      {d.status}
                    </span>
                  </li>
                ))}
              </ul>
            )
          )}
        </div>
      </div>
    </div>
  );
}
