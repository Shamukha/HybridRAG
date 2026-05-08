"use client";
import { useEffect, useState } from "react";
import { FileText, Folder, Lock, X } from "lucide-react";
import { getMyAccess, type MyAccess } from "@/lib/api";

interface Props {
  readonly onClose: () => void;
}

export default function MyAccessModal({ onClose }: Props) {
  const [data, setData] = useState<MyAccess | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    getMyAccess().then(setData).finally(() => setLoading(false));
  }, []);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <button
        type="button"
        aria-label="Close"
        className="absolute inset-0 bg-black/30 backdrop-blur-sm w-full cursor-default"
        onClick={onClose}
      />
      <div className="relative bg-white rounded-2xl shadow-xl max-w-2xl w-full max-h-[80vh] overflow-y-auto p-6 m-4">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-bold flex items-center gap-2">
            <Folder className="w-5 h-5 text-primary-500" />
            My Accessible Files
          </h2>
          <button onClick={onClose} className="p-1 rounded hover:bg-gray-100">
            <X className="w-5 h-5" />
          </button>
        </div>

        {loading ? (
          <p className="text-sm text-text-muted">Loading…</p>
        ) : !data ? (
          <p className="text-sm text-text-muted">Failed to load.</p>
        ) : (
          <div className="space-y-5">
            <Section
              title={`Your own uploads (${data.own_documents.length})`}
              docs={data.own_documents}
              emptyMsg="You haven't uploaded any documents."
            />
            <Section
              title={`Shared with you via Teams (${data.team_documents.length})`}
              docs={data.team_documents}
              emptyMsg="No team documents yet."
              showRestrictedFlag
            />
          </div>
        )}
      </div>
    </div>
  );
}

function Section({
  title, docs, emptyMsg, showRestrictedFlag,
}: {
  readonly title: string;
  readonly docs: { document_id: number; filename: string; status: string; restricted: boolean }[];
  readonly emptyMsg: string;
  readonly showRestrictedFlag?: boolean;
}) {
  return (
    <div>
      <h3 className="text-xs font-semibold uppercase tracking-wider text-text-muted mb-2">
        {title}
      </h3>
      {docs.length === 0 ? (
        <p className="text-xs text-text-muted italic">{emptyMsg}</p>
      ) : (
        <ul className="space-y-1">
          {docs.map((d) => (
            <li
              key={d.document_id}
              className={`flex items-center gap-2 px-3 py-2 rounded-lg text-sm border ${
                d.restricted ? "bg-red-50 border-red-100" : "bg-gray-50 border-gray-100"
              }`}
            >
              <FileText className="w-4 h-4 text-text-muted shrink-0" />
              <span className="flex-1 truncate">{d.filename}</span>
              <span
                className={`text-[10px] px-1.5 py-0.5 rounded ${
                  d.status === "ready"
                    ? "bg-green-100 text-green-700"
                    : "bg-yellow-100 text-yellow-700"
                }`}
              >
                {d.status}
              </span>
              {showRestrictedFlag && d.restricted && (
                <span className="flex items-center gap-1 text-[10px] text-red-600 font-medium">
                  <Lock className="w-3 h-3" /> restricted
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
