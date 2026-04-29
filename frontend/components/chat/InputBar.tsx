"use client";
import { useRef, useState, type KeyboardEvent } from "react";
import { Plus, Send } from "lucide-react";
import { useFilesStore } from "@/store/files";
import { cn } from "@/lib/utils";
import FileChips from "./FileChip";

interface Props {
  readonly onSend: (message: string) => void;
  readonly disabled?: boolean;
  readonly threadId?: string;
}

export default function InputBar({ onSend, disabled, threadId }: Props) {
  const [text, setText] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const { addFile } = useFilesStore();
  if (!threadId) return null;

  const handleSend = () => {
    const msg = text.trim();
    if (!msg || disabled) return;
    onSend(msg);
    setText("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  };

  const handleKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleInput = () => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    files.forEach(file => addFile(file, threadId));
    e.target.value = "";
  };

  return (
    <div className="bg-white/90 backdrop-blur border-t border-gray-100 shadow-[0_-4px_20px_rgba(0,0,0,0.04)]">
      <FileChips threadId={threadId} />

      <div className="px-4 py-4 flex items-end gap-3">
        {/* File upload button */}
        <button
          onClick={() => fileInputRef.current?.click()}
          className={cn(
            "shrink-0 w-10 h-10 rounded-xl flex items-center justify-center",
            "bg-primary-50 text-primary-600 border border-primary-100",
            "hover:bg-primary-100 hover:scale-105 active:scale-95",
            "transition-all duration-150 shadow-soft"
          )}
          title="Upload files"
        >
          <Plus className="w-5 h-5" />
        </button>

        <input
          ref={fileInputRef}
          type="file"
          multiple
          className="hidden"
          accept=".pdf,.doc,.docx,.ppt,.pptx,.jpg,.jpeg,.png,.gif,.webp,.csv,.txt,.xlsx,.xls"
          onChange={handleFileChange}
        />

        {/* Textarea */}
        <div className="flex-1 relative">
          <textarea
            ref={textareaRef}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={handleKey}
            onInput={handleInput}
            placeholder="Ask anything…"
            rows={1}
            disabled={disabled}
            className={cn(
              "w-full resize-none rounded-2xl border border-gray-200 bg-surface-card2 px-4 py-3 text-sm text-text-primary",
              "placeholder:text-text-muted",
              "focus:outline-none focus:ring-2 focus:ring-primary-400 focus:border-transparent",
              "transition-all duration-200 shadow-soft",
              "min-h-[44px] max-h-[180px]",
              disabled && "opacity-60 cursor-not-allowed"
            )}
          />
        </div>

        {/* Send button */}
        <button
          onClick={handleSend}
          disabled={!text.trim() || disabled}
          className={cn(
            "shrink-0 w-10 h-10 rounded-xl flex items-center justify-center",
            "bg-gradient-primary text-white shadow-card",
            "hover:shadow-glow hover:scale-105 active:scale-95",
            "transition-all duration-150",
            (!text.trim() || disabled) && "opacity-50 cursor-not-allowed hover:scale-100 hover:shadow-card"
          )}
          title="Send (Enter)"
        >
          <Send className="w-4 h-4" />
        </button>
      </div>

      <p className="text-center text-[10px] text-text-muted pb-2">
        Enter to send · Shift+Enter for new line
      </p>
    </div>
  );
}
