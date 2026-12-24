"use client"

// Route: /dashboard/oversight  (CA-10 Analytics, Communication & Platform Optimization)
// Shown only in builds with NEXT_PUBLIC_ANALYTICS_COMMUNICATION_ENABLED=true; the
// backend serves /oversight only when ANALYTICS_COMMUNICATION_ENABLED is on for
// the institute (ANALYTICS_COMMUNICATION_TENANT_IDS). Tabs follow the access the
// server reports (admin / principal / HOD); every route re-checks it.

import { Suspense, type ReactElement } from "react"
import { usePathname, useRouter, useSearchParams } from "next/navigation"
import { useCurrentUser } from "@/lib/auth"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { ALL_TABS, pickTab, roleLabel, tabsFor, type Access, type TabId } from "@/components/oversight/oversightCore"
import { useOversightAccess } from "@/components/oversight/useOversightAccess"
import { DepartmentsPanel, InstitutePanel } from "@/components/oversight/DashboardPanels"
import ReportsPanel from "@/components/oversight/ReportsPanel"
import AuditPanel from "@/components/oversight/AuditPanel"
import AccessPanel from "@/components/oversight/AccessPanel"

export default function OversightPage() {
	const { user, loading } = useCurrentUser()
	const state = useOversightAccess(user?.role)
	if (state.state === "off") {
		return <EmptyState pageTitle title="Oversight & Reports is not enabled" description="This build does not include the oversight and reports module." />
	}
	if (loading || !user || state.state === "loading") return <LoadingState />
	if (state.state === "disabled") {
		return <EmptyState pageTitle title="Oversight & Reports is switched off for your institute" description="Your institute has not enabled it yet. The existing dashboards keep working." />
	}
	if (state.state === "error")
		return (
			<div className="space-y-4">
				<h1 className="text-2xl font-bold">Oversight &amp; Reports</h1>
				<ErrorState message={state.message} requestId={state.requestId} />
			</div>
		)
	const allowed = tabsFor(state.access)
	if (allowed.length === 0) {
		return <EmptyState pageTitle title="No oversight access" description="Ask an administrator for read-only HOD (department) or principal access." />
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
	const raw = Number(params.get("department"))
	const selected = Number.isInteger(raw) && raw > 0 ? raw : null
	const tabs = ALL_TABS.filter((t) => allowed.includes(t.id))
	const panels: Record<TabId, () => ReactElement> = {
		institute: () => <InstitutePanel />,
		departments: () => <DepartmentsPanel key={selected ?? 0} access={access} selected={selected} />,
		reports: () => <ReportsPanel access={access} />,
		audit: () => <AuditPanel />,
		access: () => <AccessPanel access={access} />,
	}
	return (
		<div className="mx-auto max-w-6xl">
			<h1 className="text-2xl font-bold">Oversight &amp; Reports</h1>
			<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
				{roleLabel(access.role)}
				{access.institute_wide ? " · whole institute" : ` · ${access.departments.map((d) => d.name).join(", ")}`}
			</p>
			{tabs.length > 1 ? (
				<nav className="mt-6 -mx-4 overflow-x-auto px-4" aria-label="Oversight sections">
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
				{panels[tab]()}
			</div>
		</div>
	)
}
