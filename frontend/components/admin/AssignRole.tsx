"use client";
import { useState } from "react";
import { UserPlus, Loader2 } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { assignUserRole } from "@/lib/api";
import type { Role } from "@/types";

const ROLES: Role[] = ["admin", "manager", "analyst"];

interface Props {
  readonly onRefresh: () => void;
}

export default function AssignRole({ onRefresh }: Props) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("analyst");
  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState("");
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim()) return;
    setLoading(true);
    setError("");
    setSuccess("");
    try {
      await assignUserRole(email.trim(), role);
      onRefresh();
      setSuccess(`Role "${role}" assigned to ${email.trim()}`);
      setEmail("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to assign role.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <UserPlus className="w-4 h-4 text-primary-500" />
          Assign Role
        </CardTitle>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-3">
          <div>
            <label htmlFor="assign-email" className="text-xs font-medium text-text-secondary block mb-1.5">
              Gmail / Email address
            </label>
            <Input
              id="assign-email"
              type="email"
              placeholder="user@company.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>

          <div>
            <label htmlFor="assign-role" className="text-xs font-medium text-text-secondary block mb-1.5">
              Role
            </label>
            <Select value={role} onValueChange={(v) => setRole(v as Role)}>
              <SelectTrigger id="assign-role">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {ROLES.map((r) => (
                  <SelectItem key={r} value={r} className="capitalize">
                    {r}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {success && (
            <p className="text-xs text-accent-green bg-green-50 rounded-xl px-3 py-2">{success}</p>
          )}
          {error && (
            <p className="text-xs text-accent-red bg-red-50 rounded-xl px-3 py-2">{error}</p>
          )}

          <Button type="submit" className="w-full" disabled={loading}>
            {loading ? (
              <><Loader2 className="w-4 h-4 animate-spin" /> Assigning…</>
            ) : (
              <><UserPlus className="w-4 h-4" /> Assign Role</>
            )}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
