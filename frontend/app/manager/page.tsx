"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/store/auth";
import ManagerPanel from "@/components/manager/ManagerPanel";

export default function ManagerPage() {
  const router = useRouter();
  const { accessToken, user } = useAuthStore();

  useEffect(() => {
    if (!accessToken) router.replace("/login");
    else if (user && user.role !== "manager") router.replace("/chat");
  }, [accessToken, user, router]);

  if (!user || user.role !== "manager") return null;

  return (
    <div className="min-h-screen bg-surface">
      <ManagerPanel onClose={() => router.push("/chat")} />
    </div>
  );
}
