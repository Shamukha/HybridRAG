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
  Users as UsersIcon,
  Eye,
  FileText,
} from "lucide-react";
import { cn, groupThreadsByDate, truncate } from "@/lib/utils";
import { useChatStore } from "@/store/chat";
import { useAuthStore } from "@/store/auth";
import {
  createThread,
  createTeamThread,
  deleteThread,
  getThreads,
  getProjects,
  createProject,
  deleteProject,
  updateProject,
  listTeams,
  listTeamThreads,
  getTeam,
  type TeamDetail,
} from "@/lib/api";
import MyAccessModal from "@/components/teams/MyAccessModal";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { Project, Team, Thread } from "@/types";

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
          <button
            title="Project details & instructions"
            className="p-0.5 rounded hover:text-primary-600"
            onClick={(e) => { e.stopPropagation(); onOpenPanel(project); }}
          >
            <Info className="w-3 h-3" />
          </button>
          <button
            title="Rename project"
            className="p-0.5 rounded hover:text-primary-600"
            onClick={(e) => { e.stopPropagation(); setEditing(true); }}
          >
            <Pencil className="w-3 h-3" />
          </button>
          <button
            title="New chat in project"
            className="p-0.5 rounded hover:text-primary-600"
            onClick={(e) => { e.stopPropagation(); onNewThread(project.id); }}
          >
            <Plus className="w-3 h-3" />
          </button>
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

// ── Team files modal (role-aware) ─────────────────────────────────────────────

function teamFileStatusClass(status: string): string {
  if (status === "ready") return "bg-green-100 text-green-700";
  if (status === "failed") return "bg-red-100 text-red-700";
  return "bg-amber-100 text-amber-700";
}

function TeamFilesModal({
  team,
  isManager,
  onClose,
}: Readonly<{ team: Team; isManager: boolean; onClose: () => void }>) {
  const [detail, setDetail] = useState<TeamDetail | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    getTeam(team.id)
      .then(setDetail)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [team.id]);

  const renderBody = () => {
    if (loading) return <p className="text-sm text-text-muted">Loading…</p>;
    if (!detail) return <p className="text-sm text-text-muted italic">Could not load team details.</p>;

    // Members see only documents they can access; managers see all with restriction labels
    const visibleDocs = isManager
      ? detail.documents
      : detail.documents.filter((d) => !d.restricted);

    if (visibleDocs.length === 0) {
      return (
        <p className="text-sm text-text-muted italic">
          {isManager ? "No documents in this team yet." : "No accessible documents in this team."}
        </p>
      );
    }

    return (
      <ul className="space-y-1">
        {visibleDocs.map((d) => (
          <li
            key={d.document_id}
            className={`flex items-center gap-2 px-3 py-2 rounded-lg text-sm border ${
              isManager && d.restricted
                ? "bg-red-50 border-red-100"
                : "bg-gray-50 border-gray-100"
            }`}
          >
            <FileText className="w-4 h-4 text-text-muted shrink-0" />
            <span className="flex-1 truncate">{d.filename}</span>
            <span className={`text-[10px] px-1.5 py-0.5 rounded font-medium ${teamFileStatusClass(d.status)}`}>
              {d.status}
            </span>
            {isManager && d.restricted && (
              <span className="text-[10px] text-red-600 font-medium">restricted</span>
            )}
          </li>
        ))}
      </ul>
    );
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <button
        type="button"
        aria-label="Close"
        className="absolute inset-0 bg-black/30 backdrop-blur-sm w-full cursor-default"
        onClick={onClose}
      />
      <div className="relative bg-white rounded-2xl shadow-xl max-w-md w-full max-h-[70vh] overflow-y-auto p-6 m-4">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-base font-bold flex items-center gap-2">
            <UsersIcon className="w-4 h-4 text-indigo-500" />
            {team.name} — {isManager ? "All Files" : "My Accessible Files"}
          </h2>
          <button onClick={onClose} className="p-1 rounded hover:bg-gray-100 text-text-muted">
            ✕
          </button>
        </div>
        {!isManager && (
          <p className="text-xs text-text-muted mb-3">
            Files you can query in this team. Restricted files are not shown.
          </p>
        )}
        {renderBody()}
      </div>
    </div>
  );
}

// ── Single team row with expandable threads ───────────────────────────────────

function TeamRow({
  team,
  isManager,
  activeThreadId,
  onSelectThread,
  onDeleteThread,
  onNewThread,
}: Readonly<{
  team: Team;
  isManager: boolean;
  activeThreadId: string | null;
  onSelectThread: (id: string) => void;
  onDeleteThread: (id: string) => void;
  onNewThread: (teamId: string) => Promise<void>;
}>) {
  const [expanded, setExpanded] = useState(false);
  const [threads, setThreads] = useState<Thread[]>([]);
  const [loadingThreads, setLoadingThreads] = useState(false);
  const [showFiles, setShowFiles] = useState(false);

  const loadThreads = () => {
    setLoadingThreads(true);
    listTeamThreads(team.id)
      .then(setThreads)
      .catch(() => {})
      .finally(() => setLoadingThreads(false));
  };

  const toggle = () => {
    if (!expanded) loadThreads();
    setExpanded((v) => !v);
  };

  const handleNew = async () => {
    // Await thread creation before reloading so the new thread is visible
    await onNewThread(team.id);
    loadThreads();
    setExpanded(true);
  };

  const handleDeleteThread = (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    onDeleteThread(id);
    setThreads((prev) => prev.filter((x) => x.id !== id));
  };

  return (
    <div className="relative">
      <div className="flex items-center gap-1.5 px-2 py-2 rounded-xl group text-text-secondary hover:bg-gray-50 hover:text-text-primary transition-colors">
        <button
          className="flex items-center gap-1.5 flex-1 min-w-0"
          onClick={toggle}
        >
          <UsersIcon className="w-3.5 h-3.5 shrink-0 text-indigo-500" />
          <span className="flex-1 truncate text-xs font-medium">{truncate(team.name, 18)}</span>
          <span className="text-[10px] text-text-muted mr-1">{team.document_count}d</span>
          {expanded
            ? <ChevronDown className="w-3 h-3 shrink-0 opacity-50" />
            : <ChevronRight className="w-3 h-3 shrink-0 opacity-50" />}
        </button>

        <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity">
          <button
            title="View team files"
            className="p-0.5 rounded hover:text-indigo-600"
            onClick={(e) => { e.stopPropagation(); setShowFiles(true); }}
          >
            <Info className="w-3 h-3" />
          </button>
          <button
            title="New chat in this team"
            className="p-0.5 rounded hover:text-primary-600"
            onClick={(e) => { e.stopPropagation(); void handleNew(); }}
          >
            <Plus className="w-3 h-3" />
          </button>
        </div>
      </div>

      {expanded && (
        <ul className="ml-4 mt-0.5 space-y-0.5">
          {loadingThreads && (
            <li className="text-[10px] text-text-muted px-2 py-1">Loading…</li>
          )}
          {!loadingThreads && threads.length === 0 && (
            <li className="text-[10px] text-text-muted px-2 py-1 italic">No chats yet — click + to start one</li>
          )}
          {!loadingThreads && threads.map((t) => (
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
                  onClick={(e) => handleDeleteThread(e, t.id)}
                  className="opacity-0 group-hover/thread:opacity-100 p-0.5 rounded hover:text-red-500 transition-all shrink-0"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {showFiles && (
        <TeamFilesModal
          team={team}
          isManager={isManager}
          onClose={() => setShowFiles(false)}
        />
      )}
    </div>
  );
}

// ── Main sidebar ──────────────────────────────────────────────────────────────

export default function Sidebar({ onProfileOpen, onProjectPanelOpen }: SidebarProps) {
  const router = useRouter();
  const {
    threads, projects, teams,
    activeThreadId, activeProjectId,
    setThreads, addThread, removeThread, setActiveThread,
    setProjects, addProject, removeProject, updateProject: updateProjectStore,
    setActiveProject, setTeams,
  } = useChatStore();
  const { user, logout } = useAuthStore();
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [creatingProject, setCreatingProject] = useState(false);
  const [teamsExpanded, setTeamsExpanded] = useState(true);
  const [showAccess, setShowAccess] = useState(false);

  const isManagerOrAdmin = user?.role === "manager" || user?.role === "admin";

  useEffect(() => {
    Promise.all([getThreads(), getProjects(), listTeams().catch(() => [])])
      .then(([t, p, tm]) => { setThreads(t); setProjects(p); setTeams(tm); })
      .catch(() => { /* auth error — store cleared, page guard will redirect */ })
      .finally(() => setLoading(false));
  }, [setThreads, setProjects, setTeams]);

  const handleNewTeamThread = async (teamId: string): Promise<void> => {
    const t = await createTeamThread(teamId);
    addThread(t);
    setActiveThread(t.id);
  };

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

  // Threads that belong to no project and no team
  const standaloneThreads = threads.filter((t) => !t.project_id && !t.team_id);
  const groups = groupThreadsByDate(standaloneThreads);

  const showTeamsSection = teams.length > 0 || isManagerOrAdmin;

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
            {/* Teams section — always visible for managers, hidden for others when empty */}
            {showTeamsSection && (
              <div>
                <button
                  type="button"
                  onClick={() => setTeamsExpanded((v) => !v)}
                  className="w-full flex items-center gap-1.5 px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-text-muted hover:text-text-primary"
                >
                  {teamsExpanded
                    ? <ChevronDown className="w-3 h-3" />
                    : <ChevronRight className="w-3 h-3" />}
                  <UsersIcon className="w-3 h-3" />
                  Teams ({teams.length})
                </button>
                {teamsExpanded && (
                  <div className="space-y-0.5 mt-1">
                    {teams.length === 0 ? (
                      <p className="text-[10px] text-text-muted px-2 py-1 italic">
                        No teams yet — create one in Manager Panel
                      </p>
                    ) : (
                      teams.map((t) => (
                        <TeamRow
                          key={t.id}
                          team={t}
                          isManager={isManagerOrAdmin}
                          activeThreadId={activeThreadId}
                          onSelectThread={(id) => setActiveThread(id)}
                          onDeleteThread={handleDeleteThreadById}
                          onNewThread={handleNewTeamThread}
                        />
                      ))
                    )}
                  </div>
                )}
              </div>
            )}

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
                            onClick={(e) => { e.stopPropagation(); void handleDeleteThread(e, t.id); }}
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

            {!loading && threads.length === 0 && projects.length === 0 && teams.length === 0 && (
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
        <button
          onClick={() => setShowAccess(true)}
          className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-xs text-text-secondary hover:bg-gray-50 hover:text-primary-600 transition-all mb-1"
        >
          <Eye className="w-3.5 h-3.5" />
          My Access
          <ChevronRight className="w-3 h-3 ml-auto" />
        </button>
        {user?.role === "admin" && (
          <button
            onClick={() => router.push("/admin")}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-xs text-text-secondary hover:bg-gray-50 hover:text-primary-600 transition-all mb-1"
          >
            <Settings className="w-3.5 h-3.5" />
            Admin Panel
            <ChevronRight className="w-3 h-3 ml-auto" />
          </button>
        )}
        {user?.role === "manager" && (
          <button
            onClick={() => router.push("/manager")}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-xs text-text-secondary hover:bg-gray-50 hover:text-indigo-600 transition-all mb-1"
          >
            <UsersIcon className="w-3.5 h-3.5" />
            Manager Panel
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

      {showAccess && <MyAccessModal onClose={() => setShowAccess(false)} />}
    </aside>
  );
}
