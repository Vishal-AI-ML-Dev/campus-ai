"use client"

// Route: /dashboard/career  (CA-08 AI Career Intelligence - students)
// Shown only in builds with NEXT_PUBLIC_AI_CAREER_INTELLIGENCE_ENABLED=true; the
// backend serves /career only when AI_CAREER_INTELLIGENCE_ENABLED is on for the
// institute (AI_CAREER_INTELLIGENCE_TENANT_IDS). Everything shown is the
// signed-in student's own data, as returned by the server.

import { Suspense } from "react"
import { usePathname, useRouter, useSearchParams } from "next/navigation"
import { useCurrentUser } from "@/lib/auth"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, TABS, careerIntelligenceEnabled, isTabId, type TabId } from "@/components/career/careerCore"
import type { ConsentState } from "@/components/career/careerApi"
import OverviewPanel from "@/components/career/OverviewPanel"
import MentorPanel from "@/components/career/MentorPanel"
import { GapPanel, ProofPanel, RoadmapPanel } from "@/components/career/InsightPanels"
import ResumePanel from "@/components/career/ResumePanel"
import AtsPanel from "@/components/career/AtsPanel"
import PrivacyPanel from "@/components/career/PrivacyPanel"

const ENABLED = careerIntelligenceEnabled()

export default function CareerPage() {
	const { user, loading } = useCurrentUser()
	if (!ENABLED) {
		return <EmptyState pageTitle title="Career Intelligence is not enabled" description="This build does not include Career Intelligence." />
	}
	if (loading || !user) return <LoadingState />
	if (user.role !== "student") {
		return <EmptyState pageTitle title="Students only" description="Career Intelligence tools are available to student accounts. Staff manage the knowledge base from Career Knowledge Base." />
	}
	return (
		<Suspense fallback={<LoadingState />}>
			<CareerHub />
		</Suspense>
	)
}

function CareerHub() {
	const params = useSearchParams()
	const router = useRouter()
	const pathname = usePathname()
	const requested = params.get("tab")
	const tab: TabId = isTabId(requested) ? requested : "overview"
	// The consent probe doubles as the feature probe (404 = off for the institute).
	const consent = useApiResource<ConsentState>(`${API}/consent`)
	const go = (t: TabId) => router.replace(`${pathname}?tab=${t}`, { scroll: false })
	const c = consent.data
	const panel = {
		overview: <OverviewPanel consent={c} go={go} />,
		mentor: <MentorPanel consent={c} onNeedConsent={() => go("privacy")} />,
		proof: <ProofPanel />,
		gap: <GapPanel />,
		roadmap: <RoadmapPanel />,
		resume: <ResumePanel consent={c} />,
		ats: <AtsPanel consent={c} />,
		privacy: <PrivacyPanel onChanged={consent.reload} />,
	}[tab]
	return (
		<div className="mx-auto max-w-6xl">
			<h1 className="text-2xl font-bold">Career Intelligence</h1>
			<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
				Skill evidence, roadmap, résumé, job matching and an AI mentor grounded in your institute&apos;s approved documents.
			</p>
			{consent.error ? (
				<div className="mt-6">
					{consent.error === "Not Found" ? (
						<EmptyState title="Career Intelligence is switched off for your institute" description="Your institute has not enabled it yet." />
					) : (
						<ErrorState message={consent.error} requestId={consent.requestId} onRetry={consent.reload} />
					)}
				</div>
			) : !c ? (
				<div className="mt-6"><LoadingState /></div>
			) : (
				<>
					{c.needs_review ? (
						<p role="alert" className="mt-4 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-sm text-amber-800 dark:text-amber-200">
							The AI privacy notice changed. AI features stay off until you review it in Privacy &amp; AI consent.
						</p>
					) : null}
					<nav className="mt-6 -mx-4 overflow-x-auto px-4" aria-label="Career Intelligence sections">
						<div className="flex gap-2 pb-2" role="tablist">
							{TABS.map((t) => (
								<button key={t.id} type="button" role="tab" aria-selected={tab === t.id} onClick={() => go(t.id)}
									className={`whitespace-nowrap rounded-full px-3 py-1.5 text-sm transition ${tab === t.id ? "bg-indigo-500 text-white" : "border border-slate-200 hover:bg-slate-100 dark:border-white/10 dark:hover:bg-white/10"}`}>
									{t.label}
								</button>
							))}
						</div>
					</nav>
					<div className="mt-4" role="tabpanel" aria-label={TABS.find((t) => t.id === tab)?.label}>
						{panel}
					</div>
				</>
			)}
		</div>
	)
}
