"use client"

// CA-08 module M: AI consent (recorded, revocable, versioned notice) and the
// student's own AI-data deletion. Nothing here is visible to staff.

import { useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { ErrorState, LoadingState } from "@/components/ui/states"
import { Card, ConfirmButton, Notice, primaryBtn, useAction } from "@/components/institute-admin/ui"
import { API, NOTICE_VERSION, fmtDateTime } from "./careerCore"
import type { ConsentState } from "./careerApi"
import { ToneBadge } from "./shared"

export function ConsentForm({ state, onSaved, endpoint = `${API}/consent` }: {
	state: ConsentState
	onSaved: (s: ConsentState) => void
	endpoint?: string
}) {
	const [ai, setAi] = useState(state.ai_processing)
	const [profile, setProfile] = useState(state.profile_context)
	const act = useAction()
	const n = state.notice
	return (
		<div className="space-y-3 text-sm">
			<p>{n.summary}</p>
			<div>
				<p className="font-medium">What may be used</p>
				<ul className="ml-5 list-disc space-y-1 text-slate-600 dark:text-slate-300">
					{n.data_used.map((d) => (
						<li key={d}>{d}</li>
					))}
				</ul>
			</div>
			<p><span className="font-medium">External AI provider: </span>{n.external_processing}</p>
			<div>
				<p className="font-medium">What is saved</p>
				<ul className="ml-5 list-disc space-y-1 text-slate-600 dark:text-slate-300">
					{n.stored.map((d) => (
						<li key={d}>{d}</li>
					))}
				</ul>
			</div>
			<p><span className="font-medium">Institute staff: </span>{n.staff_access}</p>
			<p><span className="font-medium">Without consent: </span>{n.without_consent}</p>
			<p className="text-xs text-slate-500 dark:text-slate-400">{n.withdraw} Notice version {n.version}.</p>
			<fieldset className="space-y-2 rounded-xl border border-slate-200 p-3 dark:border-white/10">
				<legend className="px-1 text-xs font-semibold text-slate-500 dark:text-slate-400">Your choices</legend>
				<label className="flex items-start gap-2">
					<input type="checkbox" className="mt-1" checked={ai} onChange={(e) => { setAi(e.target.checked); if (!e.target.checked) setProfile(false) }} />
					<span>Allow AI processing: my questions and the text I choose may be sent to the external AI provider.</span>
				</label>
				<label className={`flex items-start gap-2 ${ai ? "" : "opacity-50"}`}>
					<input type="checkbox" className="mt-1" disabled={!ai} checked={profile} onChange={(e) => setProfile(e.target.checked)} />
					<span>Also share my CampusAI profile context (skills, projects, internships, activities with their verification status, attendance percentage and CGPA) so answers can be personalised.</span>
				</label>
			</fieldset>
			<button
				type="button"
				className={primaryBtn}
				disabled={act.busy !== null}
				onClick={() =>
					act.run("save", async () => {
						const s = await api.put<ConsentState>(endpoint, { ai_processing: ai, profile_context: profile, notice_version: NOTICE_VERSION })
						onSaved(s)
					}, "Your choices were saved.")
				}
			>
				{act.busy ? "Saving…" : "Save my choices"}
			</button>
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			{act.success ? <Notice kind="success">{act.success}</Notice> : null}
		</div>
	)
}

export default function PrivacyPanel({ onChanged }: { onChanged?: () => void }) {
	const res = useApiResource<ConsentState>(`${API}/consent`)
	const del = useAction()
	if (res.error) return <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} />
	if (!res.data) return <LoadingState />
	const s = res.data
	return (
		<div className="space-y-4">
			<Card title="AI consent" actions={
				<ToneBadge tone={s.ai_processing ? "green" : "slate"}>{s.ai_processing ? (s.profile_context ? "AI on · profile shared" : "AI on · profile not shared") : "AI off"}</ToneBadge>
			}>
				{s.needs_review ? <Notice kind="error">The privacy notice changed since you last agreed. Please review it.</Notice> : null}
				<p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
					Granted: {fmtDateTime(s.granted_at)} · Withdrawn: {fmtDateTime(s.revoked_at)}
				</p>
				<ConsentForm state={s} onSaved={() => { res.reload(); onChanged?.() }} />
			</Card>
			<Card title="Delete my saved AI data">
				<p className="mb-3 text-sm text-slate-600 dark:text-slate-300">
					Deleted data is removed from CampusAI immediately and cannot be restored. Your consent choice is kept
					(withdraw it above). Data already sent to the AI provider follows the provider&apos;s own retention.
				</p>
				<div className="flex flex-wrap gap-3">
					<ConfirmButton label="Delete conversations, ATS analyses and proof history" prompt="Delete this AI history?"
						onConfirm={() => del.run("hist", () => api.delete(`${API}/data?scope=ai_history`), "Your AI history was deleted.")} />
					<ConfirmButton label="Delete everything (also résumé drafts and roadmaps)" prompt="Delete all Career Intelligence data?"
						onConfirm={() => del.run("all", () => api.delete(`${API}/data?scope=everything`), "All your Career Intelligence data was deleted.")} />
				</div>
				{del.error ? <Notice kind="error">{del.error}</Notice> : null}
				{del.success ? <Notice kind="success">{del.success}</Notice> : null}
			</Card>
		</div>
	)
}
