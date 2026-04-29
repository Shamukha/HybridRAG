import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatBytes(bytes: number): string {
  if (bytes === 0) return "0 B";
  const k = 1024;
  const sizes = ["B", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return `${parseFloat((bytes / Math.pow(k, i)).toFixed(1))} ${sizes[i]}`;
}

export function formatTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

export function formatCost(usd: number): string {
  return `$${usd.toFixed(4)}`;
}

export function truncate(str: string, len: number): string {
  return str.length > len ? str.slice(0, len) + "…" : str;
}

export function fileIcon(mime: string, name: string): string {
  if (mime.includes("pdf") || name.endsWith(".pdf")) return "📄";
  if (mime.includes("image")) return "🖼️";
  if (mime.includes("csv") || name.endsWith(".csv")) return "📊";
  if (name.match(/\.docx?$/)) return "📝";
  if (name.match(/\.pptx?$/)) return "📑";
  if (name.match(/\.txt$/)) return "📃";
  return "📎";
}

export function groupThreadsByDate(threads: { id: string; title: string; updated_at: string }[]) {
  const now = new Date();
  const today = now.toDateString();
  const yesterday = new Date(now.getTime() - 86400_000).toDateString();

  const groups: Record<string, typeof threads> = {
    Today: [],
    Yesterday: [],
    Previous: [],
  };

  for (const t of threads) {
    const d = new Date(t.updated_at).toDateString();
    if (d === today) groups.Today.push(t);
    else if (d === yesterday) groups.Yesterday.push(t);
    else groups.Previous.push(t);
  }

  return groups;
}
