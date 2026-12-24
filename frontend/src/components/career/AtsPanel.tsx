"use client"

// CA-08 module H: ATS analyzer. The score is deterministic and explained
// dimension by dimension; optional AI advice is labelled and never changes the
// score or the résumé. History is private to the student.

import { useState } from "react"
import { api, ApiError } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { ErrorState, LoadingState } from "@/components/ui/states"
import { Card, ConfirmButton, Field, Notice, inputClass, primaryBtn, secondaryBtn, useAction } from "@/components/institute-admin/ui"
import { API, fmtDateTime, scoreTone } from "./careerCore"
import type { AtsAnalysis, ConsentState, DriveOption, ResumeSummary } from "./careerApi"
import { AiLabel, Explain, ToneBadge } from "./shared"

function Result({ a }: { a: AtsAnalysis }) {
	const r = a.result
	if (!r) return null
	return (
		<div className="space-y-3">
			<div className="flex flex-wrap items-center gap-3">
				<span className={`text-3xl font-bold ${scoreTone(r.score) === "green" ? "text-emerald-700 dark:text-emerald-300" : scoreTone(r.score) === "amber" ? "text-amber-700 dark:text-amber-300" : "text-red-600 dark:text-red-300"}`}>{r.score}/100</span>
				<span className="text-sm text-slate-600 dark:text-slate-300">{r.score_label}</span>
			</div>
			<ul className="grid gap-2 sm:grid-cols-2">
				{r.dimensions.map((d) => (
					<li key={d.key} className="rounded-lg border border-slate-200 p-2 text-sm dark:border-white/10">
						<div className="flex justify-between"><span className="font-medium capitalize">{d.key.replace("_", " ")}</span><span>{d.score}/100 × {d.weight}%</span></div>
						<p className="text-xs text-slate-500 dark:text-slate-400">{d.detail}</p>
					</li>
				))}
			</ul>
			<div className="grid gap-3 sm:grid-cols-3 text-sm">
				<div><p className="font-semibold">Matched skills</p><p>{r.matched_skills.join(", ") || "—"}</p></div>
				<div><p className="font-semibold">Missing (required)</p><p>{r.missing_required_skills.join(", ") || "—"}</p></div>
				<div><p className="font-semibold">Missing (nice to have)</p><p>{r.missing_preferred_skills.join(", ") || "—"}</p></div>
			</div>
			{r.keywords.missing.length ? <p className="text-sm"><span className="font-semibold">Repeated job terms not in your résumé: </span>{r.keywords.missing.join(", ")}</p> : null}
			<div>
				<p className="text-sm font-semibold">Recommendations (CampusAI rules)</p>
				<ul className="ml-5 list-disc text-sm">{r.recommendations.map((x) => <li key={x}>{x}</li>)}</ul>
			</div>
			{a.ai_advice ? (
				<div className="rounded-lg border border-violet-200 p-3 text-sm dark:border-violet-500/30">
					<AiLabel>{a.ai_advice.label}</AiLabel>
					{a.ai_advice.suggestions.length ? <ul className="ml-5 mt-2 list-disc">{a.ai_advice.suggestions.map((x) => <li key={x}>{x}</li>)}</ul> : <p className="mt-1 text-xs">AI advice was unavailable; the score above is unaffected.</p>}
				</div>
			) : null}
			<Explain title="How is this score calculated?">
				<p>{r.methodology.summary}</p>
				<ul className="ml-5 list-disc">{r.methodology.dimensions.map((d) => <li key={d.key}><b>{d.key.replace("_", " ")}</b> ({d.weight}%): {d.how}</li>)}</ul>
				<ul className="ml-5 list-disc">{r.methodology.limits.map((x) => <li key={x}>{x}</li>)}</ul>
			</Explain>
		</div>
	)
}

export default function AtsPanel({ consent }: { consent: ConsentState | null }) {
	const resumes = useApiResource<ResumeSummary[]>(`${API}/resumes`)
	const drives = useApiResource<DriveOption[]>(`${API}/ats/drives`)
	const history = useApiResource<AtsAnalysis[]>(`${API}/ats/analyses?limit=20`)
	const [source, setSource] = useState<"draft" | "paste">("draft")
	const [draftId, setDraftId] = useState<number | null>(null)
	const [resumeText, setResumeText] = useState("")
	const [jdSource, setJdSource] = useState<"paste" | "drive">("paste")
	const [driveId, setDriveId] = useState<number | null>(null)
	const [jobTitle, setJobTitle] = useState("")
	const [jd, setJd] = useState("")
	const [advice, setAdvice] = useState(false)
	const [current, setCurrent] = useState<AtsAnalysis | null>(null)
	const act = useAction()
	if (resumes.error) return <ErrorState message={resumes.error} requestId={resumes.requestId} onRetry={resumes.reload} />
	if (!resumes.data) return <LoadingState />
	const chosenDraft = draftId ?? resumes.data[0]?.id ?? null
	const ready = (source === "draft" ? chosenDraft !== null : resumeText.trim().length >= 50) &&
		(jdSource === "drive" ? (driveId ?? drives.data?.[0]?.id ?? null) !== null : jd.trim().length >= 50)
	const run = () => act.run("run", async () => {
		const body: Record<string, unknown> = { include_ai_advice: advice && !!consent?.ai_processing }
		if (source === "draft") body.resume_draft_id = chosenDraft
		else body.resume_text = resumeText
		if (jdSource === "drive") body.drive_id = driveId ?? drives.data?.[0]?.id
		else { body.job_description = jd; body.job_title = jobTitle || null }
		setCurrent(await api.post<AtsAnalysis>(`${API}/ats/analyze`, body))
		history.reload()
	})
	return (
		<div className="space-y-4">
			<Card title="Analyse a résumé against a job">
				<div className="grid gap-4 lg:grid-cols-2">
					<div className="space-y-2">
						<div className="flex gap-3 text-sm" role="radiogroup" aria-label="Résumé source">
							<label className="flex items-center gap-1"><input type="radio" checked={source === "draft"} onChange={() => setSource("draft")} />My résumé draft</label>
							<label className="flex items-center gap-1"><input type="radio" checked={source === "paste"} onChange={() => setSource("paste")} />Paste text</label>
						</div>
						{source === "draft" ? (
							resumes.data.length ? (
								<Field label="Résumé">
									<select className={inputClass} value={chosenDraft ?? ""} onChange={(e) => setDraftId(Number(e.target.value))}>
										{resumes.data.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
									</select>
								</Field>
							) : <p className="text-sm text-slate-500 dark:text-slate-400">No drafts yet - create one in the Résumé Builder or paste text.</p>
						) : (
							<Field label="Résumé text (at least 50 characters)"><textarea className={`${inputClass} min-h-[10rem]`} maxLength={20000} value={resumeText} onChange={(e) => setResumeText(e.target.value)} /></Field>
						)}
					</div>
					<div className="space-y-2">
						<div className="flex gap-3 text-sm" role="radiogroup" aria-label="Job description source">
							<label className="flex items-center gap-1"><input type="radio" checked={jdSource === "paste"} onChange={() => setJdSource("paste")} />Paste a job description</label>
							<label className="flex items-center gap-1"><input type="radio" checked={jdSource === "drive"} onChange={() => setJdSource("drive")} disabled={!drives.data?.length} />Open placement drive</label>
						</div>
						{jdSource === "drive" ? (
							<Field label="Placement drive">
								<select className={inputClass} value={driveId ?? drives.data?.[0]?.id ?? ""} onChange={(e) => setDriveId(Number(e.target.value))}>
									{(drives.data ?? []).map((d) => <option key={d.id} value={d.id}>{d.role_title} - {d.company_name}</option>)}
								</select>
							</Field>
						) : (
							<>
								<Field label="Job title"><input className={inputClass} maxLength={200} value={jobTitle} onChange={(e) => setJobTitle(e.target.value)} /></Field>
								<Field label="Job description (at least 50 characters)"><textarea className={`${inputClass} min-h-[8rem]`} maxLength={20000} value={jd} onChange={(e) => setJd(e.target.value)} /></Field>
							</>
						)}
					</div>
				</div>
				<label className={`mt-3 flex items-start gap-2 text-sm ${consent?.ai_processing ? "" : "opacity-60"}`}>
					<input type="checkbox" className="mt-1" disabled={!consent?.ai_processing} checked={advice} onChange={(e) => setAdvice(e.target.checked)} />
					<span>Also ask the AI for wording advice (sends the résumé and job description to the AI provider{consent?.ai_processing ? "" : " - needs AI consent"}).</span>
				</label>
				<button type="button" className={`${primaryBtn} mt-3`} disabled={!ready || act.busy !== null} onClick={run}>{act.busy ? "Analysing…" : "Analyse"}</button>
				{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			</Card>
			{current ? <Card title={`Result - ${current.job_title}`}><Result a={current} /></Card> : null}
			<Card title="My analyses">
				{history.data && history.data.length ? (
					<ul className="divide-y divide-slate-100 text-sm dark:divide-white/5">
						{history.data.map((h) => (
							<li key={h.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
								<span>{h.job_title} · <ToneBadge tone={scoreTone(h.score)}>{h.score}/100</ToneBadge> · {fmtDateTime(h.created_at)}</span>
								<span className="flex gap-2">
									<button type="button" className={secondaryBtn} onClick={() => act.run(`o-${h.id}`, async () => setCurrent(await api.get<AtsAnalysis>(`${API}/ats/analyses/${h.id}`)))}>View</button>
									<ConfirmButton label="Delete" prompt="Delete this analysis?" onConfirm={() => act.run(`d-${h.id}`, async () => {
										await api.delete(`${API}/ats/analyses/${h.id}`)
										if (current?.id === h.id) setCurrent(null)
										history.reload()
									})} />
								</span>
							</li>
						))}
					</ul>
				) : <p className="text-sm text-slate-500 dark:text-slate-400">No analyses yet.</p>}
			</Card>
		</div>
	)
}

export function errorText(e: unknown): string {
	return e instanceof ApiError ? e.message : "Something went wrong."
}
