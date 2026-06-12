"use client";
import { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  FileText,
  Lock,
  Plus,
  Trash2,
  Unlock,
  Upload,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useChatStore } from "@/store/chat";
import {
  addTeamMember,
  addTeamRestriction,
  createTeam,
  deleteTeam,
  getTeam,
  getTeamRestrictions,
  listTeams,
  removeTeamDocument,
  removeTeamMember,
  removeTeamRestriction,
  uploadTeamDocument,
  type RestrictionEntry,
  type Team,
  type TeamDetail,
} from "@/lib/api";

interface Props {
  readonly onClose: () => void;
}

export default function ManagerPanel({ onClose }: Props) {
  const { setTeams: setSidebarTeams, addTeam: addSidebarTeam, removeTeam: removeSidebarTeam } = useChatStore();
  const [teams, setTeams] = useState<Team[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<TeamDetail | null>(null);
  const [restrictions, setRestrictions] = useState<RestrictionEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);

  const refreshList = () => {
    listTeams()
      .then((ts) => { setTeams(ts); setSidebarTeams(ts); })
      .catch(() => {})
      .finally(() => setLoading(false));
  };

  const refreshDetail = async (id: string) => {
    setDetailLoading(true);
    try {
      const [d, r] = await Promise.all([getTeam(id), getTeamRestrictions(id)]);
      setDetail(d);
      setRestrictions(r);
    } catch {
      setDetail(null);
      setRestrictions([]);
    } finally {
      setDetailLoading(false);
    }
  };

  useEffect(() => { refreshList(); }, []);
  useEffect(() => {
    if (selectedId) refreshDetail(selectedId);
    else { setDetail(null); setRestrictions([]); }
  }, [selectedId]);

  const handleCreated = (t: Team) => {
    addSidebarTeam(t);
    refreshList();
    setSelectedId(t.id);
  };

  const handleDelete = async (t: Team) => {
    if (!confirm(`Delete team "${t.name}"? This will remove all members, documents and threads.`)) return;
    try {
      await deleteTeam(t.id);
      removeSidebarTeam(t.id);
      setTeams((prev) => prev.filter((x) => x.id !== t.id));
      if (selectedId === t.id) setSelectedId(null);
    } catch (e) {
      alert(`Failed to delete team: ${(e as Error).message}`);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex">
      <button
        type="button"
        aria-label="Close manager panel"
        className="absolute inset-0 bg-black/20 backdrop-blur-sm w-full cursor-default"
        onClick={onClose}
      />

      <div className="absolute inset-4 md:inset-8 bg-surface rounded-3xl shadow-[0_20px_80px_rgba(0,0,0,0.15)] overflow-y-auto animate-fade-in">
        {/* Header */}
        <div className="sticky top-0 bg-white/95 backdrop-blur border-b border-gray-100 px-8 py-5 flex items-center justify-between rounded-t-3xl z-10">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500 to-purple-600 flex items-center justify-center shadow-card">
              <Users className="w-5 h-5 text-white" />
            </div>
            <div>
              <h2 className="font-bold text-text-primary">Manager Panel</h2>
              <p className="text-xs text-text-muted">Teams · Members · Documents · Restrictions</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-2 rounded-xl hover:bg-gray-100 text-text-muted hover:text-text-primary transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-8 grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Left: create + list */}
          <div className="space-y-4">
            <CreateTeamCard onCreated={handleCreated} />
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Users className="w-4 h-4 text-primary-500" />
                  My Teams ({teams.length})
                </CardTitle>
              </CardHeader>
              <CardContent>
                {loading ? (
                  <div className="space-y-2">
                    {[1, 2, 3].map((i) => <Skeleton key={i} className="h-10 rounded-lg" />)}
                  </div>
                ) : teams.length === 0 ? (
                  <p className="text-xs text-text-muted">No teams yet. Create one above.</p>
                ) : (
                  <ul className="space-y-1">
                    {teams.map((t) => (
                      <li key={t.id} className="group flex items-center gap-1">
                        <button
                          onClick={() => setSelectedId(t.id)}
                          className={`flex-1 text-left px-3 py-2.5 rounded-xl text-sm transition-colors ${
                            selectedId === t.id
                              ? "bg-primary-50 text-primary-700 font-medium border border-primary-100"
                              : "hover:bg-gray-50 text-text-secondary"
                          }`}
                        >
                          <div className="font-medium">{t.name}</div>
                          <div className="text-[10px] text-text-muted mt-0.5">
                            {t.member_count} members · {t.document_count} docs
                          </div>
                        </button>
                        <button
                          onClick={() => handleDelete(t)}
                          title="Delete team"
                          className="opacity-0 group-hover:opacity-100 p-1.5 rounded-lg hover:bg-red-50 hover:text-red-500 text-text-muted transition-all shrink-0"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Right: detail */}
          <div className="lg:col-span-2">
            {detailLoading ? (
              <Card>
                <CardContent className="py-8 space-y-3">
                  {[1, 2, 3].map((i) => <Skeleton key={i} className="h-16 rounded-xl" />)}
                </CardContent>
              </Card>
            ) : detail ? (
              <TeamDetailPanel
                detail={detail}
                restrictions={restrictions}
                onChanged={() => refreshDetail(detail.id)}
              />
            ) : (
              <Card>
                <CardContent className="py-16 text-center text-text-muted text-sm">
                  <Users className="w-10 h-10 mx-auto mb-3 opacity-30" />
                  Select a team on the left to manage members, documents and access restrictions.
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

// ── Create team ───────────────────────────────────────────────────────────────

function CreateTeamCard({ onCreated }: { readonly onCreated: (t: Team) => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(true);

  const submit = async () => {
    if (!name.trim()) return;
    setBusy(true);
    try {
      const t = await createTeam(name.trim(), description.trim() || undefined);
      setName("");
      setDescription("");
      onCreated(t);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader className="pb-2">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="flex items-center gap-2 w-full text-left"
        >
          <Plus className="w-4 h-4 text-primary-500" />
          <CardTitle className="flex-1">New Team</CardTitle>
          {open ? <ChevronDown className="w-4 h-4 text-text-muted" /> : <ChevronRight className="w-4 h-4 text-text-muted" />}
        </button>
      </CardHeader>
      {open && (
        <CardContent className="space-y-2 pt-0">
          <Input
            placeholder="Team name *"
            value={name}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") submit(); }}
          />
          <Input
            placeholder="Description (optional)"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <Button onClick={submit} disabled={busy || !name.trim()} className="w-full" size="md">
            {busy ? "Creating…" : "Create Team"}
          </Button>
        </CardContent>
      )}
    </Card>
  );
}

// ── Team detail: members + docs + restrictions ────────────────────────────────

function TeamDetailPanel({
  detail,
  restrictions,
  onChanged,
}: {
  readonly detail: TeamDetail;
  readonly restrictions: RestrictionEntry[];
  readonly onChanged: () => void;
}) {
  const [memberEmail, setMemberEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploadProgress, setUploadProgress] = useState<string | null>(null);

  const addMember = async () => {
    if (!memberEmail.trim()) return;
    setBusy(true);
    try {
      await addTeamMember(detail.id, memberEmail.trim());
      setMemberEmail("");
      onChanged();
    } catch (e) {
      alert(`Failed to add member: ${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  const dropMember = async (userId: number) => {
    if (!confirm("Remove this member from the team?")) return;
    await removeTeamMember(detail.id, userId);
    onChanged();
  };

  const upload = async (file: File) => {
    setBusy(true);
    setUploadProgress(`Uploading ${file.name}…`);
    try {
      await uploadTeamDocument(detail.id, file);
      onChanged();
    } finally {
      setBusy(false);
      setUploadProgress(null);
    }
  };

  const dropDoc = async (docId: number) => {
    if (!confirm("Remove this document from the team? This cannot be undone.")) return;
    await removeTeamDocument(detail.id, docId);
    onChanged();
  };

  return (
    <div className="space-y-5">
      {/* Team header */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-lg">
            <Users className="w-5 h-5 text-indigo-500" />
            {detail.name}
          </CardTitle>
          {detail.description && (
            <p className="text-sm text-text-muted mt-1">{detail.description}</p>
          )}
          <div className="flex gap-4 text-xs text-text-muted mt-2">
            <span>{detail.member_count} member{detail.member_count !== 1 ? "s" : ""}</span>
            <span>{detail.document_count} document{detail.document_count !== 1 ? "s" : ""}</span>
          </div>
        </CardHeader>
      </Card>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {/* Members */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <UserPlus className="w-4 h-4 text-primary-500" />
              Members
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex gap-2">
              <Input
                type="email"
                placeholder="user@example.com"
                value={memberEmail}
                onChange={(e) => setMemberEmail(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") addMember(); }}
              />
              <Button onClick={addMember} disabled={busy || !memberEmail.trim()} size="md">
                Add
              </Button>
            </div>
            {detail.members.length === 0 ? (
              <p className="text-xs text-text-muted italic">No members yet.</p>
            ) : (
              <ul className="space-y-1 max-h-60 overflow-y-auto">
                {detail.members.map((m) => (
                  <li
                    key={m.user_id}
                    className="flex items-center justify-between px-3 py-2 rounded-lg hover:bg-gray-50 group"
                  >
                    <div className="text-xs min-w-0">
                      <div className="font-medium text-text-primary truncate">
                        {m.full_name ?? m.email}
                      </div>
                      {m.full_name && (
                        <div className="text-text-muted truncate">{m.email}</div>
                      )}
                    </div>
                    <button
                      onClick={() => dropMember(m.user_id)}
                      className="opacity-0 group-hover:opacity-100 p-1 rounded hover:text-red-500 transition-all shrink-0 ml-2"
                      title="Remove member"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        {/* Documents */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <FileText className="w-4 h-4 text-primary-500" />
              Documents
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <input
              ref={fileRef}
              type="file"
              hidden
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) upload(f);
                e.target.value = "";
              }}
            />
            <Button
              onClick={() => fileRef.current?.click()}
              disabled={busy}
              variant="outline"
              size="md"
              className="w-full gap-2"
            >
              <Upload className="w-4 h-4" />
              {uploadProgress ?? "Upload document"}
            </Button>
            {detail.documents.length === 0 ? (
              <p className="text-xs text-text-muted italic">No documents yet.</p>
            ) : (
              <ul className="space-y-1 max-h-60 overflow-y-auto">
                {detail.documents.map((d) => (
                  <li
                    key={d.document_id}
                    className="flex items-center justify-between px-3 py-2 rounded-lg hover:bg-gray-50 group"
                  >
                    <div className="flex items-center gap-2 text-xs min-w-0">
                      <FileText className="w-3.5 h-3.5 text-text-muted shrink-0" />
                      <span className="truncate max-w-[140px]" title={d.filename}>{d.filename}</span>
                      <DocStatusBadge status={d.status} />
                    </div>
                    <button
                      onClick={() => dropDoc(d.document_id)}
                      className="opacity-0 group-hover:opacity-100 p-1 rounded hover:text-red-500 transition-all shrink-0 ml-2"
                      title="Remove document"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Restrictions matrix */}
      {detail.members.length > 0 && detail.documents.length > 0 && (
        <RestrictionsMatrix
          detail={detail}
          serverRestrictions={restrictions}
          onChanged={onChanged}
        />
      )}
    </div>
  );
}

function DocStatusBadge({ status }: { readonly status: string }) {
  const cls =
    status === "ready"
      ? "bg-green-100 text-green-700"
      : status === "failed"
      ? "bg-red-100 text-red-700"
      : "bg-amber-100 text-amber-700";
  return (
    <span className={`text-[10px] px-1.5 py-0.5 rounded font-medium ${cls}`}>{status}</span>
  );
}

// ── Restrictions matrix ───────────────────────────────────────────────────────

function RestrictionsMatrix({
  detail,
  serverRestrictions,
  onChanged,
}: {
  readonly detail: TeamDetail;
  readonly serverRestrictions: RestrictionEntry[];
  readonly onChanged: () => void;
}) {
  // Build initial state from server data
  const buildMap = (entries: RestrictionEntry[]) => {
    const m: Record<string, boolean> = {};
    for (const e of entries) m[`${e.user_id}:${e.document_id}`] = true;
    return m;
  };

  const [local, setLocal] = useState<Record<string, boolean>>(() =>
    buildMap(serverRestrictions)
  );

  // Sync when server data changes
  useEffect(() => {
    setLocal(buildMap(serverRestrictions));
  }, [serverRestrictions]);

  const toggle = async (uid: number, did: number) => {
    const k = `${uid}:${did}`;
    const wasRestricted = !!local[k];
    setLocal((m) => ({ ...m, [k]: !wasRestricted }));
    try {
      if (wasRestricted) await removeTeamRestriction(detail.id, uid, did);
      else await addTeamRestriction(detail.id, uid, did);
      onChanged();
    } catch (e) {
      setLocal((m) => ({ ...m, [k]: wasRestricted }));
      alert(`Failed: ${(e as Error).message}`);
    }
  };

  const readyDocs = detail.documents.filter((d) => d.status === "ready");

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Lock className="w-4 h-4 text-primary-500" />
          Access Restrictions
        </CardTitle>
        <p className="text-xs text-text-muted mt-1">
          <span className="inline-flex items-center gap-1 text-red-600 font-medium">
            <Lock className="w-3 h-3" /> Locked
          </span>{" "}
          — member cannot query that document.{" "}
          <span className="inline-flex items-center gap-1 text-green-600 font-medium">
            <Unlock className="w-3 h-3" /> Unlocked
          </span>{" "}
          — member has full access. Click a cell to toggle.
          {readyDocs.length < detail.documents.length && (
            <span className="block mt-1 text-amber-600">
              Only ready documents are shown below (others are still processing).
            </span>
          )}
        </p>
      </CardHeader>
      <CardContent>
        {readyDocs.length === 0 ? (
          <p className="text-xs text-text-muted italic">
            No ready documents yet — upload and wait for ingestion to complete.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="text-xs w-full border-collapse">
              <thead>
                <tr className="border-b border-gray-100">
                  <th className="text-left py-2 pr-4 text-text-muted font-semibold">Member</th>
                  {readyDocs.map((d) => (
                    <th
                      key={d.document_id}
                      className="py-2 px-2 text-center font-medium text-text-muted max-w-[80px]"
                      title={d.filename}
                    >
                      <span className="block truncate max-w-[80px]">
                        {d.filename.length > 12 ? d.filename.slice(0, 11) + "…" : d.filename}
                      </span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {detail.members.map((m) => (
                  <tr key={m.user_id} className="border-b border-gray-50 hover:bg-gray-50/50">
                    <td className="py-2 pr-4">
                      <div className="font-medium text-text-primary">{m.full_name ?? m.email}</div>
                      {m.full_name && <div className="text-text-muted text-[10px]">{m.email}</div>}
                    </td>
                    {readyDocs.map((d) => {
                      const locked = !!local[`${m.user_id}:${d.document_id}`];
                      return (
                        <td key={d.document_id} className="py-2 px-2 text-center">
                          <button
                            onClick={() => toggle(m.user_id, d.document_id)}
                            className={`p-1.5 rounded-lg transition-colors ${
                              locked
                                ? "bg-red-50 text-red-600 hover:bg-red-100"
                                : "bg-green-50 text-green-600 hover:bg-green-100"
                            }`}
                            title={locked ? "Unlock — allow retrieval" : "Lock — block retrieval"}
                          >
                            {locked ? <Lock className="w-3.5 h-3.5" /> : <Unlock className="w-3.5 h-3.5" />}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
