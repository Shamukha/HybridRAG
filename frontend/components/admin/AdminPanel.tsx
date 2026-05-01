"use client";
import { useEffect, useState } from "react";
import { BarChart2, Activity, Search, Shield, Users, X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import UserTable from "./UserTable";
import AssignRole from "./AssignRole";
import UserAnalyticsPanel from "./UserAnalyticsPanel";
import UserActivityPanel from "./UserActivityPanel";
import { getAdminUsers } from "@/lib/api";
import type { AdminUser } from "@/types";

type Tab = "users" | "analytics" | "activity";

interface Props {
  readonly onClose: () => void;
}

export default function AdminPanel({ onClose }: Props) {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [tab, setTab] = useState<Tab>("users");

  const fetchUsers = () => {
    setLoading(true);
    getAdminUsers()
      .then(setUsers)
      .catch(() => setUsers([]))
      .finally(() => setLoading(false));
  };

  useEffect(() => { fetchUsers(); }, []);

  const filtered = users.filter(
    (u) =>
      u.email.toLowerCase().includes(search.toLowerCase()) ||
      (u.full_name ?? "").toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="fixed inset-0 z-50 flex">
      <button
        type="button"
        aria-label="Close admin panel"
        className="absolute inset-0 bg-black/20 backdrop-blur-sm w-full cursor-default"
        onClick={onClose}
      />

      <div className="absolute inset-4 md:inset-8 bg-surface rounded-3xl shadow-[0_20px_80px_rgba(0,0,0,0.15)] overflow-y-auto animate-fade-in">
        {/* Header */}
        <div className="sticky top-0 bg-white/95 backdrop-blur border-b border-gray-100 px-8 py-5 flex items-center justify-between rounded-t-3xl z-10">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-gradient-primary flex items-center justify-center shadow-card">
              <Shield className="w-5 h-5 text-white" />
            </div>
            <div>
              <h2 className="font-bold text-text-primary">Admin Panel</h2>
              <p className="text-xs text-text-muted">RBAC · User Management</p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            {/* Tab switcher */}
            <div className="flex bg-gray-100 rounded-xl p-1 gap-1">
              <button
                type="button"
                onClick={() => setTab("users")}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                  tab === "users"
                    ? "bg-white text-text-primary shadow-sm"
                    : "text-text-muted hover:text-text-primary"
                }`}
              >
                <Users className="w-3.5 h-3.5" />
                Users
              </button>
              <button
                type="button"
                onClick={() => setTab("analytics")}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                  tab === "analytics"
                    ? "bg-white text-text-primary shadow-sm"
                    : "text-text-muted hover:text-text-primary"
                }`}
              >
                <BarChart2 className="w-3.5 h-3.5" />
                Analytics
              </button>
              <button
                type="button"
                onClick={() => setTab("activity")}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                  tab === "activity"
                    ? "bg-white text-text-primary shadow-sm"
                    : "text-text-muted hover:text-text-primary"
                }`}
              >
                <Activity className="w-3.5 h-3.5" />
                Activity
              </button>
            </div>
            <button
              onClick={onClose}
              className="p-2 rounded-xl hover:bg-gray-100 text-text-muted hover:text-text-primary transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {tab === "analytics" && (
          <div className="p-8">
            <UserAnalyticsPanel />
          </div>
        )}
        {tab === "activity" && (
          <div className="p-8">
            <UserActivityPanel users={users} />
          </div>
        )}
        {tab === "users" && (
          <div className="p-8 grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Users table */}
            <div className="lg:col-span-2 space-y-4">
              <Card>
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <CardTitle className="flex items-center gap-2">
                      <Users className="w-4 h-4 text-primary-500" />
                      Users ({filtered.length})
                    </CardTitle>
                    <div className="w-56">
                      <Input
                        placeholder="Search users…"
                        value={search}
                        onChange={(e) => setSearch(e.target.value)}
                        leftIcon={<Search className="w-4 h-4" />}
                      />
                    </div>
                  </div>
                </CardHeader>
                <CardContent>
                  {loading ? (
                    <div className="space-y-3">
                      {[1, 2, 3, 4].map((i) => (
                        <Skeleton key={i} className="h-12 rounded-xl" />
                      ))}
                    </div>
                  ) : (
                    <UserTable users={filtered} onUsersChange={setUsers} />
                  )}
                </CardContent>
              </Card>
            </div>

            {/* Sidebar actions */}
            <div className="space-y-4">
              <AssignRole onRefresh={fetchUsers} />
              <Card>
                <CardHeader>
                  <CardTitle>Role Distribution</CardTitle>
                </CardHeader>
                <CardContent className="space-y-2">
                  {(["admin", "manager", "analyst"] as const).map((role) => {
                    const count = users.filter((u) => u.role === role).length;
                    const pct = users.length ? (count / users.length) * 100 : 0;
                    return (
                      <div key={role}>
                        <div className="flex items-center justify-between text-xs mb-1">
                          <span className="capitalize text-text-secondary">{role}</span>
                          <span className="font-medium text-text-primary">{count}</span>
                        </div>
                        <div className="h-1.5 bg-gray-100 rounded-full overflow-hidden">
                          <div
                            className="h-full bg-gradient-primary rounded-full transition-all duration-500"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </CardContent>
              </Card>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
