"use client"

// Route: /dashboard/classroom  (CA-05 Teaching & Classroom Management)
// Teachers (and institute admins). Shown only in builds with
// NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED=true; the backend serves /classroom only
// when TEACHING_CLASSROOM_ENABLED is on for the institute
// (TEACHING_CLASSROOM_TENANT_IDS). Every number and permission comes from the
// server, which restricts a teacher to their assigned sections and subjects.

import { useState, type ReactElement } from "react"
import { useCurrentUser } from "@/lib/auth"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, TABS, classroomEnabled, type TabId } from "@/components/classroom/classroomCore"
import type { ClassInfo } from "@/components/classroom/classroomApi"
import WorkspacePanel from "@/components/classroom/WorkspacePanel"
import AttendancePanel from "@/components/classroom/AttendancePanel"
import AssignmentsPanel from "@/components/classroom/AssignmentsPanel"
import ResultsPanel from "@/components/classroom/ResultsPanel"
import AnnouncementsPanel from "@/components/classroom/AnnouncementsPanel"
import ReportsPanel from "@/components/classroom/ReportsPanel"

const ENABLED = classroomEnabled()

const PANELS: Record<TabId, () => ReactElement | null> = {
	today: WorkspacePanel,
	attendance: AttendancePanel,
	assignments: AssignmentsPanel,
	results: ResultsPanel,
	announcements: AnnouncementsPanel,
	reports: ReportsPanel,
}

export default function ClassroomPage() {
	const { user, loading } = useCurrentUser()
	if (!ENABLED) {
		return <EmptyState pageTitle title="Classroom is not enabled" description="This build does not include the teacher classroom workspace." />
	}
	if (loading || !user) return <LoadingState />
	if (user.role !== "teacher" && user.role !== "admin") {
		return <EmptyState pageTitle title="Teachers only" description="The classroom workspace is available to teachers and institute administrators." />
	}
	return <Classroom />
}

function Classroom() {
	// One probe tells us whether the server has the feature on (404 when off).
	const probe = useApiResource<ClassInfo[]>(`${API}/classes`)
	const [tab, setTab] = useState<TabId>("today")
	const Panel = PANELS[tab]
	return (
		<div className="mx-auto max-w-6xl">
			<h1 className="text-2xl font-bold">Classroom</h1>
			<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
				Your assigned classes: attendance, assignments and grading, results, announcements and reports.
			</p>
			{probe.error ? (
				<div className="mt-6">
					{probe.error === "Not Found" ? (
						<EmptyState title="Classroom is switched off for your institute" description="Ask the platform operator to enable it (TEACHING_CLASSROOM_ENABLED and the institute list)." />
					) : (
						<ErrorState message={probe.error} requestId={probe.requestId} onRetry={probe.reload} />
					)}
				</div>
			) : probe.loading && !probe.data ? (
				<div className="mt-6">
					<LoadingState />
				</div>
			) : (
				<>
					<nav className="mt-6 -mx-4 overflow-x-auto px-4" aria-label="Classroom sections">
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
