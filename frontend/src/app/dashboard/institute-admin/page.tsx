"use client"

// Route: /dashboard/institute-admin  (CA-04 Institute Control Center)
// Admin-only. Shown only in builds with NEXT_PUBLIC_INSTITUTE_ADMIN_ENABLED=true;
// the backend serves /institute-admin only with INSTITUTE_ADMIN_ENABLED on.

import { useState, type ReactElement } from "react"
import { useCurrentUser } from "@/lib/auth"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, TABS, instituteAdminEnabled, type TabId } from "@/components/institute-admin/instituteAdminCore"
import type { InstituteProfile } from "@/components/institute-admin/instituteAdminApi"
import OverviewPanel from "@/components/institute-admin/OverviewPanel"
import UsersPanel from "@/components/institute-admin/UsersPanel"
import ProfilePanel from "@/components/institute-admin/ProfilePanel"
import CalendarPanel from "@/components/institute-admin/CalendarPanel"
import StructurePanel from "@/components/institute-admin/StructurePanel"
import SubjectsPanel from "@/components/institute-admin/SubjectsPanel"
import FacultyPanel from "@/components/institute-admin/FacultyPanel"
import StudentsPanel from "@/components/institute-admin/StudentsPanel"
import ExportsPanel from "@/components/institute-admin/ExportsPanel"

const ENABLED = instituteAdminEnabled()

const PANELS: Record<TabId, () => ReactElement | null> = {
	overview: OverviewPanel,
	users: UsersPanel,
	profile: ProfilePanel,
	calendar: CalendarPanel,
	structure: StructurePanel,
	subjects: SubjectsPanel,
	faculty: FacultyPanel,
	students: StudentsPanel,
	exports: ExportsPanel,
}

export default function InstituteAdminPage() {
	const { user, loading } = useCurrentUser()
	if (!ENABLED) {
		return <EmptyState pageTitle title="Institute administration is not enabled" description="This build does not include the Institute Control Center." />
	}
	if (loading || !user) return <LoadingState />
	if (user.role !== "admin") {
		return <EmptyState pageTitle title="Administrators only" description="The Institute Control Center is available to institute administrators." />
	}
	return <ControlCenter />
}

function ControlCenter() {
	// One probe tells us whether the server has the feature on (404 when off).
	const probe = useApiResource<InstituteProfile>(`${API}/profile`)
	const [tab, setTab] = useState<TabId>("overview")
	const Panel = PANELS[tab]

	return (
		<div className="mx-auto max-w-6xl">
			<h1 className="text-2xl font-bold">Institute Control Center</h1>
			<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
				{probe.data ? probe.data.name : "Your institute"}: users, academic structure, faculty, promotion, reports and exports.
			</p>
			{probe.error ? (
				<div className="mt-6">
					{probe.error === "Not Found" ? (
						<EmptyState title="Institute administration is switched off" description="Ask the platform operator to enable INSTITUTE_ADMIN_ENABLED on the server." />
					) : (
						<ErrorState message={probe.error} requestId={probe.requestId} onRetry={probe.reload} />
					)}
				</div>
			) : probe.loading && !probe.data ? (
				<div className="mt-6"><LoadingState /></div>
			) : (
				<>
					<nav className="mt-6 -mx-4 overflow-x-auto px-4" aria-label="Control center sections">
						<div className="flex gap-2 pb-2" role="tablist">
							{TABS.map((t) => (
								<button
									key={t.id}
									type="button"
									role="tab"
									aria-selected={tab === t.id}
									onClick={() => setTab(t.id)}
									className={`whitespace-nowrap rounded-full px-3 py-1.5 text-sm transition ${
										tab === t.id
											? "bg-indigo-500 text-white"
											: "border border-slate-200 hover:bg-slate-100 dark:border-white/10 dark:hover:bg-white/10"
									}`}
								>
									{t.label}
								</button>
							))}
						</div>
					</nav>
					<div className="mt-4" role="tabpanel">
						<Panel />
					</div>
				</>
			)}
		</div>
	)
}
