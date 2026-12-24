"use client";

// Route: /dashboard/placement-analytics
// TPO + admin: program-wide placement funnel, rate, per-drive + company stats.
import { useCurrentUser } from "@/lib/auth";
import PlacementAnalyticsPanel from "@/components/placement-analytics/PlacementAnalyticsPanel";

const ICON = "\u{1F4C8}";

export default function PlacementAnalyticsPage() {
  const { user: me } = useCurrentUser();

  const isStaff = me?.role === "tpo" || me?.role === "admin";

  return (
    <div className="mx-auto max-w-5xl p-6">
      <h1 className="mb-1 text-2xl font-bold text-gray-900 dark:text-slate-100">
        {ICON} Placement Analytics
      </h1>
      <p className="mb-6 text-sm text-gray-500 dark:text-slate-400">
        Recruitment funnel, placement rate, and per-drive + company outcomes.
      </p>
      {!me ? (
        <p className="text-sm text-gray-500 dark:text-slate-400">Loading...</p>
      ) : isStaff ? (
        <PlacementAnalyticsPanel />
      ) : (
        <p className="text-sm text-gray-500 dark:text-slate-400">
          Placement analytics is available to TPO and admin only.
        </p>
      )}
    </div>
  );
}
