"use client";
import { useEffect, useRef, useState } from "react";
import { Sparkles, MessageSquare } from "lucide-react";
import { useChatStore } from "@/store/chat";
import { useFilesStore } from "@/store/files";
import { streamMessage, getMessages } from "@/lib/api";
import MessageBubble from "./MessageBubble";
import InputBar from "./InputBar";
import type { Message, MessageAttachment } from "@/types";

function renderMessages(loading: boolean, msgs: Message[], onSuggestion: (s: string) => void) {
  if (loading) {
    return (
      <div className="flex justify-center py-8">
        <div className="w-6 h-6 border-2 border-primary-400 border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }
  if (msgs.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-16 text-text-muted">
        <MessageSquare className="w-8 h-8 opacity-30 mb-2" />
        <p className="text-sm">Start the conversation</p>
      </div>
    );
  }
  return msgs.map((msg) => <MessageBubble key={msg.id} message={msg} onSuggestionClick={onSuggestion} />);
}

export default function ChatArea() {
  const {
    activeThreadId,
    messages,
    isStreaming,
    setMessages,
    addMessage,
    appendToken,
    updateMessage,
    setStreaming,
    updateThreadTitle,
  } = useChatStore();
  const { getThreadFiles, clearThread } = useFilesStore();
  const bottomRef = useRef<HTMLDivElement>(null);
  const [loadingHistory, setLoadingHistory] = useState(false);

  // Load message history from DB when a thread is first activated
  useEffect(() => {
    if (!activeThreadId) return;
    if (messages[activeThreadId]) return;
    setLoadingHistory(true);
    getMessages(activeThreadId)
      .then((rows) => {
        const mapped: Message[] = rows.map((r) => ({
          id: String(r.id),
          role: r.role as Message["role"],
          content: r.content,
          citations: (r.citations_json as Message["citations"]) ?? undefined,
          // Restore file attachment chips from persisted DB data
          attachments: r.attachments_json?.length ? (r.attachments_json as MessageAttachment[]) : undefined,
          createdAt: r.created_at,
        }));
        setMessages(activeThreadId, mapped);
      })
      .catch(() => { /* auth cleared by api.ts; page guard will redirect */ })
      .finally(() => setLoadingHistory(false));
  }, [activeThreadId, messages, setMessages]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, activeThreadId]);

  const handleSend = async (text: string) => {
    if (!activeThreadId || isStreaming) return;

    const pending = getThreadFiles(activeThreadId);

    // Capture metadata for ready/processing files to attach to the message
    const attachments: MessageAttachment[] = pending
      .filter((f) => !f.uploading)
      .map((f) => ({ name: f.name, size: f.size, type: f.type }));

    // Wait briefly for any still-uploading files
    if (pending.some((f) => f.uploading)) {
      await new Promise((r) => setTimeout(r, 800));
    }

    clearThread(activeThreadId);

    const userMsg: Message = {
      id: `user-${Date.now()}`,
      role: "user",
      content: text,
      attachments: attachments.length > 0 ? attachments : undefined,
      createdAt: new Date().toISOString(),
    };
    addMessage(activeThreadId, userMsg);

    const asstId = `asst-${Date.now()}`;
    addMessage(activeThreadId, {
      id: asstId,
      role: "assistant",
      content: "",
      createdAt: new Date().toISOString(),
      isStreaming: true,
    });
    setStreaming(true);

    if ((messages[activeThreadId] ?? []).length === 0) {
      updateThreadTitle(activeThreadId, text.slice(0, 60));
    }

    await streamMessage(
      activeThreadId,
      text,
      {
        onToken: (token) => appendToken(activeThreadId, asstId, token),
        onDone: () => { updateMessage(activeThreadId, asstId, { isStreaming: false }); setStreaming(false); },
        onError: () => { updateMessage(activeThreadId, asstId, { isStreaming: false }); setStreaming(false); },
        onCitations: (citations) => updateMessage(activeThreadId, asstId, { citations }),
        onSuggestions: (suggestions) => updateMessage(activeThreadId, asstId, { suggestions }),
      },
      attachments.length > 0 ? attachments : undefined,
    );
  };

  const currentMessages = activeThreadId ? messages[activeThreadId] ?? [] : [];

  if (!activeThreadId) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center gap-6 p-8 bg-surface">
        <div className="flex flex-col items-center gap-4 text-center max-w-md animate-fade-in">
          <div className="w-16 h-16 rounded-2xl bg-gradient-primary flex items-center justify-center shadow-glow">
            <Sparkles className="w-8 h-8 text-white" />
          </div>
          <div>
            <h2 className="text-xl font-bold text-text-primary">Enterprise RAG Assistant</h2>
            <p className="text-sm text-text-secondary mt-2">
              Ask questions about your documents. Upload files and get precise, cited answers powered by BGE + Milvus.
            </p>
          </div>
          <div className="grid grid-cols-2 gap-3 w-full mt-2">
            {[
              "Summarize this document",
              "What are the key findings?",
              "Compare these reports",
              "Extract action items",
            ].map((hint) => (
              <button
                key={hint}
                className="text-left p-3 rounded-xl bg-white border border-gray-100 shadow-soft text-xs text-text-secondary hover:border-primary-200 hover:text-primary-600 hover:shadow-card transition-all"
              >
                {hint}
              </button>
            ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 flex flex-col bg-surface min-h-0">
      <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
        {renderMessages(loadingHistory, currentMessages, handleSend)}
        <div ref={bottomRef} />
      </div>
      <InputBar onSend={handleSend} disabled={isStreaming} threadId={activeThreadId ?? undefined} />
    </div>
  );
}
