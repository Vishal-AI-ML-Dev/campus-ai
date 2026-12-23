"use client"

// Route: /dashboard/placement-recruitment  (CA-07 Placement & Recruitment Management)
// Shown only in builds with NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED=true; the
// backend serves /recruitment only when PLACEMENT_RECRUITMENT_ENABLED is on for
// the institute (PLACEMENT_RECRUITMENT_TENANT_IDS, plus Placement Hub v2). The
// tabs follow the role the server reports; every route re-checks it.

import { Suspense, type ReactElement } from "react"
import { usePathname, useRouter, useSearchParams } from "next/navigation"
import { useCurrentUser } from "@/lib/auth"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { ALL_TABS, pickTab, tabsFor, type Access, type TabId } from "@/components/placement-recruitment/recruitmentCore"
import { useRecruitmentAccess } from "@/components/placement-recruitment/useRecruitmentAccess"
import CompaniesPanel, { RecruitersPanel } from "@/components/placement-recruitment/CompaniesPanel"
import DrivesPanel from "@/components/placement-recruitment/DrivesPanel"
import { OffersPanel, PlacementsPanel } from "@/components/placement-recruitment/OutcomesPanels"
import { AccessPanel, OverviewPanel, ReportsPanel } from "@/components/placement-recruitment/InsightPanels"
import { JourneyPanel, RecruiterPanel } from "@/components/placement-recruitment/PortalPanels"

const PANELS: Record<TabId, (access: Access) => ReactElement> = {
	overview: () => <OverviewPanel />,
	companies: () => <CompaniesPanel />,
	recruiters: () => <RecruitersPanel />,
	drives: () => <DrivesPanel />,
	offers: () => <OffersPanel />,
	placements: (a) => <PlacementsPanel access={a} />,
	reports: (a) => <ReportsPanel access={a} />,
	access: (a) => <AccessPanel access={a} />,
	journey: () => <JourneyPanel />,
	recruiter: () => <RecruiterPanel />,
}

export default function PlacementRecruitmentPage() {
	const { user, loading } = useCurrentUser()
	const state = useRecruitmentAccess(user?.role)
	if (state.state === "off") {
		return <EmptyState pageTitle title="Placements & Recruitment is not enabled" description="This build does not include the placement and recruitment module." />
	}
	if (loading || !user || state.state === "loading") return <LoadingState />
	if (state.state === "disabled") {
		return <EmptyState pageTitle title="Placements & Recruitment is switched off for your institute" description="Your institute has not enabled it yet. The existing placement pages keep working." />
	}
	if (state.state === "error")
		return (
			<div className="space-y-4">
				<h1 className="text-2xl font-bold">Placements &amp; Recruitment</h1>
				<ErrorState message={state.message} requestId={state.requestId} />
			</div>
		)
	const allowed = tabsFor(state.access)
	if (allowed.length === 0) {
		return <EmptyState pageTitle title="No placement access" description="Your account has no placement role here. Ask the placement office for department access (HOD) or an admin for principal oversight access." />
	}
	return (
		<Suspense fallback={<LoadingState />}>
			<Hub access={state.access} allowed={allowed} />
		</Suspense>
	)
}

function Hub({ access, allowed }: { access: Access; allowed: TabId[] }) {
	const params = useSearchParams()
	const router = useRouter()
	const pathname = usePathname()
	const tab = pickTab(params.get("tab"), allowed) ?? allowed[0]
	const tabs = ALL_TABS.filter((t) => allowed.includes(t.id))
	return (
		<div className="mx-auto max-w-6xl">
			<h1 className="text-2xl font-bold">Placements &amp; Recruitment</h1>
			<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
				{access.is_student
					? "Your interviews, offers and placement in one place."
					: access.is_recruiter
						? "Your company's interview rounds and accepted offers."
						: access.can_manage
							? "Companies, recruiters, drives, interviews, offers and placement records."
							: access.is_principal
								? "Read-only institute placement summaries (individual packages are not shown)."
								: "Read-only placement summaries for your departments (individual packages are not shown)."}
			</p>
			{tabs.length > 1 ? (
				<nav className="mt-6 -mx-4 overflow-x-auto px-4" aria-label="Placement sections">
					<div className="flex gap-2 pb-2" role="tablist">
						{tabs.map((t) => (
							<button
								key={t.id}
								type="button"
								role="tab"
								aria-selected={tab === t.id}
								onClick={() => router.replace(`${pathname}?tab=${t.id}`, { scroll: false })}
								className={`whitespace-nowrap rounded-full px-3 py-1.5 text-sm transition ${
									tab === t.id ? "bg-indigo-500 text-white" : "border border-slate-200 hover:bg-slate-100 dark:border-white/10 dark:hover:bg-white/10"
								}`}
							>
								{t.label}
							</button>
						))}
					</div>
				</nav>
			) : null}
			<div className="mt-4" role="tabpanel" aria-label={tabs.find((t) => t.id === tab)?.label}>
				{PANELS[tab](access)}
			</div>
		</div>
	)
}
