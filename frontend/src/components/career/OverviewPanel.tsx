"use client"

// CA-08 Career Intelligence dashboard: real counts from the student's own data
// (no invented metrics) and shortcuts into each tool.

import { useApiResource } from "@/lib/useApiResource"
import { Card, primaryBtn, secondaryBtn } from "@/components/institute-admin/ui"
import { API, type TabId } from "./careerCore"
import type { AtsAnalysis, ConsentState, ProofResult, ResumeSummary, Roadmap } from "./careerApi"
import { ToneBadge } from "./shared"

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
	return (
		<div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-slate-900">
			<div className="text-2xl font-bold">{value}</div>
			<div className="mt-1 text-xs text-slate-500 dark:text-slate-400">{label}</div>
			{hint ? <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">{hint}</div> : null}
		</div>
	)
}

export default function OverviewPanel({ consent, go }: { consent: ConsentState | null; go: (t: TabId) => void }) {
	const proof = useApiResource<ProofResult>(`${API}/proof`)
	const roadmaps = useApiResource<Roadmap[]>(`${API}/roadmaps`)
	const resumes = useApiResource<ResumeSummary[]>(`${API}/resumes`)
	const ats = useApiResource<AtsAnalysis[]>(`${API}/ats/analyses?limit=1`)
	const active = roadmaps.data?.find((r) => r.status === "active")
	const dash = (v: string | number | undefined | null, loading: boolean) => (loading ? "…" : v === undefined || v === null ? "—" : String(v))
	return (
		<div className="space-y-4">
			<Card title="Your career journey">
				<p className="text-sm text-slate-600 dark:text-slate-300">
					Profile → skill evidence → skill gap → roadmap → résumé → ATS check → readiness. Everything here uses only your own
					CampusAI records; AI is used only where you allow it and is always labelled.
				</p>
				<div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
					<span>AI consent:</span>
					<ToneBadge tone={consent?.ai_processing ? "green" : "slate"}>{consent?.ai_processing ? "given" : "not given"}</ToneBadge>
					<button type="button" className={secondaryBtn} onClick={() => go("privacy")}>Manage</button>
				</div>
			</Card>
			<div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
				<Tile label="Skills with strong evidence" value={dash(proof.data?.summary.strong, !proof.data && !proof.error)} hint={proof.data ? `of ${proof.data.summary.assessed} assessed` : undefined} />
				<Tile label="Roadmap progress" value={active ? `${active.progress.percent}%` : dash(null, !roadmaps.data && !roadmaps.error)} hint={active?.goal_title ?? "no active roadmap"} />
				<Tile label="Résumé drafts" value={dash(resumes.data?.length, !resumes.data && !resumes.error)} />
				<Tile label="Latest ATS estimate" value={ats.data?.[0] ? `${ats.data[0].score}/100` : dash(null, !ats.data && !ats.error)} hint={ats.data?.[0]?.job_title} />
			</div>
			<div className="flex flex-wrap gap-2">
				<button type="button" className={primaryBtn} onClick={() => go("mentor")}>Ask the AI mentor</button>
				<button type="button" className={secondaryBtn} onClick={() => go("gap")}>Check my skill gap</button>
				<button type="button" className={secondaryBtn} onClick={() => go("roadmap")}>Plan my roadmap</button>
				<button type="button" className={secondaryBtn} onClick={() => go("resume")}>Build my résumé</button>
				<button type="button" className={secondaryBtn} onClick={() => go("ats")}>Analyse a job description</button>
			</div>
		</div>
	)
}
