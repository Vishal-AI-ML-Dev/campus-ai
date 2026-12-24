"use client"

// CA-07 Module I/K: offers (TPO-issued, expiry enforced by the server in the
// institute's time zone; accepted offers revoked only by TPO/admin; one accepted
// offer per student unless an upgrade is approved) and final placement records
// (one per accepted offer; corrections audited and versioned; revoked = cancelled,
// never deleted). HOD / principal never receive individual packages.

import { useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { Card, ConfirmButton, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, td, useAction } from "@/components/institute-admin/ui"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, PLACEMENT_API, deadlineText, fmtDate, label, lpa, offerTone, query, type Access } from "./recruitmentCore"
import type { Applicant, Offer, Options, PlacementRecord, RecruitmentDrive } from "./recruitmentApi"
import { HistoryList, Pager, ReasonButton, StatusBadge, usePaged } from "./shared"

export function OffersPanel() {
	const [status, setStatus] = useState("")
	const [issuing, setIssuing] = useState(false)
	const [historyId, setHistoryId] = useState<number | null>(null)
	const action = useAction()
	const paged = usePaged<Offer>(`${API}/offers${query({ status })}`)
	return (
		<div className="space-y-4">
			<Card
				title="Offers"
				actions={
					<span className="flex flex-wrap gap-2">
						<button
							type="button"
							className={secondaryBtn}
							onClick={() =>
								void action.run("sweep", async () => {
									const out = await api.post<{ expired: number; warned: number }>(`${API}/offers/expiry-check`)
									paged.reload()
									action.setSuccess(`Expiry check done: ${out.expired} expired, ${out.warned} reminders sent.`)
								})
							}
						>
							Run expiry check
						</button>
						<button type="button" className={primaryBtn} onClick={() => setIssuing((v) => !v)}>{issuing ? "Close form" : "Issue offer"}</button>
					</span>
				}
			>
				<p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
					An offer can be answered until the end of its response date in the institute&apos;s time zone (shown on each offer). There is no background scheduler: expiry is applied whenever offers are viewed or answered, and by “Run expiry check”. Acceptance after the deadline is always refused.
					A student holds one accepted offer; to let them accept a better one, approve it as an upgrade (their earlier offer is released only when they accept). Accepted offers can only be revoked here, with a reason; the placement record is then cancelled and kept.
				</p>
				{issuing ? <IssueOffer onDone={() => { setIssuing(false); paged.reload(); action.setSuccess("Offer issued; the student has been notified.") }} /> : null}
				{action.error ? <Notice kind="error">{action.error}</Notice> : null}
				{action.success ? <Notice kind="success">{action.success}</Notice> : null}
				<select className={`${inputClass} mb-3 max-w-xs`} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Offer status filter">
					<option value="">All offers</option>
					{["extended", "accepted", "declined", "withdrawn", "expired", "revoked"].map((s) => <option key={s} value={s}>{label(s)}</option>)}
				</select>
				{paged.error ? <ErrorState message={paged.error} onRetry={paged.reload} /> : paged.loading && paged.rows.length === 0 ? <LoadingState /> : paged.rows.length === 0 ? (
					<EmptyState title="No offers" description="Offers appear here when they are issued." />
				) : (
					<Table head={["Student", "Company / role", "CTC", "Status", "Deadline", "Joining", ""]}>
						{paged.rows.map((o) => (
							<tr key={o.id}>
								<td className={td}>{o.student_name}</td>
								<td className={td}>{o.company_name}<div className="text-xs text-slate-500 dark:text-slate-400">{o.role_title}</div></td>
								<td className={td}>{lpa(o.package_lpa)}</td>
								<td className={td}>
									<StatusBadge tone={offerTone(o.status)} value={o.status} />
									{o.revocation_requested ? <div className="mt-1"><StatusBadge tone="amber" value="revocation_requested" /></div> : null}
									{o.upgrade_approved ? <div className="mt-1"><StatusBadge tone="indigo" value="upgrade_approved" /></div> : null}
								</td>
								<td className={td}>{deadlineText(o.days_left, o.expires_on, o.status, o.timezone)}</td>
								<td className={td}>{fmtDate(o.joining_date)}</td>
								<td className={`${td} space-x-2`}>
									{o.status === "extended" ? (
										<ReasonButton label="Withdraw" prompt="Reason (the student is told):" onConfirm={(reason) => void action.run("w" + o.id, async () => { await api.post(`${API}/offers/${o.id}/withdraw`, { reason }); paged.reload() }, "Offer withdrawn.")} />
									) : null}
									{o.status === "extended" && o.has_other_accepted_offer && !o.upgrade_approved ? (
										<ReasonButton label="Approve upgrade" danger={false} prompt="Reason for allowing this upgrade:" onConfirm={(reason) => void action.run("u" + o.id, async () => { await api.post(`${API}/offers/${o.id}/upgrade-approval`, { reason }); paged.reload() }, "Upgrade approved. The earlier offer stays accepted until the student accepts this one.")} />
									) : null}
									{o.status === "accepted" ? (
										<>
											<ReasonButton label="Revoke" prompt="Reason for revoking (the student is told; the placement record is cancelled):" onConfirm={(reason) => void action.run("r" + o.id, async () => { await api.post(`${API}/offers/${o.id}/revoke`, { reason, kind: "revoked" }); paged.reload() }, "Offer revoked; its placement record was cancelled and kept in history.")} />
											<ReasonButton label="Student reneged" prompt="What the student told you (kept in history):" onConfirm={(reason) => void action.run("n" + o.id, async () => { await api.post(`${API}/offers/${o.id}/revoke`, { reason, kind: "student_reneged" }); paged.reload() }, "Recorded: the student reneged. The placement record was cancelled and kept in history.")} />
										</>
									) : null}
									<button type="button" className={secondaryBtn} onClick={() => setHistoryId(historyId === o.id ? null : o.id)}>History</button>
								</td>
							</tr>
						))}
					</Table>
				)}
				<Pager paged={paged} />
				{historyId !== null ? <div className="mt-3"><HistoryList path={`${API}/offers/${historyId}/history`} /></div> : null}
			</Card>
		</div>
	)
}

function IssueOffer({ onDone }: { onDone: () => void }) {
	const drives = useApiResource<RecruitmentDrive[]>(`${API}/drives?limit=200`)
	const [driveId, setDriveId] = useState("")
	const shortlisted = useApiResource<Applicant[]>(driveId ? `${PLACEMENT_API}/drives/${driveId}/applicants?status=shortlisted&limit=200` : null)
	const selected = useApiResource<Applicant[]>(driveId ? `${PLACEMENT_API}/drives/${driveId}/applicants?status=selected&limit=200` : null)
	const [appId, setAppId] = useState("")
	const [expires, setExpires] = useState("")
	const [joining, setJoining] = useState("")
	const [pkg, setPkg] = useState("")
	const [note, setNote] = useState("")
	const [reason, setReason] = useState("")
	const action = useAction()
	const candidates = [...(selected.data ?? []), ...(shortlisted.data ?? [])].filter((a) => a.offer_status !== "extended" && a.offer_status !== "accepted")
	const usable = (drives.data ?? []).filter((d) => d.company_verified && d.company_active && d.settings.lifecycle !== "cancelled")
	return (
		<form
			className="mb-4 space-y-3 rounded-xl border border-slate-100 p-3 dark:border-white/5"
			onSubmit={(e) => {
				e.preventDefault()
				void action.run("issue", async () => {
					await api.post(`${API}/offers`, {
						application_id: Number(appId), expires_on: expires, joining_date: joining || null,
						package_lpa: pkg === "" ? null : Number(pkg), note: note.trim() || null, reason: reason.trim() || null,
					})
					onDone()
				})
			}}
		>
			<div className="grid gap-3 sm:grid-cols-3">
				<Field label="Drive (verified, active company)">
					<select className={inputClass} value={driveId} onChange={(e) => { setDriveId(e.target.value); setAppId("") }}>
						<option value="">Choose…</option>
						{usable.map((d) => <option key={d.id} value={d.id}>{d.company_name} — {d.role_title}</option>)}
					</select>
				</Field>
				<Field label="Candidate (selected or shortlisted)">
					<select className={inputClass} value={appId} onChange={(e) => setAppId(e.target.value)} disabled={!driveId}>
						<option value="">Choose…</option>
						{candidates.map((a) => <option key={a.application_id} value={a.application_id}>{a.full_name} ({label(a.status)})</option>)}
					</select>
				</Field>
				<Field label="Respond by *" hint="Inclusive: until the end of that day in the institute's time zone"><input type="date" className={inputClass} value={expires} onChange={(e) => setExpires(e.target.value)} /></Field>
				<Field label="CTC (LPA)" hint="Empty = the drive's CTC"><input type="number" min={0} step="0.01" className={inputClass} value={pkg} onChange={(e) => setPkg(e.target.value)} /></Field>
				<Field label="Joining date"><input type="date" className={inputClass} value={joining} onChange={(e) => setJoining(e.target.value)} /></Field>
				<Field label="Note to the student"><input className={inputClass} value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} /></Field>
				<Field label="Reason (needed to re-issue)" hint="Only when this application had an earlier offer; its terms stay in the history"><input className={inputClass} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} /></Field>
			</div>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			<button type="submit" className={primaryBtn} disabled={!appId || !expires || action.busy === "issue"}>Issue offer</button>
		</form>
	)
}

export function PlacementsPanel({ access }: { access: Access }) {
	const options = useApiResource<Options>(access.can_manage ? `${API}/options` : null)
	const [dept, setDept] = useState("")
	const [year, setYear] = useState("")
	const [q, setQ] = useState("")
	const [recStatus, setRecStatus] = useState("confirmed")
	const [editing, setEditing] = useState<PlacementRecord | null>(null)
	const [historyId, setHistoryId] = useState<number | null>(null)
	const action = useAction()
	const paged = usePaged<PlacementRecord>(`${API}/placements${query({ department_id: dept, graduation_year: /^\d{4}$/.test(year) ? year : "", q: q.trim(), status: recStatus })}`)
	return (
		<Card
			title="Final placement records"
			actions={
				access.can_manage ? (
					<ConfirmButton
						label="Create missing records"
						danger={false}
						prompt="Create records for accepted offers that have none (e.g. accepted before this module was enabled)?"
						onConfirm={() => void action.run("sync", async () => { const out = await api.post<{ created: number }>(`${API}/placements/sync`); paged.reload(); action.setSuccess(`${out.created} records created.`) })}
					/>
				) : null
			}
		>
			<p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
				One record per accepted offer; a student normally has one active record (an approved upgrade or a revocation cancels the earlier one, which is kept). Reports count each student once.
				{access.can_manage ? "" : access.is_principal ? " Read-only; individual packages are not shown." : " Read-only, for the departments you were given access to; individual packages are not shown."}
			</p>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			<div className="mb-3 grid gap-2 sm:grid-cols-4">
				<input className={inputClass} placeholder="Search student or company" value={q} maxLength={100} onChange={(e) => setQ(e.target.value)} aria-label="Search placements" />
				{access.can_manage && options.data ? (
					<select className={inputClass} value={dept} onChange={(e) => setDept(e.target.value)} aria-label="Department filter">
						<option value="">All departments</option>
						{options.data.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
					</select>
				) : <span />}
				<input className={inputClass} placeholder="Graduation year (e.g. 2026)" value={year} maxLength={4} onChange={(e) => setYear(e.target.value)} aria-label="Graduation year filter" />
				<select className={inputClass} value={recStatus} onChange={(e) => setRecStatus(e.target.value)} aria-label="Record status filter">
					<option value="confirmed">Active records</option>
					<option value="cancelled">Cancelled records</option>
					<option value="">All records</option>
				</select>
			</div>
			{paged.error ? <ErrorState message={paged.error} onRetry={paged.reload} /> : paged.loading && paged.rows.length === 0 ? <LoadingState /> : paged.rows.length === 0 ? (
				<EmptyState title="No placement records" description="Records are created when a student accepts an offer." />
			) : (
				<Table head={access.can_see_packages ? ["Student", "Department", "Batch", "Company / role", "CTC", "Status", "Placed on", "Joining", ""] : ["Student", "Department", "Batch", "Company / role", "Status", "Placed on", "Joining", ""]}>
					{paged.rows.map((r) => (
						<tr key={r.id}>
							<td className={td}>{r.student_name}</td>
							<td className={td}>{r.department_name ?? "—"}</td>
							<td className={td}>{r.graduation_year ?? "—"}</td>
							<td className={td}>{r.company_name}<div className="text-xs text-slate-500 dark:text-slate-400">{r.role_title}</div></td>
							{access.can_see_packages ? <td className={td}>{lpa(r.package_lpa)}</td> : null}
							<td className={td}><StatusBadge tone={r.status === "confirmed" ? "green" : "red"} value={r.status} /></td>
							<td className={td}>{fmtDate(r.placed_on)}</td>
							<td className={td}>{fmtDate(r.joining_date)}</td>
							<td className={`${td} space-x-2`}>
								{access.can_manage && r.status === "confirmed" ? <button type="button" className={secondaryBtn} onClick={() => setEditing(r)}>Correct</button> : null}
								<button type="button" className={secondaryBtn} onClick={() => setHistoryId(historyId === r.id ? null : r.id)}>History</button>
							</td>
						</tr>
					))}
				</Table>
			)}
			<Pager paged={paged} />
			{editing ? <CorrectRecord record={editing} onDone={() => { setEditing(null); paged.reload(); action.setSuccess("Record corrected; the change is in its history.") }} onCancel={() => setEditing(null)} /> : null}
			{historyId !== null ? <div className="mt-3"><HistoryList path={`${API}/placements/${historyId}/history`} /></div> : null}
		</Card>
	)
}

function CorrectRecord({ record, onDone, onCancel }: { record: PlacementRecord; onDone: () => void; onCancel: () => void }) {
	const [role, setRole] = useState(record.role_title)
	const [pkg, setPkg] = useState(record.package_lpa === null || record.package_lpa === undefined ? "" : String(record.package_lpa))
	const [loc, setLoc] = useState(record.location ?? "")
	const [joining, setJoining] = useState(record.joining_date ?? "")
	const [notes, setNotes] = useState(record.notes ?? "")
	const [reason, setReason] = useState("")
	const action = useAction()
	return (
		<form
			className="mt-3 space-y-2 rounded-xl border border-indigo-200 p-3 dark:border-indigo-500/30"
			onSubmit={(e) => {
				e.preventDefault()
				void action.run("fix", async () => {
					await api.put(`${API}/placements/${record.id}`, {
						role_title: role.trim(), package_lpa: pkg === "" ? null : Number(pkg), location: loc.trim() || null,
						joining_date: joining || null, notes: notes.trim() || null, reason: reason.trim(),
						expected_version: record.version,
					})
					onDone()
				})
			}}
		>
			<h5 className="text-sm font-semibold">Correct record — {record.student_name}</h5>
			<p className="text-xs text-slate-500 dark:text-slate-400">The old and new values and the reason are kept in the record&apos;s history. Reports use the corrected values. If someone else corrected it meanwhile, reload and try again.</p>
			<div className="grid gap-2 sm:grid-cols-3">
				<Field label="Job title"><input className={inputClass} value={role} maxLength={200} onChange={(e) => setRole(e.target.value)} /></Field>
				<Field label="CTC (LPA)"><input type="number" min={0} step="0.01" className={inputClass} value={pkg} onChange={(e) => setPkg(e.target.value)} /></Field>
				<Field label="Location"><input className={inputClass} value={loc} maxLength={150} onChange={(e) => setLoc(e.target.value)} /></Field>
				<Field label="Joining date"><input type="date" className={inputClass} value={joining} onChange={(e) => setJoining(e.target.value)} /></Field>
				<Field label="Notes"><input className={inputClass} value={notes} maxLength={500} onChange={(e) => setNotes(e.target.value)} /></Field>
				<Field label="Reason for the correction *"><input className={inputClass} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} /></Field>
			</div>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			<span className="flex gap-2"><button type="submit" className={primaryBtn} disabled={!reason.trim() || !role.trim()}>Save correction</button><button type="button" className={secondaryBtn} onClick={onCancel}>Cancel</button></span>
		</form>
	)
}
