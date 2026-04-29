"use client";
import { create } from "zustand";
import type { UploadedFile } from "@/types";
import { uploadFile, getDocumentStatus } from "@/lib/api";

interface FilesState {
  // keyed by threadId — isolates pending files per chat
  byThread: Record<string, UploadedFile[]>;
  addFile: (file: File, threadId: string) => Promise<void>;
  removeFile: (threadId: string, id: string) => void;
  clearThread: (threadId: string) => void;
  getThreadFiles: (threadId: string) => UploadedFile[];
}

function updateFile(
  set: (fn: (s: FilesState) => Partial<FilesState>) => void,
  threadId: string,
  id: string,
  patch: Partial<UploadedFile>
) {
  set((s) => ({
    byThread: {
      ...s.byThread,
      [threadId]: (s.byThread[threadId] ?? []).map((f) =>
        f.id === id ? { ...f, ...patch } : f
      ),
    },
  }));
}

async function pollUntilReady(
  docId: number,
  onDone: (status: UploadedFile["status"]) => void
) {
  for (let i = 0; i < 30; i++) {
    await new Promise((r) => setTimeout(r, 2000));
    try {
      const doc = await getDocumentStatus(docId);
      if (doc.status === "ready" || doc.status === "failed") {
        onDone(doc.status as UploadedFile["status"]);
        return;
      }
    } catch {
      // ignore transient errors
    }
  }
}

export const useFilesStore = create<FilesState>()((set, get) => ({
  byThread: {},

  getThreadFiles: (threadId) => get().byThread[threadId] ?? [],

  addFile: async (file: File, threadId: string) => {
    const id = `${Date.now()}-${Math.random()}`;
    const placeholder: UploadedFile = {
      id, file, name: file.name, size: file.size, type: file.type,
      uploading: true, progress: 0, status: "uploading",
    };

    set((s) => ({
      byThread: {
        ...s.byThread,
        [threadId]: [...(s.byThread[threadId] ?? []), placeholder],
      },
    }));

    let doc;
    try {
      doc = await uploadFile(file, undefined, threadId);
    } catch {
      set((s) => ({
        byThread: {
          ...s.byThread,
          [threadId]: (s.byThread[threadId] ?? []).filter((f) => f.id !== id),
        },
      }));
      return;
    }

    updateFile(set, threadId, id, { uploading: false, progress: 100, docId: doc.id, status: "processing" });
    pollUntilReady(doc.id, (status) => updateFile(set, threadId, id, { status }));
  },

  removeFile: (threadId, id) =>
    set((s) => ({
      byThread: {
        ...s.byThread,
        [threadId]: (s.byThread[threadId] ?? []).filter((f) => f.id !== id),
      },
    })),

  clearThread: (threadId) =>
    set((s) => ({
      byThread: { ...s.byThread, [threadId]: [] },
    })),
}));
