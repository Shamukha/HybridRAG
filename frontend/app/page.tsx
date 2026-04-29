"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/store/auth";

export default function RootPage() {
  const router = useRouter();
  const { accessToken } = useAuthStore();

  useEffect(() => {
    router.replace(accessToken ? "/chat" : "/login");
  }, [accessToken, router]);

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-app">
      <div className="w-10 h-10 border-4 border-white/30 border-t-white rounded-full animate-spin" />
    </div>
  );
}
