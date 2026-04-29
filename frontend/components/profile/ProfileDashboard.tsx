"use client";
import { useEffect, useState } from "react";
import { X, User, Mail, Shield, Sparkles } from "lucide-react";
import { useAuthStore } from "@/store/auth";
import { getMyAnalytics } from "@/lib/api";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import AnalyticsCards from "./AnalyticsCards";
import UsageCharts from "./UsageChart";
import type { AnalyticsData } from "@/types";

interface AnalyticsSectionProps {
  readonly loading: boolean;
  readonly error: boolean;
  readonly analytics: AnalyticsData | null;
}

function AnalyticsSection({ loading, error, analytics }: AnalyticsSectionProps) {
  if (loading) {
    return (
      <div className="grid grid-cols-2 gap-4">
        {[1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-24 rounded-2xl" />)}
      </div>
    );
  }
  if (error) {
    return (
      <p className="text-sm text-text-muted text-center py-6">
        Could not load analytics. Try again later.
      </p>
    );
  }
  if (!analytics) return null;
  return (
    <>
      <AnalyticsCards data={analytics} />
      <div className="mt-5">
        <UsageCharts daily={analytics.daily_usage} monthly={analytics.monthly_usage} />
      </div>
    </>
  );
}

const ROLE_COLORS: Record<string, string> = {
  admin: "default",
  manager: "success",
  analyst: "warning",
};

interface Props {
  readonly onClose: () => void;
}

export default function ProfileDashboard({ onClose }: Props) {
  const { user } = useAuthStore();
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    getMyAnalytics()
      .then(setAnalytics)
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, []);

  const initials = user?.full_name
    ? user.full_name.split(" ").map((n) => n[0]).join("").slice(0, 2).toUpperCase()
    : user?.email?.slice(0, 2).toUpperCase() ?? "U";

  return (
    <div className="fixed inset-0 z-50 flex">
      {/* Backdrop */}
      <button
        type="button"
        aria-label="Close profile panel"
        className="absolute inset-0 bg-black/20 backdrop-blur-sm w-full cursor-default"
        onClick={onClose}
      />

      {/* Panel */}
      <div className="absolute right-0 top-0 h-full w-full max-w-md bg-surface shadow-[−4px_0_40px_rgba(0,0,0,0.1)] overflow-y-auto animate-slide-up">
        {/* Header */}
        <div className="bg-gradient-primary px-6 py-8 relative">
          <button
            onClick={onClose}
            className="absolute top-4 right-4 p-1.5 rounded-xl bg-white/20 text-white hover:bg-white/30 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>

          <div className="flex items-center gap-4">
            <Avatar className="w-16 h-16 ring-4 ring-white/30">
              <AvatarFallback className="text-xl bg-white/20 text-white">{initials}</AvatarFallback>
            </Avatar>
            <div>
              <h2 className="text-white font-bold text-lg">{user?.full_name ?? "User"}</h2>
              <p className="text-white/70 text-sm">{user?.email}</p>
              <Badge
                variant={ROLE_COLORS[user?.role ?? "analyst"] as "default"}
                className="mt-1.5 bg-white/20 text-white border-white/30"
              >
                <Shield className="w-3 h-3 mr-1" />
                {user?.role}
              </Badge>
            </div>
          </div>
        </div>

        <div className="p-5 space-y-6">
          {/* User info */}
          <div className="bg-white rounded-2xl p-5 shadow-card space-y-3">
            <h3 className="text-sm font-semibold text-text-primary flex items-center gap-2">
              <User className="w-4 h-4 text-primary-500" />
              Account Details
            </h3>
            <div className="space-y-2">
              <div className="flex items-center gap-3 text-sm">
                <Mail className="w-4 h-4 text-text-muted shrink-0" />
                <span className="text-text-secondary">{user?.email}</span>
              </div>
              <div className="flex items-center gap-3 text-sm">
                <Shield className="w-4 h-4 text-text-muted shrink-0" />
                <span className="text-text-secondary capitalize">{user?.role} access</span>
              </div>
              <div className="flex items-center gap-3 text-sm">
                <Sparkles className="w-4 h-4 text-text-muted shrink-0" />
                <span className="text-text-secondary">
                  {user?.is_active ? "Active account" : "Inactive"}
                </span>
              </div>
            </div>
          </div>

          {/* Analytics */}
          <div>
            <h3 className="text-sm font-semibold text-text-primary mb-3">My Usage Analytics</h3>
            <AnalyticsSection loading={loading} error={error} analytics={analytics} />
          </div>
        </div>
      </div>
    </div>
  );
}
