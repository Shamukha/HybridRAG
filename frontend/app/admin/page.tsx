"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/store/auth";
import AdminPanel from "@/components/admin/AdminPanel";

export default function AdminPage() {
  const router = useRouter();
  const { accessToken, user } = useAuthStore();

  const isAllowed = user?.role === "admin" || user?.role === "manager";

  useEffect(() => {
    if (!accessToken) router.replace("/login");
    else if (user && !isAllowed) router.replace("/chat");
  }, [accessToken, user, isAllowed, router]);

  if (!user || !isAllowed) return null;

  return (
    <div className="min-h-screen bg-surface">
      <AdminPanel onClose={() => router.push("/chat")} />
    </div>
  );
}
