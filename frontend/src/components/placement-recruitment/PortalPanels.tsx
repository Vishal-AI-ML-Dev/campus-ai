"use client"

// CA-07 student journey (own data only; never interviewer feedback or scores) and
// the recruiter view (own company's drives; draft results only).

import { useState } from "react"
import Link from "next/link"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { Card, ConfirmButton, Field, Notice, Table, inputClass, secondaryBtn, td, useAction } from "@/components/institute-admin/ui"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, deadlineText, fmtDate, fmtDateTime, label, lpa, offerTone, outcomeTone, safeHref, stageTone } from "./recruitmentCore"
import type { Candidate, Journey, Offer, RecruitmentDrive, Round, StudentRound } from "./recruitmentApi"
import { ResultForm } from "./DrivesPanel"
import { ReasonButton, StatusBadge } from "./shared"

function RoundLine({ r }: { r: StudentRound }) {
	const link = safeHref(r.meeting_url)
	return (
		<li className="rounded-lg border border-slate-100 px-3 py-2 text-sm dark:border-white/5">
			<div className="flex flex-wrap items-center gap-2">
				<span className="font-medium">{r.sequence}. {r.round_name}</span>
				<span className="text-xs text-slate-500 dark:text-slate-400">{label(r.round_type)}</span>
				<StatusBadge tone={r.schedule_status === "scheduled" ? "indigo" : r.schedule_status === "cancelled" ? "red" : "slate"} value={r.schedule_status} />
				{r.result ? <StatusBadge tone={outcomeTone(r.result)} value={r.result} /> : <span className="text-xs text-slate-500 dark:text-slate-400">Result not published yet</span>}
			</div>
			{r.schedule_status === "scheduled" && r.scheduled_start ? (
				<div className="mt-1 text-xs text-slate-600 dark:text-slate-300">
					{fmtDateTime(r.scheduled_start)} – {fmtDateTime(r.scheduled_end)} ·{" "}
					{r.mode === "online" ? (link ? <a className="text-indigo-600 underline dark:text-indigo-300" href={link} target="_blank" rel="noopener noreferrer">Join online</a> : "Online") : r.venue}
					{r.instructions ? <div className="mt-1 whitespace-pre-line">{r.instructions}</div> : null}
				</div>
			) : null}
			{r.remark ? <div className="mt-1 text-xs">Remark: {r.remark}</div> : null}
		</li>
	)
}

function OfferCard({ o, onChanged }: { o: Offer; onChanged: () => void }) {
	const action = useAction()
	const [note, setNote] = useState("")
	const respond = (accept: boolean) =>
		action.run(accept ? "acc" : "dec", async () => {
			await api.post(`${API}/me/offers/${o.id}/respond`, { accept, note: note.trim() || null, expected_status: "extended" })
			onChanged()
		}, accept ? "Offer accepted. Your placement record has been created." : "Offer declined.")
	return (
		<div className="rounded-xl border border-slate-200 p-3 dark:border-white/10">
			<div className="flex flex-wrap items-center gap-2">
				<span className="font-medium">{o.role_title} — {o.company_name}</span>
				<StatusBadge tone={offerTone(o.status)} value={o.status} />
			</div>
			<div className="mt-1 text-sm text-slate-600 dark:text-slate-300">
				{lpa(o.package_lpa)} · {o.location ?? "Location not stated"} · joining {fmtDate(o.joining_date)}
			</div>
			<div className="mt-1 text-xs text-slate-500 dark:text-slate-400">{deadlineText(o.days_left, o.expires_on, o.status, o.timezone)}</div>
			{o.note ? <div className="mt-1 text-xs">Note: {o.note}</div> : null}
			{o.can_respond && o.has_other_accepted_offer ? (
				<div className="mt-1 text-xs text-amber-700 dark:text-amber-300">
					{o.upgrade_approved
						? "The placement office approved this offer as an upgrade: if you accept it, your earlier accepted offer is released."
						: "You have already accepted an offer. To accept this one, the placement office must first approve it as an upgrade."}
				</div>
			) : null}
			{o.status === "revoked" ? <div className="mt-1 text-xs text-red-700 dark:text-red-300">This offer was revoked by the placement office; it no longer counts as your placement.</div> : null}
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			{o.can_respond ? (
				<div className="mt-2 flex flex-wrap items-end gap-2">
					<Field label="Message (optional)"><input className={inputClass} value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} /></Field>
					<ConfirmButton label="Accept offer" danger={false} prompt="Accept this offer? This cannot be undone." onConfirm={() => void respond(true)} />
					<ConfirmButton label="Decline" prompt="Decline this offer? This cannot be undone." onConfirm={() => void respond(false)} />
				</div>
			) : null}
		</div>
	)
}

export function JourneyPanel() {
	const res = useApiResource<Journey>(`${API}/me/journey`)
	if (res.loading && !res.data) return <LoadingState />
	if (res.error) return <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} />
	const j = res.data
	if (!j) return null
	const openOffers = j.offers.filter((o) => o.status === "extended")
	return (
		<div className="space-y-4">
			{j.placed ? <Notice kind="success">You are placed. Congratulations!</Notice> : null}
			<Card title="Upcoming interviews">
				{j.upcoming_interviews.length === 0 ? <p className="text-sm text-slate-500 dark:text-slate-400">No upcoming interviews.</p> : (
					<ul className="space-y-2">{j.upcoming_interviews.map((r) => <RoundLine key={r.candidate_id} r={r} />)}</ul>
				)}
			</Card>
			<Card title="Offers">
				{j.offers.length === 0 ? <p className="text-sm text-slate-500 dark:text-slate-400">No offers yet.</p> : (
					<div className="space-y-3">
						{[...openOffers, ...j.offers.filter((o) => o.status !== "extended")].map((o) => <OfferCard key={o.id} o={o} onChanged={res.reload} />)}
					</div>
				)}
			</Card>
			<Card title="My applications">
				{j.applications.length === 0 ? (
					<EmptyState title="No applications yet" description="Browse open drives and apply in the Placement Hub." />
				) : (
					<div className="space-y-3">
						{j.applications.map((a) => (
							<div key={a.application_id} className="rounded-xl border border-slate-200 p-3 dark:border-white/10">
								<div className="flex flex-wrap items-center gap-2">
									<span className="font-medium">{a.role_title} — {a.company_name}</span>
									<StatusBadge tone={stageTone(a.stage)} value={a.stage} />
									<span className="ml-auto text-xs text-slate-500 dark:text-slate-400">Applied {fmtDate(a.applied_at)}</span>
								</div>
								{a.rounds.length ? <ul className="mt-2 space-y-2">{a.rounds.map((r) => <RoundLine key={r.candidate_id} r={r} />)}</ul> : null}
							</div>
						))}
					</div>
				)}
				<p className="mt-3 text-xs text-slate-500 dark:text-slate-400">To find and apply for drives (with your eligibility reasons), use the <Link className="text-indigo-600 underline dark:text-indigo-300" href="/dashboard/placement-hub">Placement Hub</Link>.</p>
			</Card>
			<Card title="Placement records">
				{j.placements.length === 0 ? <p className="text-sm text-slate-500 dark:text-slate-400">No placement record yet. It is created when you accept an offer.</p> : (
					<Table head={["Company", "Role", "CTC", "Placed on", "Joining"]}>
						{j.placements.map((p) => (
							<tr key={p.id}><td className={td}>{p.company_name}</td><td className={td}>{p.role_title}</td><td className={td}>{lpa(p.package_lpa)}</td><td className={td}>{fmtDate(p.placed_on)}</td><td className={td}>{fmtDate(p.joining_date)}</td></tr>
						))}
					</Table>
				)}
			</Card>
		</div>
	)
}

export function RecruiterPanel() {
	const drives = useApiResource<RecruitmentDrive[]>(`${API}/recruiter/drives`)
	const [driveId, setDriveId] = useState<number | null>(null)
	if (drives.loading && !drives.data) return <LoadingState />
	if (drives.error) return <ErrorState message={drives.error} requestId={drives.requestId} onRetry={drives.reload} />
	const rows = drives.data ?? []
	return (
		<div className="space-y-4">
			<Card title="Your company's drives">
				<p className="mb-3 text-xs text-slate-500 dark:text-slate-400">You see shortlisted and selected candidates of your company&apos;s drives only. Results you record are drafts until the placement office publishes them.</p>
				{rows.length === 0 ? <EmptyState title="No drives yet" description="The placement office links drives to your company." /> : (
					<Table head={["Drive", "Status", "Shortlisted", "Selected", "Rounds", ""]}>
						{rows.map((d) => (
							<tr key={d.id}>
								<td className={td}>{d.role_title}</td>
								<td className={td}>{label(d.settings.lifecycle)}</td>
								<td className={td}>{d.counts.shortlisted}</td>
								<td className={td}>{d.counts.selected}</td>
								<td className={td}>{d.rounds}</td>
								<td className={td}><button type="button" className={secondaryBtn} onClick={() => setDriveId(driveId === d.id ? null : d.id)}>{driveId === d.id ? "Close" : "Rounds"}</button></td>
							</tr>
						))}
					</Table>
				)}
			</Card>
			{driveId !== null ? <RecruiterRounds key={driveId} driveId={driveId} /> : null}
			<RecruiterAcceptedOffers />
		</div>
	)
}

/** Policy A: a recruiter can only ASK the placement office to revoke an accepted offer. */
function RecruiterAcceptedOffers() {
	const offers = useApiResource<Offer[]>(`${API}/recruiter/offers`)
	const action = useAction()
	return (
		<Card title="Accepted offers">
			<p className="mb-3 text-xs text-slate-500 dark:text-slate-400">You cannot revoke an accepted offer yourself. Send a request with the reason; the placement office decides. Open offers are withdrawn from your offers page.</p>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			{offers.error ? <ErrorState message={offers.error} onRetry={offers.reload} /> : (offers.data ?? []).length === 0 ? (
				<p className="text-sm text-slate-500 dark:text-slate-400">No accepted offers.</p>
			) : (
				<Table head={["Candidate", "Role", "Accepted", ""]}>
					{(offers.data ?? []).map((o) => (
						<tr key={o.id}>
							<td className={td}>{o.student_name}</td>
							<td className={td}>{o.role_title}</td>
							<td className={td}>{fmtDate(o.responded_at)}</td>
							<td className={td}>
								{o.revocation_requested ? <StatusBadge tone="amber" value="revocation_requested" /> : (
									<ReasonButton label="Request revocation" prompt="Reason for the placement office:" onConfirm={(reason) => void action.run("rq" + o.id, async () => { await api.post(`${API}/recruiter/offers/${o.id}/revocation-request`, { reason }); offers.reload() }, "Request sent to the placement office.")} />
								)}
							</td>
						</tr>
					))}
				</Table>
			)}
		</Card>
	)
}

function RecruiterRounds({ driveId }: { driveId: number }) {
	const rounds = useApiResource<Round[]>(`${API}/recruiter/drives/${driveId}/rounds`)
	const [roundId, setRoundId] = useState<number | null>(null)
	const cands = useApiResource<Candidate[]>(roundId ? `${API}/recruiter/rounds/${roundId}/candidates` : null)
	const [editing, setEditing] = useState<Candidate | null>(null)
	const [saved, setSaved] = useState(false)
	if (rounds.error) return <ErrorState message={rounds.error} onRetry={rounds.reload} />
	return (
		<Card title="Interview rounds">
			{saved ? <Notice kind="success">Draft result saved. The placement office publishes results.</Notice> : null}
			<div className="flex flex-wrap gap-2">
				{(rounds.data ?? []).map((r) => (
					<button key={r.id} type="button" className={secondaryBtn} aria-pressed={roundId === r.id} onClick={() => setRoundId(r.id)}>
						{r.sequence}. {r.name} ({label(r.status)})
					</button>
				))}
				{(rounds.data ?? []).length === 0 && !rounds.loading ? <p className="text-sm text-slate-500 dark:text-slate-400">No rounds planned yet.</p> : null}
			</div>
			{roundId !== null ? (
				cands.error ? <ErrorState message={cands.error} onRetry={cands.reload} /> : (cands.data ?? []).length === 0 ? <p className="mt-3 text-sm text-slate-500 dark:text-slate-400">No candidates in this round.</p> : (
					<div className="mt-3">
						<Table head={["Candidate", "Schedule", "Attendance", "Result", ""]}>
							{(cands.data ?? []).map((c) => (
								<tr key={c.id}>
									<td className={td}>{c.student_name}</td>
									<td className={td}>{c.scheduled_start ? fmtDateTime(c.scheduled_start) : label(c.schedule_status)}</td>
									<td className={td}>{label(c.attendance)}</td>
									<td className={td}><StatusBadge tone={outcomeTone(c.outcome)} value={c.outcome} /> <span className="text-xs text-slate-500 dark:text-slate-400">{label(c.result_status)}</span></td>
									<td className={td}>{c.result_status === "draft" ? <button type="button" className={secondaryBtn} onClick={() => setEditing(c)}>Record result</button> : null}</td>
								</tr>
							))}
						</Table>
					</div>
				)
			) : null}
			{editing ? <ResultForm cand={editing} correct={false} path={`${API}/recruiter/candidates/${editing.id}/result`} onDone={() => { setEditing(null); cands.reload(); setSaved(true) }} onCancel={() => setEditing(null)} /> : null}
		</Card>
	)
}
