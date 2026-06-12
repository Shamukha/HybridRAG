"use client";
import { create } from "zustand";
import type { Message, Project, Team, Thread } from "@/types";

interface ChatState {
  threads: Thread[];
  projects: Project[];
  teams: Team[];
  activeThreadId: string | null;
  activeProjectId: string | null;
  messages: Record<string, Message[]>;
  isStreaming: boolean;
  setThreads: (threads: Thread[]) => void;
  addThread: (thread: Thread) => void;
  removeThread: (id: string) => void;
  setActiveThread: (id: string | null) => void;
  setMessages: (threadId: string, messages: Message[]) => void;
  addMessage: (threadId: string, message: Message) => void;
  appendToken: (threadId: string, msgId: string, token: string) => void;
  updateMessage: (threadId: string, msgId: string, patch: Partial<Message>) => void;
  setStreaming: (v: boolean) => void;
  updateThreadTitle: (id: string, title: string) => void;
  setProjects: (projects: Project[]) => void;
  addProject: (project: Project) => void;
  removeProject: (id: string) => void;
  updateProject: (id: string, patch: Partial<Project>) => void;
  setActiveProject: (id: string | null) => void;
  setTeams: (teams: Team[]) => void;
  addTeam: (team: Team) => void;
  removeTeam: (id: string) => void;
  updateTeam: (id: string, patch: Partial<Team>) => void;
  clearAll: () => void;
}

export const useChatStore = create<ChatState>()((set) => ({
  threads: [],
  projects: [],
  teams: [],
  activeThreadId: null,
  activeProjectId: null,
  messages: {},
  isStreaming: false,

  setThreads: (threads) => set({ threads }),

  addThread: (thread) =>
    set((s) => ({ threads: [thread, ...s.threads] })),

  removeThread: (id) =>
    set((s) => ({
      threads: s.threads.filter((t) => t.id !== id),
      activeThreadId: s.activeThreadId === id ? null : s.activeThreadId,
    })),

  setActiveThread: (id) => set({ activeThreadId: id }),

  setMessages: (threadId, messages) =>
    set((s) => ({ messages: { ...s.messages, [threadId]: messages } })),

  addMessage: (threadId, message) =>
    set((s) => ({
      messages: {
        ...s.messages,
        [threadId]: [...(s.messages[threadId] ?? []), message],
      },
    })),

  appendToken: (threadId, msgId, token) =>
    set((s) => {
      const msgs = s.messages[threadId] ?? [];
      const updated = msgs.map((m) =>
        m.id === msgId ? { ...m, content: m.content + token } : m
      );
      return { messages: { ...s.messages, [threadId]: updated } };
    }),

  updateMessage: (threadId, msgId, patch) =>
    set((s) => {
      const msgs = s.messages[threadId] ?? [];
      const updated = msgs.map((m) => (m.id === msgId ? { ...m, ...patch } : m));
      return { messages: { ...s.messages, [threadId]: updated } };
    }),

  setStreaming: (v) => set({ isStreaming: v }),

  updateThreadTitle: (id, title) =>
    set((s) => ({
      threads: s.threads.map((t) => (t.id === id ? { ...t, title } : t)),
    })),

  setProjects: (projects) => set({ projects }),

  addProject: (project) =>
    set((s) => ({ projects: [project, ...s.projects] })),

  removeProject: (id) =>
    set((s) => ({
      projects: s.projects.filter((p) => p.id !== id),
      threads: s.threads.filter((t) => t.project_id !== id),
      activeProjectId: s.activeProjectId === id ? null : s.activeProjectId,
    })),

  updateProject: (id, patch) =>
    set((s) => ({
      projects: s.projects.map((p) => (p.id === id ? { ...p, ...patch } : p)),
    })),

  setActiveProject: (id) => set({ activeProjectId: id }),

  setTeams: (teams) => set({ teams }),

  addTeam: (team) =>
    set((s) => ({ teams: [team, ...s.teams] })),

  removeTeam: (id) =>
    set((s) => ({
      teams: s.teams.filter((t) => t.id !== id),
      threads: s.threads.filter((t) => t.team_id !== id),
    })),

  updateTeam: (id, patch) =>
    set((s) => ({
      teams: s.teams.map((t) => (t.id === id ? { ...t, ...patch } : t)),
    })),

  clearAll: () => set({
    threads: [], projects: [], teams: [], activeThreadId: null, activeProjectId: null,
    messages: {}, isStreaming: false,
  }),
}));
