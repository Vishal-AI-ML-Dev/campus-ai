"use client"

// CA-05.15 Classroom reports for the caller's own sections: attendance summary,
// assignment submission / late / grading status, and the grading queue.
// Institution-wide analytics belong to CA-10.

import { useEffect, useState } from "react"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Badge, Card, Field, Notice, Table, inputClass } from "@/components/institute-admin/ui"
import { API, percent, query } from "./classroomCore"
import type { AssignmentReportRow, AttendanceReportRow, GradingQueueRow } from "./classroomApi"
import { Pager, SectionSelect, fmtDateTime, useClasses, usePaged } from "./shared"

export default function ReportsPanel() {
	const classes = useClasses()
	const [sectionId, setSectionId] = useState<number | null>(null)
	const [from, setFrom] = useState("")
	const [to, setTo] = useState("")
	useEffect(() => {
		if (sectionId === null && classes.data && classes.data.length > 0) setSectionId(classes.data[0].section_id)
	}, [classes.data, sectionId])
	const rangeBad = Boolean(from && to && to < from)
	const attendance = usePaged<AttendanceReportRow>(
		sectionId && !rangeBad ? `${API}/reports/attendance${query({ section_id: sectionId, date_from: from, date_to: to })}` : null,
	)
	const assignments = usePaged<AssignmentReportRow>(sectionId ? `${API}/reports/assignments${query({ section_id: sectionId })}` : null, 20)
	const queue = usePaged<GradingQueueRow>(`${API}/reports/grading-queue${query({ section_id: sectionId })}`, 20)

	if (classes.error) return <ErrorState message={classes.error} onRetry={classes.reload} />
	if (!classes.data) return <LoadingState />
	if (classes.data.length === 0) return <EmptyState title="No classes assigned" description="Reports cover the sections you are assigned to." />
	return (
		<div className="space-y-4">
			<Card>
				<div className="grid gap-3 sm:grid-cols-3">
					<SectionSelect classes={classes.data} value={sectionId} onChange={setSectionId} />
					<Field label="Attendance from">
						<input type="date" className={inputClass} value={from} onChange={(e) => setFrom(e.target.value)} />
					</Field>
					<Field label="Attendance to">
						<input type="date" className={inputClass} value={to} onChange={(e) => setTo(e.target.value)} />
					</Field>
				</div>
				{rangeBad ? <Notice kind="error">The end date must be on or after the start date.</Notice> : null}
			</Card>

			<Card title="Attendance summary">
				{attendance.error ? <Notice kind="error">{attendance.error}</Notice> : null}
				<Table head={["Student", "Present", "Late", "Absent", "Total", "Attendance"]}>
					{attendance.rows.map((r) => (
						<tr key={r.student_id}>
							<td className="px-3 py-2">{r.full_name}</td>
							<td className="px-3 py-2">{r.present}</td>
							<td className="px-3 py-2">{r.late}</td>
							<td className="px-3 py-2">{r.absent}</td>
							<td className="px-3 py-2">{r.total}</td>
							<td className="px-3 py-2">
								{r.total ? <Badge tone={r.percentage >= 75 ? "green" : r.percentage >= 60 ? "amber" : "red"}>{r.percentage}%</Badge> : "-"}
							</td>
						</tr>
					))}
				</Table>
				<p className="mt-2 text-xs text-slate-500 dark:text-slate-400">Raw marks; approved leave/OD condonation is applied on each student&apos;s own summary.</p>
				<Pager paged={attendance} />
			</Card>

			<Card title="Assignment status">
				{assignments.error ? <Notice kind="error">{assignments.error}</Notice> : null}
				<Table head={["Assignment", "Due", "Submitted", "Late", "Graded", "Awaiting", "Missing"]}>
					{assignments.rows.map((r) => (
						<tr key={r.assignment_id}>
							<td className="px-3 py-2">
								{r.title} <Badge>{r.status}</Badge>
							</td>
							<td className="px-3 py-2 text-xs">{fmtDateTime(r.due_date)}</td>
							<td className="px-3 py-2">
								{r.submitted}/{r.roster} ({percent(r.submitted, r.roster)})
							</td>
							<td className="px-3 py-2">{r.late}</td>
							<td className="px-3 py-2">{r.graded}</td>
							<td className="px-3 py-2">{r.awaiting_grading}</td>
							<td className="px-3 py-2">{r.not_submitted}</td>
						</tr>
					))}
				</Table>
				<Pager paged={assignments} limit={20} />
			</Card>

			<Card title="Grading queue (oldest first)">
				{queue.error ? <Notice kind="error">{queue.error}</Notice> : null}
				{queue.rows.length === 0 && !queue.loading ? (
					<p className="text-sm text-slate-500 dark:text-slate-400">Nothing waiting to be graded.</p>
				) : (
					<Table head={["Student", "Assignment", "Submitted", ""]}>
						{queue.rows.map((r) => (
							<tr key={r.submission_id}>
								<td className="px-3 py-2">{r.student_name ?? `#${r.student_id}`}</td>
								<td className="px-3 py-2">{r.assignment_title}</td>
								<td className="px-3 py-2 text-xs">{fmtDateTime(r.submitted_at)}</td>
								<td className="px-3 py-2">
									{r.is_late ? <Badge tone="amber">late</Badge> : null}
									{r.revision_no > 1 ? <Badge tone="indigo">resubmitted</Badge> : null}
								</td>
							</tr>
						))}
					</Table>
				)}
				<Pager paged={queue} limit={20} />
			</Card>
		</div>
	)
}
