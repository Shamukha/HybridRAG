"use client";
import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { User } from "@/types";
import { useChatStore } from "./chat";
import { useFilesStore } from "./files";

interface AuthState {
  user: User | null;
  accessToken: string | null;
  refreshToken: string | null;
  setTokens: (access: string, refresh: string) => void;
  setUser: (user: User) => void;
  logout: () => void;
  isAuthenticated: () => boolean;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      user: null,
      accessToken: null,
      refreshToken: null,

      setTokens(access, refresh) {
        set({ accessToken: access, refreshToken: refresh });
        if (globalThis.window !== undefined) {
          localStorage.setItem("access_token", access);
          localStorage.setItem("refresh_token", refresh);
        }
      },

      setUser(user) {
        set({ user });
      },

      logout() {
        set({ user: null, accessToken: null, refreshToken: null });
        if (globalThis.window !== undefined) {
          localStorage.removeItem("access_token");
          localStorage.removeItem("refresh_token");
        }
        useChatStore.getState().clearAll();
        useFilesStore.setState({ byThread: {} });
      },

      isAuthenticated() {
        return !!get().accessToken;
      },
    }),
    {
      name: "auth-storage",
      partialize: (s) => ({ accessToken: s.accessToken, refreshToken: s.refreshToken, user: s.user }),
    }
  )
);
