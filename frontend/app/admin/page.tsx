"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/store/auth";
import AdminPanel from "@/components/admin/AdminPanel";

export default function AdminPage() {
  const router = useRouter();
  const { accessToken, user } = useAuthStore();

  useEffect(() => {
    if (!accessToken) router.replace("/login");
    else if (user?.role === "manager") router.replace("/manager");
    else if (user?.role !== "admin") router.replace("/chat");
  }, [accessToken, user, router]);

  if (user?.role !== "admin") return null;

  return (
    <div className="min-h-screen bg-surface">
      <AdminPanel onClose={() => router.push("/chat")} />
    </div>
  );
}
