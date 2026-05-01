"use client";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Plus,
  MessageSquare,
  Trash2,
  User,
  Settings,
  ChevronRight,
  ChevronDown,
  Sparkles,
  LogOut,
  FolderOpen,
  Folder,
  Info,
  Pencil,
} from "lucide-react";
import { cn, groupThreadsByDate, truncate } from "@/lib/utils";
import { useChatStore } from "@/store/chat";
import { useAuthStore } from "@/store/auth";
import {
  createThread,
  deleteThread,
  getThreads,
  getProjects,
  createProject,
  deleteProject,
  updateProject,
} from "@/lib/api";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { Project } from "@/types";

interface SidebarProps {
  readonly onProfileOpen: () => void;
  readonly onProjectPanelOpen: (project: Project) => void;
}

// ── Single project row ────────────────────────────────────────────────────────

function ProjectRow({
  project,
  isActive,
  threads,
  activeThreadId,
  onSelectProject,
  onSelectThread,
  onDeleteThread,
  onDeleteProject,
  onRenameProject,
  onNewThread,
  onOpenPanel,
}: Readonly<{
  project: Project;
  isActive: boolean;
  threads: { id: string; title: string }[];
  activeThreadId: string | null;
  onSelectProject: (id: string) => void;
  onSelectThread: (id: string) => void;
  onDeleteThread: (id: string) => void;
  onDeleteProject: (id: string) => void;
  onRenameProject: (id: string, name: string) => void;
  onNewThread: (projectId: string) => void;
  onOpenPanel: (project: Project) => void;
}>) {
  const [expanded, setExpanded] = useState(isActive);
  const [editing, setEditing] = useState(false);
  const [nameVal, setNameVal] = useState(project.name);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (editing) inputRef.current?.focus();
  }, [editing]);

  const handleRename = () => {
    const trimmed = nameVal.trim();
    if (trimmed && trimmed !== project.name) onRenameProject(project.id, trimmed);
    setEditing(false);
  };

  return (
    <div className="relative">
      {/* Project header row */}
      <div
        className={cn(
          "flex items-center gap-1.5 px-2 py-2 rounded-xl cursor-pointer group transition-all",
          isActive ? "bg-primary-50 text-primary-700" : "text-text-secondary hover:bg-gray-50 hover:text-text-primary"
        )}
      >
        <button
          className="flex items-center gap-1.5 flex-1 min-w-0"
          onClick={() => { setExpanded((v) => !v); onSelectProject(project.id); }}
        >
          {expanded
            ? <FolderOpen className="w-3.5 h-3.5 shrink-0 text-amber-500" />
            : <Folder className="w-3.5 h-3.5 shrink-0 text-amber-500" />}
          {editing ? (
            <input
              ref={inputRef}
              value={nameVal}
              onChange={(e) => setNameVal(e.target.value)}
              onBlur={handleRename}
              onKeyDown={(e) => {
                if (e.key === "Enter") { handleRename(); }
                else if (e.key === "Escape") { setEditing(false); }
              }}
              className="flex-1 bg-transparent border-b border-primary-300 outline-none text-xs font-medium"
              onClick={(e) => e.stopPropagation()}
            />
          ) : (
            <span className="flex-1 truncate text-xs font-medium">{truncate(project.name, 22)}</span>
          )}
          {expanded
            ? <ChevronDown className="w-3 h-3 shrink-0 opacity-50" />
            : <ChevronRight className="w-3 h-3 shrink-0 opacity-50" />}
        </button>

        {/* Action icons */}
        <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity">
          {/* Open project panel */}
          <button
            title="Project details & instructions"
            className="p-0.5 rounded hover:text-primary-600"
            onClick={(e) => { e.stopPropagation(); onOpenPanel(project); }}
          >
            <Info className="w-3 h-3" />
          </button>
          {/* Rename */}
          <button
            title="Rename project"
            className="p-0.5 rounded hover:text-primary-600"
            onClick={(e) => { e.stopPropagation(); setEditing(true); }}
          >
            <Pencil className="w-3 h-3" />
          </button>
          {/* New thread inside project */}
          <button
            title="New chat in project"
            className="p-0.5 rounded hover:text-primary-600"
            onClick={(e) => { e.stopPropagation(); onNewThread(project.id); }}
          >
            <Plus className="w-3 h-3" />
          </button>
          {/* Delete project */}
          <button
            title="Delete project"
            className="p-0.5 rounded hover:text-red-500"
            onClick={(e) => { e.stopPropagation(); onDeleteProject(project.id); }}
          >
            <Trash2 className="w-3 h-3" />
          </button>
        </div>
      </div>

      {/* Threads inside project */}
      {expanded && (
        <ul className="ml-4 mt-0.5 space-y-0.5">
          {threads.length === 0 ? (
            <li className="text-[10px] text-text-muted px-2 py-1 italic">No chats yet</li>
          ) : (
            threads.map((t) => (
              <li key={t.id} className="group/thread">
                <div
                  className={cn(
                    "flex items-center gap-2 px-2 py-2 rounded-lg text-xs transition-all cursor-pointer",
                    activeThreadId === t.id
                      ? "bg-primary-100 text-primary-700 font-medium"
                      : "text-text-secondary hover:bg-gray-50 hover:text-text-primary"
                  )}
                >
                  <button
                    className="flex items-center gap-2 flex-1 min-w-0 text-left"
                    onClick={() => onSelectThread(t.id)}
                  >
                    <MessageSquare className="w-3 h-3 shrink-0 opacity-50" />
                    <span className="truncate">{truncate(t.title, 20)}</span>
                  </button>
                  <button
                    title="Delete chat"
                    onClick={(e) => { e.stopPropagation(); onDeleteThread(t.id); }}
                    className="opacity-0 group-hover/thread:opacity-100 p-0.5 rounded hover:text-red-500 transition-all shrink-0"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                </div>
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}

// ── Main sidebar ──────────────────────────────────────────────────────────────

export default function Sidebar({ onProfileOpen, onProjectPanelOpen }: SidebarProps) {
  const router = useRouter();
  const {
    threads, projects,
    activeThreadId, activeProjectId,
    setThreads, addThread, removeThread, setActiveThread,
    setProjects, addProject, removeProject, updateProject: updateProjectStore,
    setActiveProject,
  } = useChatStore();
  const { user, logout } = useAuthStore();
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [creatingProject, setCreatingProject] = useState(false);

  useEffect(() => {
    Promise.all([getThreads(), getProjects()])
      .then(([t, p]) => { setThreads(t); setProjects(p); })
      .finally(() => setLoading(false));
  }, [setThreads, setProjects]);

  const handleNew = async () => {
    setCreating(true);
    try {
      const t = await createThread("New Chat");
      addThread(t);
      setActiveThread(t.id);
    } finally {
      setCreating(false);
    }
  };

  const handleNewProjectThread = async (projectId: string) => {
    const t = await createThread("New Chat", projectId);
    addThread(t);
    setActiveThread(t.id);
    setActiveProject(projectId);
  };

  const handleNewProject = async () => {
    setCreatingProject(true);
    try {
      const p = await createProject("New Project");
      addProject(p);
      setActiveProject(p.id);
    } finally {
      setCreatingProject(false);
    }
  };

  const handleDeleteThread = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    try {
      await deleteThread(id);
      removeThread(id);
    } catch { /* network error — leave in list */ }
  };

  const handleDeleteThreadById = async (id: string) => {
    try {
      await deleteThread(id);
      removeThread(id);
    } catch { /* network error — leave in list */ }
  };

  const handleDeleteProject = async (id: string) => {
    try {
      await deleteProject(id);
      removeProject(id);
    } catch { /* network error — leave in list */ }
  };

  const handleRenameProject = async (id: string, name: string) => {
    const updated = await updateProject(id, name);
    updateProjectStore(id, { name: updated.name });
  };

  const handleLogout = () => {
    logout();
    router.push("/login");
  };

  const initials = user?.full_name
    ? user.full_name.split(" ").map((n) => n[0]).join("").slice(0, 2).toUpperCase()
    : user?.email?.slice(0, 2).toUpperCase() ?? "U";

  // Threads that belong to no project
  const standaloneThreads = threads.filter((t) => !t.project_id);
  const groups = groupThreadsByDate(standaloneThreads);

  return (
    <aside className="flex flex-col w-64 h-full bg-white/95 backdrop-blur border-r border-gray-100 shadow-soft">
      {/* Logo */}
      <div className="flex items-center gap-2.5 px-5 py-4 border-b border-gray-100">
        <div className="flex items-center justify-center w-8 h-8 rounded-xl bg-gradient-primary shadow-card">
          <Sparkles className="w-4 h-4 text-white" />
        </div>
        <span className="font-bold text-text-primary text-sm">RAG Intelligence</span>
      </div>

      {/* Action buttons */}
      <div className="px-4 py-3 flex gap-2">
        <Button onClick={handleNew} disabled={creating} className="flex-1 gap-1.5 rounded-xl" size="md">
          <Plus className="w-4 h-4" />
          {creating ? "Creating…" : "New Chat"}
        </Button>
        <Button
          onClick={handleNewProject}
          disabled={creatingProject}
          variant="outline"
          className="px-2.5 rounded-xl"
          size="md"
          title="New Project"
        >
          <Folder className="w-4 h-4 text-amber-500" />
        </Button>
      </div>

      {/* Thread + Project list */}
      <div className="flex-1 overflow-y-auto px-3 pb-3 space-y-3">
        {loading ? (
          <div className="space-y-2 pt-2">
            {[1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-9 rounded-xl" />)}
          </div>
        ) : (
          <>
            {/* Projects section */}
            {projects.length > 0 && (
              <div>
                <p className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-text-muted">
                  Projects
                </p>
                <div className="space-y-0.5">
                  {projects.map((p) => (
                    <ProjectRow
                      key={p.id}
                      project={p}
                      isActive={activeProjectId === p.id}
                      threads={threads.filter((t) => t.project_id === p.id)}
                      activeThreadId={activeThreadId}
                      onSelectProject={setActiveProject}
                      onSelectThread={(id) => { setActiveThread(id); setActiveProject(p.id); }}
                      onDeleteThread={handleDeleteThreadById}
                      onDeleteProject={handleDeleteProject}
                      onRenameProject={handleRenameProject}
                      onNewThread={handleNewProjectThread}
                      onOpenPanel={onProjectPanelOpen}
                    />
                  ))}
                </div>
              </div>
            )}

            {/* Standalone chats */}
            {Object.entries(groups).map(([label, items]) =>
              items.length === 0 ? null : (
                <div key={label}>
                  <p className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-text-muted">
                    {label}
                  </p>
                  <ul className="space-y-0.5">
                    {items.map((t) => (
                      <li key={t.id} className="group/item">
                        <div
                          className={cn(
                            "flex items-center gap-2 px-3 py-2.5 rounded-xl text-sm transition-all duration-150",
                            activeThreadId === t.id
                              ? "bg-primary-50 text-primary-700 font-medium"
                              : "text-text-secondary hover:bg-gray-50 hover:text-text-primary"
                          )}
                        >
                          <button
                            className="flex items-center gap-2 flex-1 min-w-0 text-left"
                            onClick={() => setActiveThread(t.id)}
                          >
                            <MessageSquare className="w-3.5 h-3.5 shrink-0 opacity-60" />
                            <span className="flex-1 truncate">{truncate(t.title, 24)}</span>
                          </button>
                          <button
                            title="Delete chat"
                            onClick={(e) => { e.stopPropagation(); handleDeleteThread(e, t.id); }}
                            className="opacity-0 group-hover/item:opacity-100 p-0.5 rounded-md hover:text-red-500 transition-all shrink-0"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              )
            )}

            {!loading && threads.length === 0 && projects.length === 0 && (
              <div className="flex flex-col items-center py-8 text-text-muted">
                <MessageSquare className="w-8 h-8 opacity-40 mb-2" />
                <p className="text-xs">No chats yet</p>
              </div>
            )}
          </>
        )}
      </div>

      {/* User area */}
      <div className="border-t border-gray-100 p-3">
        {(user?.role === "admin" || user?.role === "manager") && (
          <button
            onClick={() => router.push("/admin")}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-xs text-text-secondary hover:bg-gray-50 hover:text-primary-600 transition-all mb-1"
          >
            <Settings className="w-3.5 h-3.5" />
            {user.role === "admin" ? "Admin Panel" : "Manager Panel"}
            <ChevronRight className="w-3 h-3 ml-auto" />
          </button>
        )}
        <button
          onClick={onProfileOpen}
          className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl hover:bg-gray-50 transition-all group"
        >
          <Avatar className="w-7 h-7">
            <AvatarFallback className="text-xs">{initials}</AvatarFallback>
          </Avatar>
          <div className="flex-1 text-left min-w-0">
            <p className="text-xs font-medium text-text-primary truncate">
              {user?.full_name ?? user?.email}
            </p>
            <p className="text-[10px] text-text-muted capitalize">{user?.role}</p>
          </div>
          <User className="w-3.5 h-3.5 text-text-muted opacity-0 group-hover:opacity-100 transition-opacity" />
        </button>
        <button
          onClick={handleLogout}
          className="w-full flex items-center gap-2 px-3 py-1.5 mt-1 rounded-xl text-xs text-text-muted hover:text-red-500 hover:bg-red-50 transition-all"
        >
          <LogOut className="w-3.5 h-3.5" />
          Sign out
        </button>
      </div>
    </aside>
  );
}
