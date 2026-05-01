"use client";
import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Components } from "react-markdown";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { FileText, Sparkles, Copy, Check } from "lucide-react";
import type { Citation, Message, MessageAttachment } from "@/types";
import { useAuthStore } from "@/store/auth";
import { fileIcon, formatBytes } from "@/lib/utils";

interface Props {
  readonly message: Message;
  readonly onSuggestionClick?: (text: string) => void;
}

// ── Copy helpers ──────────────────────────────────────────────────────────────

function useCopy(text: string) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  };
  return { copied, copy };
}

function CopyButton({ text, className = "" }: Readonly<{ text: string; className?: string }>) {
  const { copied, copy } = useCopy(text);
  return (
    <button
      type="button"
      onClick={copy}
      title={copied ? "Copied!" : "Copy"}
      className={`flex items-center gap-1 text-[11px] font-medium rounded-lg px-2.5 py-1 border transition-colors ${className}`}
    >
      {copied
        ? <><Check className="w-3 h-3" /><span>Copied!</span></>
        : <><Copy className="w-3 h-3" /><span>Copy</span></>}
    </button>
  );
}

// ── Code block with copy button ───────────────────────────────────────────────

function CodeBlock({ children, language }: Readonly<{ children: string; language?: string }>) {
  const { copied, copy } = useCopy(children);
  return (
    <div className="relative my-3 rounded-xl overflow-hidden">
      <div className="flex items-center justify-between bg-gray-800 px-4 py-1.5">
        <span className="text-[11px] text-gray-400 font-mono">{language ?? "code"}</span>
        <button
          type="button"
          onClick={copy}
          title={copied ? "Copied!" : "Copy code"}
          className="flex items-center gap-1 text-[11px] text-gray-400 hover:text-white transition-colors"
        >
          {copied
            ? <><Check className="w-3 h-3" /><span>Copied!</span></>
            : <><Copy className="w-3 h-3" /><span>Copy</span></>}
        </button>
      </div>
      <pre className="overflow-x-auto bg-gray-900 text-gray-100 px-4 py-3 text-xs leading-relaxed">
        <code>{children}</code>
      </pre>
    </div>
  );
}

// ── Markdown component overrides ──────────────────────────────────────────────

const assistantComponents: Components = {
  table: ({ children }) => (
    <div className="overflow-x-auto my-4 rounded-xl border border-gray-200 shadow-sm">
      <table className="min-w-full border-collapse text-sm">{children}</table>
    </div>
  ),
  thead: ({ children }) => (
    <thead className="bg-gray-50 border-b border-gray-200">{children}</thead>
  ),
  tbody: ({ children }) => <tbody className="divide-y divide-gray-100">{children}</tbody>,
  tr: ({ children }) => (
    <tr className="hover:bg-primary-50/40 transition-colors">{children}</tr>
  ),
  th: ({ children }) => (
    <th className="px-4 py-3 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider whitespace-nowrap">
      {children}
    </th>
  ),
  td: ({ children }) => (
    <td className="px-4 py-3 text-gray-700 whitespace-nowrap">{children}</td>
  ),
  h1: ({ children }) => (
    <h1 className="text-lg font-bold text-gray-900 mt-4 mb-2 flex items-center gap-1.5">{children}</h1>
  ),
  h2: ({ children }) => (
    <h2 className="text-base font-semibold text-gray-800 mt-4 mb-2 flex items-center gap-1.5">{children}</h2>
  ),
  h3: ({ children }) => (
    <h3 className="text-sm font-semibold text-gray-700 mt-3 mb-1.5">{children}</h3>
  ),
  hr: () => <hr className="my-3 border-gray-200" />,
  p: ({ children }) => <p className="my-1.5 leading-relaxed">{children}</p>,
  ul: ({ children }) => <ul className="my-2 space-y-1 list-none pl-0">{children}</ul>,
  ol: ({ children }) => <ol className="my-2 space-y-1 list-decimal pl-5">{children}</ol>,
  li: ({ children }) => (
    <li className="flex gap-2 leading-relaxed">
      <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-primary-400 shrink-0" />
      <span>{children}</span>
    </li>
  ),
  blockquote: ({ children }) => (
    <blockquote className="border-l-4 border-primary-300 bg-primary-50 pl-4 pr-3 py-2.5 my-3 rounded-r-lg text-gray-700 italic text-sm">
      {children}
    </blockquote>
  ),
  code: ({ children, className }) => {
    const language = className?.replace("language-", "");
    const isBlock = Boolean(className?.startsWith("language-"));
    const text = typeof children === "string" ? children : String(children ?? "");
    if (isBlock) {
      return <CodeBlock language={language}>{text}</CodeBlock>;
    }
    return (
      <code className="bg-gray-100 text-primary-700 px-1.5 py-0.5 rounded text-[0.82em] font-mono">
        {children}
      </code>
    );
  },
  strong: ({ children }) => <strong className="font-semibold text-gray-900">{children}</strong>,
};

const userComponents: Components = {
  table: ({ children }) => (
    <div className="overflow-x-auto my-3 rounded-xl border border-white/30">
      <table className="min-w-full border-collapse text-sm">{children}</table>
    </div>
  ),
  thead: ({ children }) => <thead className="bg-white/20">{children}</thead>,
  tbody: ({ children }) => <tbody className="divide-y divide-white/20">{children}</tbody>,
  tr: ({ children }) => <tr>{children}</tr>,
  th: ({ children }) => (
    <th className="px-4 py-2.5 text-left text-xs font-semibold text-white/80 uppercase tracking-wider">
      {children}
    </th>
  ),
  td: ({ children }) => <td className="px-4 py-2 text-white/90">{children}</td>,
  hr: () => <hr className="my-2 border-white/30" />,
  code: ({ children }) => (
    <code className="bg-white/20 text-white px-1.5 py-0.5 rounded text-[0.82em] font-mono">{children}</code>
  ),
};

// ── Sub-components ────────────────────────────────────────────────────────────

function TypingDots() {
  return (
    <div className="flex gap-1 py-1 px-1">
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="typing-dot w-2 h-2 rounded-full bg-primary-400"
          style={{ animationDelay: `${i * 0.16}s` }}
        />
      ))}
    </div>
  );
}

function CitationChip({ c }: Readonly<{ c: Citation }>) {
  return (
    <div className="flex items-center gap-1.5 bg-primary-50 border border-primary-100 rounded-lg px-2.5 py-1.5 shadow-sm text-xs text-primary-700 cursor-default max-w-[220px]">
      <FileText className="w-3.5 h-3.5 shrink-0 text-primary-400" />
      <span className="font-medium truncate">{c.filename}</span>
    </div>
  );
}

function SuggestionChip({ text, onClick }: Readonly<{ text: string; onClick: () => void }>) {
  return (
    <button
      onClick={onClick}
      className="text-left text-xs px-3 py-1.5 rounded-full border border-primary-200 bg-primary-50 text-primary-700 hover:bg-primary-100 hover:border-primary-300 transition-colors truncate max-w-[280px]"
    >
      {text}
    </button>
  );
}

function AttachmentChip({ a }: Readonly<{ a: MessageAttachment }>) {
  return (
    <div className="flex items-center gap-1.5 bg-white/20 rounded-lg px-2.5 py-1.5 text-xs">
      <span className="text-sm leading-none">{fileIcon(a.type, a.name)}</span>
      <div className="flex flex-col leading-tight">
        <span className="font-medium max-w-[140px] truncate">{a.name}</span>
        <span className="text-[10px] opacity-70">{formatBytes(a.size)}</span>
      </div>
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export default function MessageBubble({ message, onSuggestionClick }: Props) {
  const { user } = useAuthStore();
  const isUser = message.role === "user";

  const initials = user?.full_name
    ? user.full_name.split(" ").map((n) => n[0]).join("").slice(0, 2).toUpperCase()
    : user?.email?.slice(0, 2).toUpperCase() ?? "U";

  const uniqueCitations = message.citations
    ? message.citations.filter((c, i, arr) => arr.findIndex((x) => x.filename === c.filename) === i)
    : [];

  return (
    <div className={`flex gap-3 message-in ${isUser ? "flex-row-reverse" : "flex-row"}`}>
      {/* Avatar */}
      <div className="shrink-0 mt-0.5">
        {isUser ? (
          <Avatar className="w-8 h-8">
            <AvatarFallback className="text-xs">{initials}</AvatarFallback>
          </Avatar>
        ) : (
          <div className="w-8 h-8 rounded-xl bg-gradient-primary flex items-center justify-center shadow-card">
            <Sparkles className="w-4 h-4 text-white" />
          </div>
        )}
      </div>

      {/* Bubble + metadata */}
      <div className={`flex flex-col gap-1.5 max-w-[78%] min-w-0 ${isUser ? "items-end" : "items-start"}`}>
        {/* File attachments */}
        {isUser && message.attachments && message.attachments.length > 0 && (
          <div className="flex flex-wrap gap-1.5 mb-0.5">
            {message.attachments.map((a) => (
              <div key={a.name} className="bg-gradient-primary text-white rounded-xl rounded-tr-md shadow-card">
                <AttachmentChip a={a} />
              </div>
            ))}
          </div>
        )}

        {/* Message text */}
        <div
          className={
            isUser
              ? "bg-gradient-primary text-white rounded-2xl rounded-tr-md px-4 py-3 text-sm shadow-card w-full overflow-hidden"
              : "bg-white rounded-2xl rounded-tl-md px-4 py-3 text-sm text-text-primary shadow-card border border-gray-100 w-full overflow-hidden"
          }
        >
          {message.isStreaming && !message.content ? (
            <TypingDots />
          ) : (
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              components={isUser ? userComponents : assistantComponents}
              className="break-words"
            >
              {message.content}
            </ReactMarkdown>
          )}
        </div>

        {/* Sources section — always rendered for completed assistant messages */}
        {!isUser && !message.isStreaming && message.content && (
          <div className="flex flex-wrap items-center gap-1.5 mt-1 w-full">
            <span className="text-[10px] font-medium text-text-muted mr-0.5">Sources:</span>
            {uniqueCitations.length > 0
              ? uniqueCitations.map((c) => (
                  <CitationChip key={`${c.document_id}-${c.chunk_id}`} c={c} />
                ))
              : <span className="text-[10px] text-text-muted italic">No document source</span>}
          </div>
        )}

        {/* Follow-up suggestion bubbles */}
        {!isUser && message.suggestions && message.suggestions.length > 0 && (
          <div className="flex flex-wrap gap-1.5 mt-0.5">
            {message.suggestions.map((s) => (
              <SuggestionChip key={s} text={s} onClick={() => onSuggestionClick?.(s)} />
            ))}
          </div>
        )}

        {/* Footer: timestamp + copy button */}
        <div className={`flex items-center gap-2 px-1 ${isUser ? "flex-row-reverse" : "flex-row"}`}>
          <span className="text-[10px] text-text-muted">
            {new Date(message.createdAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
          </span>
          {!message.isStreaming && message.content && (
            <CopyButton
              text={message.content}
              className={
                isUser
                  ? "text-white/70 border-white/30 hover:text-white hover:bg-white/15"
                  : "text-gray-500 border-gray-200 bg-white hover:text-gray-700 hover:bg-gray-50"
              }
            />
          )}
        </div>
      </div>
    </div>
  );
}
