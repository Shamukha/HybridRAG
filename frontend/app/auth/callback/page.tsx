"use client";
import { useEffect, useRef, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuthStore } from "@/store/auth";
import { googleCodeExchange, getMe } from "@/lib/api";
import { Sparkles } from "lucide-react";

function CallbackContent() {
  const router = useRouter();
  const params = useSearchParams();
  const { setTokens, setUser } = useAuthStore();
  const calledRef = useRef(false);

  useEffect(() => {
    if (calledRef.current) return;
    calledRef.current = true;

    const code = params.get("code");
    if (!code) {
      router.replace("/login");
      return;
    }
    const redirectUri = process.env.NEXT_PUBLIC_GOOGLE_REDIRECT_URI
      ?? `${window.location.origin}/auth/callback`;
    googleCodeExchange(code, redirectUri)
      .then(async (tokens) => {
        setTokens(tokens.access_token, tokens.refresh_token);
        const me = await getMe();
        setUser(me);
        router.replace("/chat");
      })
      .catch(() => router.replace("/login"));
  }, [params, router, setTokens, setUser]);

  return (
    <div className="flex flex-col items-center gap-4">
      <div className="w-14 h-14 rounded-2xl bg-gradient-primary flex items-center justify-center shadow-glow">
        <Sparkles className="w-7 h-7 text-white animate-pulse-soft" />
      </div>
      <p className="text-white/90 font-medium">Signing you in…</p>
    </div>
  );
}

export default function CallbackPage() {
  return (
    <main className="min-h-screen flex items-center justify-center bg-gradient-app">
      <Suspense>
        <CallbackContent />
      </Suspense>
    </main>
  );
}
