"use client";
import { useEffect, useRef, useState } from "react";
import {
  X,
  RefreshCw,
  Save,
  FolderOpen,
  Sparkles,
  FileText,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { getProjectSummary, regenerateProjectSummary, updateProject } from "@/lib/api";
import { useChatStore } from "@/store/chat";
import type { Project } from "@/types";

interface ProjectPanelProps {
  readonly project: Project;
  readonly onClose: () => void;
}

export default function ProjectPanel({ project, onClose }: ProjectPanelProps) {
  const { updateProject: updateStore } = useChatStore();

  const [summary, setSummary] = useState<string | null>(project.summary ?? null);
  const [summaryLoading, setSummaryLoading] = useState(!project.summary);
  const [regenerating, setRegenerating] = useState(false);

  const [instructions, setInstructions] = useState(project.instructions ?? "");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Load summary if not already present
  useEffect(() => {
    if (!project.summary) {
      getProjectSummary(project.id)
        .then((r) => setSummary(r.summary))
        .catch(() => setSummary(null))
        .finally(() => setSummaryLoading(false));
    } else {
      setSummaryLoading(false);
    }
  }, [project.id, project.summary]);

  const handleRegenerate = async () => {
    setRegenerating(true);
    try {
      const r = await regenerateProjectSummary(project.id);
      setSummary(r.summary);
      updateStore(project.id, { summary: r.summary });
    } finally {
      setRegenerating(false);
    }
  };

  const handleSaveInstructions = async () => {
    setSaving(true);
    try {
      const updated = await updateProject(project.id, undefined, undefined, instructions);
      updateStore(project.id, { instructions: updated.instructions });
      setSaved(true);
      if (saveTimer.current) clearTimeout(saveTimer.current);
      saveTimer.current = setTimeout(() => setSaved(false), 2000);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col h-full w-80 border-l border-gray-100 bg-white/98 shadow-soft animate-slide-in-right overflow-y-auto">
      {/* Header */}
      <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100 sticky top-0 bg-white/98 backdrop-blur z-10">
        <div className="flex items-center gap-2">
          <FolderOpen className="w-4 h-4 text-amber-500" />
          <h2 className="font-semibold text-sm text-text-primary truncate max-w-[180px]">
            {project.name}
          </h2>
        </div>
        <button
          onClick={onClose}
          className="p-1.5 rounded-lg hover:bg-gray-100 text-text-muted hover:text-text-primary transition-colors"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="flex-1 px-5 py-4 space-y-6">
        {/* Project Summary */}
        <section>
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-1.5">
              <Sparkles className="w-3.5 h-3.5 text-primary-500" />
              <span className="text-xs font-semibold text-text-primary uppercase tracking-wide">
                Project Summary
              </span>
            </div>
            <button
              onClick={handleRegenerate}
              disabled={regenerating}
              title="Regenerate summary"
              className="flex items-center gap-1 text-[10px] text-text-muted hover:text-primary-600 transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3 h-3 ${regenerating ? "animate-spin" : ""}`} />
              Regenerate
            </button>
          </div>

          <div className="rounded-xl bg-primary-50 border border-primary-100 p-3 min-h-[80px]">
            {summaryLoading ? (
              <div className="space-y-2">
                <Skeleton className="h-3 w-full" />
                <Skeleton className="h-3 w-5/6" />
                <Skeleton className="h-3 w-4/6" />
              </div>
            ) : summary ? (
              <p className="text-xs text-text-secondary leading-relaxed">{summary}</p>
            ) : (
              <p className="text-xs text-text-muted italic">
                No summary yet — start chatting in this project, then click Regenerate.
              </p>
            )}
          </div>
        </section>

        {/* Custom Instructions */}
        <section>
          <div className="flex items-center gap-1.5 mb-2">
            <FileText className="w-3.5 h-3.5 text-primary-500" />
            <span className="text-xs font-semibold text-text-primary uppercase tracking-wide">
              Custom AI Instructions
            </span>
          </div>
          <p className="text-[11px] text-text-muted mb-2 leading-relaxed">
            These instructions are injected into every chat in this project. Use them to set
            tone, focus, language, or domain context for the AI.
          </p>
          <textarea
            value={instructions}
            onChange={(e) => setInstructions(e.target.value)}
            placeholder="e.g. Always respond in formal English. Focus on financial metrics. Assume the audience is a C-level executive."
            rows={6}
            className="w-full rounded-xl border border-gray-200 bg-gray-50 px-3 py-2.5 text-xs text-text-primary placeholder:text-text-muted resize-none focus:outline-none focus:ring-2 focus:ring-primary-200 focus:border-primary-300 transition-all"
          />
          <div className="flex items-center justify-between mt-2">
            <span className={`text-[10px] transition-colors ${saved ? "text-green-500" : "text-transparent"}`}>
              Saved!
            </span>
            <Button
              size="sm"
              onClick={handleSaveInstructions}
              disabled={saving}
              className="gap-1.5 rounded-lg text-xs h-7 px-3"
            >
              <Save className="w-3 h-3" />
              {saving ? "Saving…" : "Save"}
            </Button>
          </div>
        </section>

        {project.description && (
          <section>
            <span className="text-xs font-semibold text-text-primary uppercase tracking-wide block mb-2">
              Description
            </span>
            <p className="text-xs text-text-secondary leading-relaxed">{project.description}</p>
          </section>
        )}
      </div>
    </div>
  );
}
