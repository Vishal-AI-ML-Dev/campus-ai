"use client"

// CA-05.3 / 05.4 Attendance: mark a section for a date (existing POST
// /attendance/mark, now scoped by the server), correct a saved record with a
// reason, and see each record's correction history.

import { useEffect, useMemo, useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Badge, Card, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, useAction } from "@/components/institute-admin/ui"
import { API, localDateISO, reasonProblem } from "./classroomCore"
import type { AttendanceCorrection, AttendanceSheet, AttendanceStatus } from "./classroomApi"
import { Pager, SectionSelect, fmtDateTime, useAttendanceSections, usePaged } from "./shared"

const STATUSES: AttendanceStatus[] = ["present", "absent", "late"]

export default function AttendancePanel() {
	const classes = useAttendanceSections()
	const [sectionId, setSectionId] = useState<number | null>(null)
	const [day, setDay] = useState(localDateISO())
	// Bumped after any save/correction so the section history reloads.
	const [rev, setRev] = useState(0)
	useEffect(() => {
		if (sectionId === null && classes.data && classes.data.length > 0) setSectionId(classes.data[0].section_id)
	}, [classes.data, sectionId])

	if (classes.error) return <ErrorState message={classes.error} onRetry={classes.reload} />
	if (!classes.data) return <LoadingState />
	if (classes.data.length === 0) return <EmptyState title="No sections yet" description="You can mark attendance once your institute has added its sections." />
	return (
		<div className="space-y-4">
			<Card>
				<div className="grid gap-3 sm:grid-cols-2">
					<SectionSelect classes={classes.data} value={sectionId} onChange={setSectionId} />
					<Field label="Date">
						<input type="date" className={inputClass} value={day} max={localDateISO()} onChange={(e) => setDay(e.target.value)} />
					</Field>
				</div>
			</Card>
			{sectionId ? <Sheet key={`${sectionId}-${day}`} sectionId={sectionId} day={day} onChanged={() => setRev((r) => r + 1)} /> : null}
			{sectionId ? <Corrections key={`${sectionId}-${rev}`} sectionId={sectionId} /> : null}
		</div>
	)
}

function Sheet({ sectionId, day, onChanged }: { sectionId: number; day: string; onChanged: () => void }) {
	const sheet = useApiResource<AttendanceSheet>(`${API}/sections/${sectionId}/attendance-sheet?date=${day}`)
	const [marks, setMarks] = useState<Record<number, AttendanceStatus>>({})
	const [correcting, setCorrecting] = useState<number | null>(null)
	const act = useAction()
	useEffect(() => {
		if (!sheet.data) return
		const m: Record<number, AttendanceStatus> = {}
		for (const r of sheet.data.rows) m[r.student_id] = r.status ?? "present"
		setMarks(m)
	}, [sheet.data])

	const unsaved = useMemo(() => (sheet.data?.rows ?? []).filter((r) => r.record_id === null), [sheet.data])
	if (sheet.error) return <ErrorState message={sheet.error} requestId={sheet.requestId} onRetry={sheet.reload} />
	if (!sheet.data) return <LoadingState />
	const data = sheet.data
	if (data.rows.length === 0) return <EmptyState title="No students in this section" description="Students appear here once they are placed in the section." />

	// New marks go through the existing endpoint; saved rows change only via a correction.
	const save = () =>
		act.run(
			"save",
			async () => {
				const records = unsaved.map((r) => ({ student_id: r.student_id, status: marks[r.student_id] ?? "present" }))
				if (records.length === 0) return
				await api.post("/attendance/mark", { section_id: sectionId, date: day, records })
				sheet.reload()
				onChanged()
			},
			unsaved.length ? `Saved attendance for ${unsaved.length} student(s).` : undefined,
		)

	return (
		<Card
			title={`Attendance sheet - ${day}`}
			actions={<span className="text-sm text-slate-500 dark:text-slate-400">{data.marked}/{data.total} marked</span>}
		>
			<Table head={["Student", "Status", "History", ""]}>
				{data.rows.map((r) => (
					<tr key={r.student_id}>
						<td className="px-3 py-2">{r.full_name}</td>
						<td className="px-3 py-2">
							{r.record_id === null ? (
								<fieldset className="flex gap-2" aria-label={`Status for ${r.full_name}`}>
									{STATUSES.map((s) => (
										<label key={s} className="inline-flex items-center gap-1 text-xs">
											<input
												type="radio"
												name={`st-${r.student_id}`}
												checked={(marks[r.student_id] ?? "present") === s}
												onChange={() => setMarks((m) => ({ ...m, [r.student_id]: s }))}
											/>
											{s}
										</label>
									))}
								</fieldset>
							) : (
								<Badge tone={r.status === "absent" ? "red" : r.status === "late" ? "amber" : "green"}>{r.status}</Badge>
							)}
						</td>
						<td className="px-3 py-2 text-xs">{r.corrections ? `${r.corrections} correction(s)` : ""}</td>
						<td className="px-3 py-2">
							{r.record_id !== null ? (
								<button type="button" className={secondaryBtn} onClick={() => setCorrecting(correcting === r.record_id ? null : r.record_id)}>
									{correcting === r.record_id ? "Close" : "Correct"}
								</button>
							) : null}
						</td>
					</tr>
				))}
			</Table>
			{correcting !== null ? (
				<CorrectForm
					recordId={correcting}
					current={data.rows.find((x) => x.record_id === correcting)?.status ?? null}
					onDone={() => {
						setCorrecting(null)
						sheet.reload()
						onChanged()
						act.setSuccess("Correction saved. The old value is kept in the history.")
					}}
				/>
			) : null}
			{unsaved.length > 0 ? (
				<div className="mt-4">
					<button type="button" className={primaryBtn} disabled={act.busy !== null} onClick={save}>
						{act.busy === "save" ? "Saving…" : `Save ${unsaved.length} new mark(s)`}
					</button>
				</div>
			) : null}
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			{act.success ? <Notice kind="success">{act.success}</Notice> : null}
		</Card>
	)
}

function CorrectForm({ recordId, current, onDone }: { recordId: number; current: AttendanceStatus | null; onDone: () => void }) {
	const [status, setStatus] = useState<AttendanceStatus>(current === "present" ? "absent" : "present")
	const [reason, setReason] = useState("")
	const history = useApiResource<AttendanceCorrection[]>(`${API}/attendance/${recordId}/history`)
	const act = useAction()
	const problem = reasonProblem(reason) ?? (status === current ? "Choose a different status." : null)
	return (
		<div className="mt-4 rounded-xl border border-slate-200 p-4 dark:border-white/10">
			<h3 className="font-medium">Correct attendance (currently {current ?? "-"})</h3>
			<div className="mt-2 grid gap-3 sm:grid-cols-2">
				<Field label="New status">
					<select className={inputClass} value={status} onChange={(e) => setStatus(e.target.value as AttendanceStatus)}>
						{STATUSES.map((s) => (
							<option key={s} value={s}>
								{s}
							</option>
						))}
					</select>
				</Field>
				<Field label="Reason (kept in the audit history)">
					<input className={inputClass} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
				</Field>
			</div>
			<button
				type="button"
				className={`${primaryBtn} mt-3`}
				disabled={problem !== null || act.busy !== null}
				onClick={() => act.run("c", async () => {
					await api.post(`${API}/attendance/${recordId}/correct`, { status, reason: reason.trim() })
					onDone()
				})}
			>
				Save correction
			</button>
			{reason && problem ? <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">{problem}</p> : null}
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			<div className="mt-4 text-sm">
				<p className="font-medium">History</p>
				{history.data && history.data.length > 0 ? (
					<ul className="mt-1 space-y-1 text-xs text-slate-600 dark:text-slate-300">
						{history.data.map((h) => (
							<li key={h.id}>
								{fmtDateTime(h.corrected_at)}: {h.old_status} → {h.new_status} by {h.corrected_by_name ?? "unknown"} - {h.reason}
							</li>
						))}
					</ul>
				) : (
					<p className="text-xs text-slate-500 dark:text-slate-400">No corrections yet.</p>
				)}
			</div>
		</div>
	)
}

function Corrections({ sectionId }: { sectionId: number }) {
	const paged = usePaged<AttendanceCorrection>(`${API}/sections/${sectionId}/attendance/corrections`, 20)
	return (
		<Card title="Correction history for this section">
			{paged.error ? <Notice kind="error">{paged.error}</Notice> : null}
			{paged.rows.length === 0 && !paged.loading ? (
				<p className="text-sm text-slate-500 dark:text-slate-400">No corrections recorded.</p>
			) : (
				<Table head={["When", "Date", "Change", "By", "Reason"]}>
					{paged.rows.map((c) => (
						<tr key={c.id}>
							<td className="px-3 py-2 text-xs">{fmtDateTime(c.corrected_at)}</td>
							<td className="px-3 py-2 text-xs">{c.date}</td>
							<td className="px-3 py-2 text-xs">
								{c.old_status} → {c.new_status}
							</td>
							<td className="px-3 py-2 text-xs">{c.corrected_by_name ?? "-"}</td>
							<td className="px-3 py-2 text-xs">{c.reason}</td>
						</tr>
					))}
				</Table>
			)}
			<Pager paged={paged} limit={20} />
		</Card>
	)
}
