"use client";
import { useEffect, useState } from "react";
import { BarChart2, RefreshCw, Users } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { getUsersAnalytics } from "@/lib/api";
import { formatTokens, formatCost } from "@/lib/utils";
import type { UserAnalyticsEntry } from "@/types";

const ROLE_COLORS: Record<string, string> = {
  admin: "default",
  manager: "success",
  analyst: "warning",
};

function UserRow({ u }: Readonly<{ u: UserAnalyticsEntry }>) {
  return (
    <tr className="border-b border-gray-100 hover:bg-gray-50 transition-colors">
      <td className="px-4 py-3">
        <div>
          <p className="text-sm font-medium text-text-primary truncate max-w-[160px]">
            {u.full_name ?? u.email.split("@")[0]}
          </p>
          <p className="text-xs text-text-muted truncate max-w-[160px]">{u.email}</p>
        </div>
      </td>
      <td className="px-4 py-3">
        <Badge variant={ROLE_COLORS[u.role] as "default"} className="capitalize text-xs">
          {u.role}
        </Badge>
      </td>
      <td className="px-4 py-3 text-sm text-text-secondary text-right font-medium">
        {u.total_queries}
      </td>
      <td className="px-4 py-3 text-sm text-text-secondary text-right">
        {formatTokens(u.total_tokens)}
      </td>
      <td className="px-4 py-3 text-sm text-text-secondary text-right">
        {formatCost(u.total_cost)}
      </td>
      <td className="px-4 py-3 text-sm text-text-secondary text-right">
        {u.avg_latency_ms} ms
      </td>
    </tr>
  );
}

export default function UserAnalyticsPanel() {
  const [entries, setEntries] = useState<UserAnalyticsEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  const load = () => {
    setLoading(true);
    setError(false);
    getUsersAnalytics()
      .then(setEntries)
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle className="flex items-center gap-2">
            <BarChart2 className="w-4 h-4 text-primary-500" />
            User Usage Analytics
          </CardTitle>
          <button
            type="button"
            onClick={load}
            className="p-1.5 rounded-lg hover:bg-gray-100 text-text-muted hover:text-text-primary transition-colors"
            title="Refresh"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </CardHeader>
      <CardContent>
        {loading ? (
          <div className="space-y-3">
            {[1, 2, 3].map((i) => <Skeleton key={i} className="h-12 rounded-xl" />)}
          </div>
        ) : error ? (
          <p className="text-sm text-text-muted text-center py-6">
            Failed to load analytics. Try refreshing.
          </p>
        ) : entries.length === 0 ? (
          <div className="flex flex-col items-center py-8 gap-2 text-text-muted">
            <Users className="w-8 h-8 opacity-30" />
            <p className="text-sm">No usage data yet.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-gray-200">
                  <th className="px-4 py-2.5 text-left text-xs font-semibold text-text-muted uppercase tracking-wider">User</th>
                  <th className="px-4 py-2.5 text-left text-xs font-semibold text-text-muted uppercase tracking-wider">Role</th>
                  <th className="px-4 py-2.5 text-right text-xs font-semibold text-text-muted uppercase tracking-wider">Queries</th>
                  <th className="px-4 py-2.5 text-right text-xs font-semibold text-text-muted uppercase tracking-wider">Tokens</th>
                  <th className="px-4 py-2.5 text-right text-xs font-semibold text-text-muted uppercase tracking-wider">Cost</th>
                  <th className="px-4 py-2.5 text-right text-xs font-semibold text-text-muted uppercase tracking-wider">Avg Latency</th>
                </tr>
              </thead>
              <tbody>
                {entries.map((u) => <UserRow key={u.user_id} u={u} />)}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
