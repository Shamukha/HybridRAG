"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Plus,
  MessageSquare,
  Trash2,
  User,
  Settings,
  ChevronRight,
  Sparkles,
  LogOut,
} from "lucide-react";
import { cn, groupThreadsByDate, truncate } from "@/lib/utils";
import { useChatStore } from "@/store/chat";
import { useAuthStore } from "@/store/auth";
import { createThread, deleteThread, getThreads } from "@/lib/api";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

interface SidebarProps {
  onProfileOpen: () => void;
}

export default function Sidebar({ onProfileOpen }: SidebarProps) {
  const router = useRouter();
  const { threads, activeThreadId, setThreads, addThread, removeThread, setActiveThread } =
    useChatStore();
  const { user, logout } = useAuthStore();
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [hoverId, setHoverId] = useState<string | null>(null);

  useEffect(() => {
    getThreads()
      .then(setThreads)
      .finally(() => setLoading(false));
  }, [setThreads]);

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

  const handleDelete = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    await deleteThread(id);
    removeThread(id);
  };

  const handleLogout = () => {
    logout();
    router.push("/login");
  };

  const groups = groupThreadsByDate(threads);
  const initials = user?.full_name
    ? user.full_name.split(" ").map((n) => n[0]).join("").slice(0, 2).toUpperCase()
    : user?.email?.slice(0, 2).toUpperCase() ?? "U";

  return (
    <aside className="flex flex-col w-64 h-full bg-white/95 backdrop-blur border-r border-gray-100 shadow-soft">
      {/* Logo */}
      <div className="flex items-center gap-2.5 px-5 py-4 border-b border-gray-100">
        <div className="flex items-center justify-center w-8 h-8 rounded-xl bg-gradient-primary shadow-card">
          <Sparkles className="w-4 h-4 text-white" />
        </div>
        <span className="font-bold text-text-primary text-sm">RAG Intelligence</span>
      </div>

      {/* New Chat */}
      <div className="px-4 py-3">
        <Button
          onClick={handleNew}
          disabled={creating}
          className="w-full gap-2 rounded-xl"
          size="md"
        >
          <Plus className="w-4 h-4" />
          {creating ? "Creating…" : "New Chat"}
        </Button>
      </div>

      {/* Thread list */}
      <div className="flex-1 overflow-y-auto px-3 pb-3 space-y-4">
        {loading ? (
          <div className="space-y-2 pt-2">
            {[1, 2, 3, 4].map((i) => (
              <Skeleton key={i} className="h-9 rounded-xl" />
            ))}
          </div>
        ) : (
          Object.entries(groups).map(([label, items]) =>
            items.length === 0 ? null : (
              <div key={label}>
                <p className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-text-muted">
                  {label}
                </p>
                <ul className="space-y-0.5">
                  {items.map((t) => (
                    <li key={t.id}>
                      <button
                        onClick={() => setActiveThread(t.id)}
                        onMouseEnter={() => setHoverId(t.id)}
                        onMouseLeave={() => setHoverId(null)}
                        className={cn(
                          "w-full flex items-center gap-2 px-3 py-2.5 rounded-xl text-left text-sm transition-all duration-150 group",
                          activeThreadId === t.id
                            ? "bg-primary-50 text-primary-700 font-medium"
                            : "text-text-secondary hover:bg-gray-50 hover:text-text-primary"
                        )}
                      >
                        <MessageSquare className="w-3.5 h-3.5 shrink-0 opacity-60" />
                        <span className="flex-1 truncate">{truncate(t.title, 28)}</span>
                        {hoverId === t.id && (
                          <button
                            onClick={(e) => handleDelete(e, t.id)}
                            className="opacity-0 group-hover:opacity-100 p-0.5 rounded-md hover:text-red-500 transition-all"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )
          )
        )}

        {!loading && threads.length === 0 && (
          <div className="flex flex-col items-center py-8 text-text-muted">
            <MessageSquare className="w-8 h-8 opacity-40 mb-2" />
            <p className="text-xs">No chats yet</p>
          </div>
        )}
      </div>

      {/* User area */}
      <div className="border-t border-gray-100 p-3">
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
