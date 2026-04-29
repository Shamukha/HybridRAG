"use client";
import { X, Loader2, CheckCircle2, AlertCircle } from "lucide-react";
import { useFilesStore } from "@/store/files";
import { fileIcon, formatBytes } from "@/lib/utils";

function StatusIcon({ status }: Readonly<{ status: string | undefined }>) {
  if (status === "uploading" || status === "processing") {
    return <Loader2 className="w-3 h-3 animate-spin text-primary-400" />;
  }
  if (status === "ready") {
    return <CheckCircle2 className="w-3 h-3 text-green-500" />;
  }
  if (status === "failed") {
    return <AlertCircle className="w-3 h-3 text-red-400" />;
  }
  return null;
}

function statusLabel(status: string | undefined): string {
  if (status === "uploading") return "uploading…";
  if (status === "processing") return "processing…";
  if (status === "ready") return "ready";
  if (status === "failed") return "failed";
  return "";
}

interface Props {
  readonly threadId: string;
}

export default function FileChips({ threadId }: Props) {
  const { getThreadFiles, removeFile } = useFilesStore();
  const files = getThreadFiles(threadId);

  if (files.length === 0) return null;

  return (
    <div className="flex flex-wrap gap-2 px-4 pt-3">
      {files.map((f) => (
        <div
          key={f.id}
          className="flex items-center gap-1.5 bg-primary-50 border border-primary-200 rounded-xl px-3 py-1.5 text-xs text-primary-700 group animate-fade-in"
        >
          <span className="text-base leading-none">{fileIcon(f.type, f.name)}</span>
          <div className="flex flex-col leading-tight">
            <span className="font-medium max-w-[120px] truncate">{f.name}</span>
            <span className="text-[10px] text-primary-400">
              {statusLabel(f.status) || formatBytes(f.size)}
            </span>
          </div>
          <StatusIcon status={f.status} />
          <button
            onClick={() => removeFile(threadId, f.id)}
            className="ml-1 p-0.5 rounded-full hover:bg-primary-200 transition-colors"
          >
            <X className="w-3 h-3" />
          </button>
        </div>
      ))}
    </div>
  );
}
