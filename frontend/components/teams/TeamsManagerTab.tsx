"use client";
import { useEffect, useRef, useState } from "react";
import { Plus, Trash2, Upload, UserPlus, Users, Lock, Unlock, FileText } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  addTeamMember,
  addTeamRestriction,
  createTeam,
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

export default function TeamsManagerTab() {
  const [teams, setTeams] = useState<Team[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<TeamDetail | null>(null);
  const [restrictions, setRestrictions] = useState<RestrictionEntry[]>([]);
  const [loading, setLoading] = useState(true);

  const refreshList = () => {
    listTeams().then(setTeams).catch(() => {}).finally(() => setLoading(false));
  };

  const refreshDetail = (id: string) => {
    Promise.all([getTeam(id), getTeamRestrictions(id)])
      .then(([d, r]) => { setDetail(d); setRestrictions(r); })
      .catch(() => { setDetail(null); setRestrictions([]); });
  };

  useEffect(() => { refreshList(); }, []);
  useEffect(() => {
    if (selectedId) refreshDetail(selectedId);
    else setDetail(null);
  }, [selectedId]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <div className="lg:col-span-1 space-y-3">
        <CreateTeamCard onCreated={(t) => { refreshList(); setSelectedId(t.id); }} />
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Users className="w-4 h-4 text-primary-500" />
              Your Teams ({teams.length})
            </CardTitle>
          </CardHeader>
          <CardContent>
            {loading ? (
              <p className="text-xs text-text-muted">Loading…</p>
            ) : teams.length === 0 ? (
              <p className="text-xs text-text-muted">No teams yet. Create one above.</p>
            ) : (
              <ul className="space-y-1">
                {teams.map((t) => (
                  <li key={t.id}>
                    <button
                      onClick={() => setSelectedId(t.id)}
                      className={`w-full text-left px-3 py-2 rounded-lg text-sm transition-colors ${
                        selectedId === t.id
                          ? "bg-primary-50 text-primary-700 font-medium"
                          : "hover:bg-gray-50 text-text-secondary"
                      }`}
                    >
                      <div className="font-medium">{t.name}</div>
                      <div className="text-[10px] text-text-muted">
                        {t.member_count} members · {t.document_count} docs
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="lg:col-span-2">
        {detail ? (
          <TeamDetailPanel
            detail={detail}
            restrictions={restrictions}
            onChanged={() => { refreshDetail(detail.id); refreshList(); }}
          />
        ) : (
          <Card>
            <CardContent className="py-12 text-center text-text-muted text-sm">
              Select a team on the left to manage members, documents, and restrictions.
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}

// ── Create team card ──────────────────────────────────────────────────────────

function CreateTeamCard({ onCreated }: { readonly onCreated: (t: Team) => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    if (!name.trim()) return;
    setBusy(true);
    try {
      const t = await createTeam(name.trim(), description.trim() || undefined);
      setName(""); setDescription("");
      onCreated(t);
    } finally { setBusy(false); }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Plus className="w-4 h-4 text-primary-500" />
          New Team
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        <Input placeholder="Team name" value={name} onChange={(e) => setName(e.target.value)} />
        <Input
          placeholder="Description (optional)"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
        <Button onClick={submit} disabled={busy || !name.trim()} className="w-full" size="md">
          {busy ? "Creating…" : "Create Team"}
        </Button>
      </CardContent>
    </Card>
  );
}

// ── Team detail panel ─────────────────────────────────────────────────────────

function docStatusClass(status: string): string {
  if (status === "ready") return "bg-green-100 text-green-700";
  if (status === "failed") return "bg-red-100 text-red-700";
  return "bg-yellow-100 text-yellow-700";
}

function TeamDetailPanel({
  detail, restrictions, onChanged,
}: {
  readonly detail: TeamDetail;
  readonly restrictions: RestrictionEntry[];
  readonly onChanged: () => void;
}) {
  const [memberEmail, setMemberEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const addMember = async () => {
    if (!memberEmail.trim()) return;
    setBusy(true);
    try {
      await addTeamMember(detail.id, memberEmail.trim());
      setMemberEmail("");
      onChanged();
    } catch (e) {
      alert(`Failed: ${(e as Error).message}`);
    } finally { setBusy(false); }
  };

  const dropMember = async (userId: number) => {
    if (!confirm("Remove this member?")) return;
    await removeTeamMember(detail.id, userId);
    onChanged();
  };

  const upload = async (file: File) => {
    setBusy(true);
    try {
      await uploadTeamDocument(detail.id, file);
      onChanged();
    } finally { setBusy(false); }
  };

  const dropDoc = async (docId: number) => {
    if (!confirm("Remove this document from the team?")) return;
    await removeTeamDocument(detail.id, docId);
    onChanged();
  };

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>{detail.name}</CardTitle>
          {detail.description && (
            <p className="text-xs text-text-muted mt-1">{detail.description}</p>
          )}
        </CardHeader>
      </Card>

      {/* Members */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <UserPlus className="w-4 h-4 text-primary-500" />
            Members ({detail.members.length})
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
            <p className="text-xs text-text-muted">No members yet.</p>
          ) : (
            <ul className="space-y-1">
              {detail.members.map((m) => (
                <li key={m.user_id} className="flex items-center justify-between px-2 py-1.5 rounded-lg hover:bg-gray-50">
                  <div className="text-xs">
                    <div className="font-medium text-text-primary">{m.full_name ?? m.email}</div>
                    {m.full_name && <div className="text-text-muted">{m.email}</div>}
                  </div>
                  <button
                    onClick={() => dropMember(m.user_id)}
                    className="p-1 rounded hover:text-red-500"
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
            Documents ({detail.documents.length})
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div>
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
              {busy ? "Uploading…" : "Upload document to team"}
            </Button>
          </div>
          {detail.documents.length === 0 ? (
            <p className="text-xs text-text-muted">No documents yet.</p>
          ) : (
            <ul className="space-y-1">
              {detail.documents.map((d) => (
                <li key={d.document_id} className="flex items-center justify-between px-2 py-1.5 rounded-lg hover:bg-gray-50">
                  <div className="flex items-center gap-2 text-xs min-w-0">
                    <FileText className="w-3.5 h-3.5 text-text-muted shrink-0" />
                    <span className="truncate">{d.filename}</span>
                    <span className={`text-[10px] px-1.5 py-0.5 rounded ${docStatusClass(d.status)}`}>
                      {d.status}
                    </span>
                  </div>
                  <button
                    onClick={() => dropDoc(d.document_id)}
                    className="p-1 rounded hover:text-red-500"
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

      {/* Restrictions matrix */}
      {detail.members.length > 0 && detail.documents.length > 0 && (
        <RestrictionsMatrix detail={detail} serverRestrictions={restrictions} onChanged={onChanged} />
      )}
    </div>
  );
}

// ── Restrictions matrix: per-(member × doc) toggle ───────────────────────────

function buildRestrictionMap(entries: RestrictionEntry[]): Record<string, boolean> {
  const m: Record<string, boolean> = {};
  for (const e of entries) m[`${e.user_id}:${e.document_id}`] = true;
  return m;
}

function LockIcon({ locked }: { readonly locked: boolean }) {
  return locked ? <Lock className="w-3 h-3" /> : <Unlock className="w-3 h-3" />;
}

function RestrictionsMatrix({
  detail, serverRestrictions, onChanged,
}: {
  readonly detail: TeamDetail;
  readonly serverRestrictions: RestrictionEntry[];
  readonly onChanged: () => void;
}) {
  const [local, setLocal] = useState<Record<string, boolean>>(() =>
    buildRestrictionMap(serverRestrictions)
  );

  useEffect(() => {
    setLocal(buildRestrictionMap(serverRestrictions));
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
          Per-User Document Restrictions
        </CardTitle>
        <p className="text-xs text-text-muted mt-1">
          Click a cell to block (
          <Lock className="inline w-3 h-3 text-red-500 mx-0.5" />
          lock) or allow (
          <Unlock className="inline w-3 h-3 text-green-500 mx-0.5" />
          unlock) a member from retrieving a document. Only ready documents are shown.
        </p>
      </CardHeader>
      <CardContent>
        {readyDocs.length === 0 ? (
          <p className="text-xs text-text-muted italic">No ready documents yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="text-xs w-full">
              <thead>
                <tr className="text-left text-text-muted border-b border-gray-100">
                  <th className="py-2 pr-4">Member</th>
                  {readyDocs.map((d) => (
                    <th key={d.document_id} className="py-2 px-2 text-center font-medium" title={d.filename}>
                      {d.filename.length > 14 ? `${d.filename.slice(0, 12)}…` : d.filename}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {detail.members.map((m) => (
                  <tr key={m.user_id} className="border-b border-gray-50">
                    <td className="py-2 pr-4">
                      <div className="font-medium">{m.full_name ?? m.email}</div>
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
                            title={locked ? "Unlock (allow retrieval)" : "Lock (block retrieval)"}
                          >
                            <LockIcon locked={locked} />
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
