"use client"

// Route: /dashboard/student  (CA-06 Student Experience & Lifecycle)
// Students only. Shown only in builds with NEXT_PUBLIC_STUDENT_EXPERIENCE_ENABLED
// =true; the backend serves /student only when STUDENT_EXPERIENCE_ENABLED is on
// for the institute (STUDENT_EXPERIENCE_TENANT_IDS). Every record shown is the
// signed-in student's own, as returned by the server.

import { Suspense, type ReactElement } from "react"
import { usePathname, useRouter, useSearchParams } from "next/navigation"
import { useCurrentUser } from "@/lib/auth"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, TABS, isTabId, studentExperienceEnabled, type TabId } from "@/components/student/studentCore"
import HomePanel from "@/components/student/HomePanel"
import ProfilePanel from "@/components/student/ProfilePanel"
import { AcademicsPanel, AttendancePanel } from "@/components/student/AcademicsPanel"
import { AssignmentsPanel, GradesPanel } from "@/components/student/AssignmentsPanel"
import { LeavePanel, MaterialsPanel, NotificationsPanel } from "@/components/student/CommsPanels"
import PortfolioPanel from "@/components/student/PortfolioPanel"
import { ExportPanel, PlacementPanel } from "@/components/student/CareerPanels"

const ENABLED = studentExperienceEnabled()

const PANELS: Record<TabId, () => ReactElement | null> = {
	home: () => <HomePanel />,
	profile: ProfilePanel,
	academics: AcademicsPanel,
	attendance: AttendancePanel,
	assignments: AssignmentsPanel,
	grades: GradesPanel,
	materials: MaterialsPanel,
	notifications: NotificationsPanel,
	leave: LeavePanel,
	portfolio: PortfolioPanel,
	placement: PlacementPanel,
	export: ExportPanel,
}

export default function StudentHubPage() {
	const { user, loading } = useCurrentUser()
	if (!ENABLED) {
		return <EmptyState pageTitle title="My Student Hub is not enabled" description="This build does not include the student hub." />
	}
	if (loading || !user) return <LoadingState />
	if (user.role !== "student") {
		return <EmptyState pageTitle title="Students only" description="My Student Hub is available to student accounts." />
	}
	return (
		<Suspense fallback={<LoadingState />}>
			<StudentHub />
		</Suspense>
	)
}

function StudentHub() {
	const params = useSearchParams()
	const router = useRouter()
	const pathname = usePathname()
	const requested = params.get("tab")
	const tab: TabId = isTabId(requested) ? requested : "home"
	// One probe tells us whether the server has the feature on (404 when off).
	const probe = useApiResource<unknown>(`${API}/assignments/summary`)
	const Panel = PANELS[tab]
	return (
		<div className="mx-auto max-w-6xl">
			<h1 className="text-2xl font-bold">My Student Hub</h1>
			<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
				Your classes, work, results, portfolio and placement in one place.
			</p>
			{probe.error ? (
				<div className="mt-6">
					{probe.error === "Not Found" ? (
						<EmptyState title="My Student Hub is switched off for your institute" description="Your institute has not enabled it yet. The individual pages in the menu keep working." />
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
					<nav className="mt-6 -mx-4 overflow-x-auto px-4" aria-label="Student hub sections">
						<div className="flex gap-2 pb-2" role="tablist">
							{TABS.map((t) => (
								<button
									key={t.id}
									type="button"
									role="tab"
									aria-selected={tab === t.id}
									onClick={() => router.replace(`${pathname}?tab=${t.id}`, { scroll: false })}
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
					<div className="mt-4" role="tabpanel" aria-label={TABS.find((t) => t.id === tab)?.label}>
						<Panel />
					</div>
				</>
			)}
		</div>
	)
}
