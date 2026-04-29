"use client";
import { Zap, DollarSign, MessageSquare, TrendingUp, Timer } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { formatTokens, formatCost } from "@/lib/utils";
import type { AnalyticsData } from "@/types";

interface StatCardProps {
  icon: React.ReactNode;
  label: string;
  value: string;
  sub?: string;
  color: string;
  bgColor: string;
}

function StatCard({ icon, label, value, sub, color, bgColor }: StatCardProps) {
  return (
    <Card className="hover:shadow-card-hover transition-all duration-200">
      <CardContent className="pt-5">
        <div className="flex items-start justify-between">
          <div>
            <p className="text-xs font-medium text-text-muted uppercase tracking-wide">{label}</p>
            <p className={`text-2xl font-bold mt-1 ${color}`}>{value}</p>
            {sub && <p className="text-xs text-text-muted mt-0.5">{sub}</p>}
          </div>
          <div className={`w-10 h-10 rounded-xl flex items-center justify-center ${bgColor}`}>
            {icon}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

export default function AnalyticsCards({ data }: { data: AnalyticsData }) {
  return (
    <div className="grid grid-cols-2 gap-4">
      <StatCard
        icon={<Zap className="w-5 h-5 text-primary-600" />}
        label="Total Tokens"
        value={formatTokens(data.total_tokens)}
        sub="Lifetime usage"
        color="gradient-text"
        bgColor="bg-primary-50"
      />
      <StatCard
        icon={<DollarSign className="w-5 h-5 text-accent-green" />}
        label="Total Cost"
        value={formatCost(data.total_cost)}
        sub="Estimated spend"
        color="text-accent-green"
        bgColor="bg-green-50"
      />
      <StatCard
        icon={<MessageSquare className="w-5 h-5 text-accent-teal" />}
        label="Total Queries"
        value={String(data.total_queries)}
        sub="All time"
        color="text-accent-teal"
        bgColor="bg-teal-50"
      />
      <StatCard
        icon={<TrendingUp className="w-5 h-5 text-accent-yellow" />}
        label="Avg Tokens / Query"
        value={formatTokens(data.avg_tokens_per_request)}
        sub="Per request"
        color="text-yellow-600"
        bgColor="bg-yellow-50"
      />
      <StatCard
        icon={<Timer className="w-5 h-5 text-purple-500" />}
        label="Avg Latency"
        value={`${data.avg_latency_ms ?? 0} ms`}
        sub="Per request"
        color="text-purple-600"
        bgColor="bg-purple-50"
      />
    </div>
  );
}
