"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/store/auth";
import ProfileDashboard from "@/components/profile/ProfileDashboard";

export default function ProfilePage() {
  const router = useRouter();
  const { accessToken } = useAuthStore();

  useEffect(() => {
    if (!accessToken) router.replace("/login");
  }, [accessToken, router]);

  if (!accessToken) return null;

  return (
    <div className="min-h-screen bg-surface">
      <ProfileDashboard onClose={() => router.push("/chat")} />
    </div>
  );
}
