"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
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
      <Sidebar
        onProfileOpen={() => setProfileOpen(true)}
        onProjectPanelOpen={(p) => setActivePanel((cur) => cur?.id === p.id ? null : p)}
      />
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
