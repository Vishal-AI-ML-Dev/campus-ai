"use client"

// CA-06.4 academic progress (published results only, semester-wise) and
// CA-06.5 attendance history (date-wise, filterable, paginated).

import { useState } from "react"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Card, Field, Table, inputClass, td } from "@/components/institute-admin/ui"
import { API, fmtDate, percent, query } from "./studentCore"
import type { AttendanceDay, AttendanceOverview, Progress } from "./studentApi"
import { Pager, Stat, ToneBadge, Unavailable, usePaged } from "./shared"

export function AcademicsPanel() {
	const res = useApiResource<Progress>(`${API}/progress`)
	if (res.error) return <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} />
	if (!res.data) return <LoadingState />
	const p = res.data
	return (
		<div className="space-y-4">
			<div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
				<Stat label="CGPA" value={p.cgpa ?? "—"} tone="indigo" />
				<Stat label="Credits (published)" value={p.total_credits} />
				<Stat label="Published subjects" value={p.published_subjects} />
			</div>
			<p className="text-xs text-slate-500 dark:text-slate-400">{p.note}</p>
			{p.semesters.length === 0 ? (
				<EmptyState title="No published results yet" description="Results appear here once your teachers publish them." />
			) : (
				p.semesters.map((s) => (
					<Card key={s.semester} title={`Semester ${s.semester}`} actions={<ToneBadge tone="indigo">SGPA {s.sgpa} · {s.credits} credits</ToneBadge>}>
						<Table head={["Code", "Subject", "Credits", "Marks", "%", "Grade point", "Published"]}>
							{s.results.map((r) => (
								<tr key={r.subject_id}>
									<td className={`${td} font-mono text-xs`}>{r.subject_code}</td>
									<td className={td}>{r.subject_name}</td>
									<td className={td}>{r.credits}</td>
									<td className={td}>
										{r.marks_obtained} / {r.max_marks}
									</td>
									<td className={td}>{percent(r.percentage)}</td>
									<td className={td}>{r.grade_point}</td>
									<td className={td}>{fmtDate(r.published_at)}</td>
								</tr>
							))}
						</Table>
					</Card>
				))
			)}
		</div>
	)
}

const STATUS_TONE = { present: "green", late: "amber", absent: "red" } as const

export function AttendancePanel() {
	const [from, setFrom] = useState("")
	const [to, setTo] = useState("")
	const [status, setStatus] = useState("")
	const range = query({ from, to })
	const invalid = from && to && to < from
	const overview = useApiResource<AttendanceOverview>(invalid ? null : `${API}/attendance/overview${range}`)
	const paged = usePaged<AttendanceDay>(invalid ? null : `${API}/attendance${query({ from, to, status })}`)
	const o = overview.data
	return (
		<div className="space-y-4">
			<Card title="Filter">
				<div className="grid gap-3 sm:grid-cols-3">
					<Field label="From">
						<input type="date" className={inputClass} value={from} onChange={(e) => setFrom(e.target.value)} />
					</Field>
					<Field label="To">
						<input type="date" className={inputClass} value={to} onChange={(e) => setTo(e.target.value)} />
					</Field>
					<Field label="Status">
						<select className={inputClass} value={status} onChange={(e) => setStatus(e.target.value)}>
							<option value="">All</option>
							<option value="present">Present</option>
							<option value="late">Late</option>
							<option value="absent">Absent</option>
						</select>
					</Field>
				</div>
				{invalid ? <p role="alert" className="mt-2 text-sm text-red-600 dark:text-red-300">The end date is before the start date.</p> : null}
			</Card>

			{overview.error ? (
				<ErrorState message={overview.error} requestId={overview.requestId} onRetry={overview.reload} />
			) : o ? (
				<>
					<div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
						<Stat label="Attendance" value={percent(o.percentage)} tone={o.percentage === null ? "slate" : o.percentage < o.threshold ? "red" : "green"}
							hint={o.percentage !== null && o.percentage < o.threshold ? `Below ${o.threshold}%` : undefined} />
						<Stat label="Present" value={o.present} tone="green" />
						<Stat label="Late (counted present)" value={o.late} tone="amber" />
						<Stat label="Absent" value={o.absent} tone="red" />
						<Stat label="Excused (approved leave/OD)" value={o.excused} />
					</div>
					<p className="text-xs text-slate-500 dark:text-slate-400">
						Percentage = (present + late) ÷ (days recorded − excused days).{" "}
						{o.raw_percentage !== null ? `Without leave/OD condonation: ${percent(o.raw_percentage)}.` : ""}
					</p>
					<Unavailable>{o.subject_wise_note}</Unavailable>
					{o.monthly.length > 0 ? (
						<Card title="By month">
							<Table head={["Month", "Present", "Late", "Absent", "Excused", "%"]}>
								{o.monthly.map((m) => (
									<tr key={m.month}>
										<td className={td}>{m.month}</td>
										<td className={td}>{m.present}</td>
										<td className={td}>{m.late}</td>
										<td className={td}>{m.absent}</td>
										<td className={td}>{m.excused}</td>
										<td className={td}>{percent(m.percentage)}</td>
									</tr>
								))}
							</Table>
						</Card>
					) : null}
				</>
			) : (
				<LoadingState />
			)}

			<Card title="Day by day">
				{paged.error ? (
					<ErrorState message={paged.error} onRetry={paged.reload} />
				) : paged.loading && paged.rows.length === 0 ? (
					<LoadingState />
				) : paged.rows.length === 0 ? (
					<EmptyState title="No attendance records" description="Nothing has been recorded for this filter." />
				) : (
					<>
						<Table head={["Date", "Status", "Section"]}>
							{paged.rows.map((d) => (
								<tr key={d.id}>
									<td className={td}>{fmtDate(d.date)}</td>
									<td className={td}>
										{d.condoned ? (
											<ToneBadge tone="slate">Excused (approved leave/OD)</ToneBadge>
										) : (
											<ToneBadge tone={STATUS_TONE[d.status as keyof typeof STATUS_TONE] ?? "slate"}>{d.status}</ToneBadge>
										)}
									</td>
									<td className={td}>{d.section_name ?? "—"}</td>
								</tr>
							))}
						</Table>
						<Pager paged={paged} />
					</>
				)}
			</Card>
		</div>
	)
}
