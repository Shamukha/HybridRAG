"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ChevronRight, Sparkles } from "lucide-react";
import { useAuthStore } from "@/store/auth";
import { getMe } from "@/lib/api";
import Sidebar from "@/components/chat/Sidebar";
import ChatArea from "@/components/chat/ChatArea";
import ProjectPanel from "@/components/chat/ProjectPanel";
import ProfileDashboard from "@/components/profile/ProfileDashboard";
import AdminPanel from "@/components/admin/AdminPanel";
import type { Project } from "@/types";

export default function ChatPage() {
  const router = useRouter();
  const { accessToken, user, setUser } = useAuthStore();
  const [profileOpen, setProfileOpen] = useState(false);
  const [adminOpen, setAdminOpen] = useState(false);
  const [activePanel, setActivePanel] = useState<Project | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(true);

  useEffect(() => {
    if (!accessToken) {
      router.replace("/login");
      return;
    }
    if (!user) {
      getMe().then(setUser).catch(() => router.replace("/login"));
    }
  }, [accessToken, user, setUser, router]);

  if (!accessToken) return null;

  return (
    <div className="flex h-screen overflow-hidden bg-surface">
      {/* Sidebar */}
      <div className={sidebarOpen ? "flex-shrink-0" : "hidden"}>
        <Sidebar
          onProfileOpen={() => setProfileOpen(true)}
          onProjectPanelOpen={(p) => setActivePanel((cur) => cur?.id === p.id ? null : p)}
          onCollapse={() => setSidebarOpen(false)}
        />
      </div>

      {/* Expand button shown when sidebar is collapsed */}
      {!sidebarOpen && (
        <button
          onClick={() => setSidebarOpen(true)}
          title="Open sidebar"
          className="flex-shrink-0 flex flex-col items-center justify-center w-9 h-full bg-white/95 border-r border-gray-100 shadow-soft hover:bg-gray-50 transition-colors group"
        >
          <div className="flex items-center justify-center w-7 h-7 rounded-lg bg-gradient-primary shadow-card mb-2">
            <Sparkles className="w-3.5 h-3.5 text-white" />
          </div>
          <ChevronRight className="w-4 h-4 text-text-muted group-hover:text-text-primary transition-colors" />
        </button>
      )}

      <main className="flex-1 flex min-w-0 overflow-hidden">
        <div className="flex-1 flex flex-col min-w-0">
          <ChatArea />
        </div>
        {activePanel && (
          <ProjectPanel project={activePanel} onClose={() => setActivePanel(null)} />
        )}
      </main>

      {profileOpen && (
        <ProfileDashboard onClose={() => setProfileOpen(false)} />
      )}

      {adminOpen && user?.role === "admin" && (
        <AdminPanel onClose={() => setAdminOpen(false)} />
      )}
    </div>
  );
}
