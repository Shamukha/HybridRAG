"use client";
import { useState } from "react";
import { Trash2, Loader2 } from "lucide-react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { updateUserRole, deactivateUser } from "@/lib/api";
import type { AdminUser, Role } from "@/types";

const ROLES: Role[] = ["admin", "manager", "analyst"];

const ROLE_VARIANT: Record<string, "default" | "success" | "warning" | "destructive" | "secondary" | "outline"> = {
  admin: "default",
  manager: "success",
  analyst: "warning",
};

interface Props {
  readonly users: AdminUser[];
  readonly onUsersChange: (users: AdminUser[]) => void;
}

export default function UserTable({ users, onUsersChange }: Props) {
  const [saving, setSaving] = useState<number | null>(null);
  const [deleting, setDeleting] = useState<number | null>(null);

  const handleRoleChange = async (userId: number, role: string) => {
    setSaving(userId);
    try {
      const updated = await updateUserRole(userId, role);
      onUsersChange(users.map((u) => (u.id === userId ? { ...u, role: updated.role } : u)));
    } finally {
      setSaving(null);
    }
  };

  const handleDelete = async (userId: number) => {
    if (!confirm("Remove this user?")) return;
    setDeleting(userId);
    try {
      await deactivateUser(userId);
      onUsersChange(users.filter((u) => u.id !== userId));
    } finally {
      setDeleting(null);
    }
  };

  return (
    <div className="overflow-x-auto">
      <table className="w-full">
        <thead>
          <tr className="border-b border-gray-100">
            {["User", "Role", "Status", "Actions"].map((h) => (
              <th
                key={h}
                className="text-left text-xs font-semibold text-text-muted uppercase tracking-wide py-3 px-4 first:pl-0"
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-50">
          {users.map((u) => {
            const initials = (u.full_name ?? u.email)
              .split(" ")
              .map((n) => n[0])
              .join("")
              .slice(0, 2)
              .toUpperCase();

            return (
              <tr key={u.id} className="hover:bg-gray-50/50 transition-colors group">
                {/* User */}
                <td className="py-3 px-4 pl-0">
                  <div className="flex items-center gap-3">
                    <Avatar className="w-8 h-8">
                      <AvatarFallback className="text-xs">{initials}</AvatarFallback>
                    </Avatar>
                    <div>
                      <p className="text-sm font-medium text-text-primary">
                        {u.full_name ?? "—"}
                      </p>
                      <p className="text-xs text-text-muted">{u.email}</p>
                    </div>
                  </div>
                </td>

                {/* Role */}
                <td className="py-3 px-4">
                  <div className="flex items-center gap-2">
                    <Select
                      value={u.role}
                      onValueChange={(v) => handleRoleChange(u.id, v)}
                    >
                      <SelectTrigger className="h-8 w-32 text-xs">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {ROLES.map((r) => (
                          <SelectItem key={r} value={r} className="text-xs capitalize">
                            {r}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    {saving === u.id && (
                      <Loader2 className="w-3 h-3 text-primary-500 animate-spin" />
                    )}
                    {saving !== u.id && (
                      <Badge variant={ROLE_VARIANT[u.role]} className="text-[10px]">
                        {u.role}
                      </Badge>
                    )}
                  </div>
                </td>

                {/* Status */}
                <td className="py-3 px-4">
                  <span
                    className={`inline-flex items-center gap-1 text-xs font-medium ${
                      u.is_active ? "text-accent-green" : "text-text-muted"
                    }`}
                  >
                    <span
                      className={`w-1.5 h-1.5 rounded-full ${
                        u.is_active ? "bg-accent-green" : "bg-gray-300"
                      }`}
                    />
                    {u.is_active ? "Active" : "Inactive"}
                  </span>
                </td>

                {/* Actions */}
                <td className="py-3 px-4">
                  <Button
                    variant="ghost"
                    size="icon"
                    className="opacity-0 group-hover:opacity-100 hover:bg-red-50 hover:text-accent-red transition-all"
                    onClick={() => handleDelete(u.id)}
                    disabled={deleting === u.id}
                  >
                    {deleting === u.id ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <Trash2 className="w-4 h-4" />
                    )}
                  </Button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>

      {users.length === 0 && (
        <div className="text-center py-8 text-text-muted text-sm">No users found</div>
      )}
    </div>
  );
}
