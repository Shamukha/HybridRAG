"use client";
import { create } from "zustand";
import type { Message, Thread } from "@/types";

interface ChatState {
  threads: Thread[];
  activeThreadId: string | null;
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
  clearAll: () => void;
}

export const useChatStore = create<ChatState>()((set) => ({
  threads: [],
  activeThreadId: null,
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

  clearAll: () => set({ threads: [], activeThreadId: null, messages: {}, isStreaming: false }),
}));
