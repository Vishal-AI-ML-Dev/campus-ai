"use client"

// CA-05.2 Teacher workspace: real numbers for the caller's assigned classes.

import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Badge, Card, Table } from "@/components/institute-admin/ui"
import { API, localDateISO, query, weekdayMon0 } from "./classroomCore"
import type { Workspace } from "./classroomApi"
import { classLabel, fmtDateTime } from "./shared"

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

function Stat({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
	return (
		<div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-slate-900">
			<p className="text-xs uppercase tracking-wide text-slate-500 dark:text-slate-400">{label}</p>
			<p className="mt-1 text-2xl font-semibold">{value}</p>
			{hint ? <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{hint}</p> : null}
		</div>
	)
}

export default function WorkspacePanel() {
	const now = new Date()
	const ws = useApiResource<Workspace>(`${API}/workspace${query({ on_date: localDateISO(now), day_of_week: weekdayMon0(now) })}`)
	if (ws.error) return <ErrorState message={ws.error} requestId={ws.requestId} onRetry={ws.reload} />
	if (!ws.data) return <LoadingState />
	const w = ws.data
	if (w.class_count === 0) {
		return (
			<EmptyState
				title="No classes assigned yet"
				description="An institute administrator assigns teachers to sections and subjects in the Institute Control Center. Your classes appear here once assigned."
			/>
		)
	}
	return (
		<div className="space-y-4">
			<div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
				<Stat label="Classes" value={w.class_count} hint={`${w.subject_count} subject(s)`} />
				<Stat label="Students" value={w.student_count} />
				<Stat label="Awaiting grading" value={w.pending_grading} hint={`${w.active_assignments} active assignment(s)`} />
				<Stat label="Attendance today" value={`${w.attendance_today_marked}/${w.attendance_today_total}`} hint={`${w.pending_leave} pending leave/OD`} />
			</div>

			<div className="grid gap-4 lg:grid-cols-2">
				<Card title={`Today's classes (${DAYS[weekdayMon0(now)]})`}>
					{w.todays_classes.length === 0 ? (
						<p className="text-sm text-slate-500 dark:text-slate-400">No timetable slots for you today.</p>
					) : (
						<ul className="divide-y divide-slate-100 text-sm dark:divide-white/5">
							{w.todays_classes.map((s) => (
								<li key={s.id} className="flex flex-wrap justify-between gap-2 py-2">
									<span>
										{s.start_time}-{s.end_time} · {s.section_name ?? `Section ${s.section_id}`}
										{s.subject_code ? ` · ${s.subject_code}` : ""}
									</span>
									<span className="text-slate-500 dark:text-slate-400">{s.room ?? ""}</span>
								</li>
							))}
						</ul>
					)}
				</Card>
				<Card title="Upcoming deadlines (7 days)">
					{w.upcoming_deadlines.length === 0 ? (
						<p className="text-sm text-slate-500 dark:text-slate-400">Nothing due in the next week.</p>
					) : (
						<ul className="divide-y divide-slate-100 text-sm dark:divide-white/5">
							{w.upcoming_deadlines.map((d) => (
								<li key={d.assignment_id} className="flex flex-wrap justify-between gap-2 py-2">
									<span>{d.title}</span>
									<span className="text-slate-500 dark:text-slate-400">
										{fmtDateTime(d.due_date)} · {d.submitted}/{d.roster} submitted
									</span>
								</li>
							))}
						</ul>
					)}
				</Card>
			</div>

			<Card title="My classes">
				<Table head={["Section", "Subjects", "Students", "Role"]}>
					{w.classes.map((c) => (
						<tr key={c.section_id}>
							<td className="px-3 py-2">{classLabel(c)}</td>
							<td className="px-3 py-2">{c.subjects.map((s) => s.code).join(", ") || "-"}</td>
							<td className="px-3 py-2">{c.student_count}</td>
							<td className="px-3 py-2">{c.is_class_teacher ? <Badge tone="indigo">Class teacher</Badge> : null}</td>
						</tr>
					))}
				</Table>
			</Card>

			<Card title="Recent classroom activity">
				{w.recent_activity.length === 0 ? (
					<p className="text-sm text-slate-500 dark:text-slate-400">No submissions yet.</p>
				) : (
					<ul className="divide-y divide-slate-100 text-sm dark:divide-white/5">
						{w.recent_activity.map((a, i) => (
							<li key={`${a.submission_id}-${i}`} className="flex flex-wrap justify-between gap-2 py-2">
								<span>
									{a.summary}{" "}
									{a.kind === "late_submission" ? <Badge tone="amber">late</Badge> : a.kind === "graded" ? <Badge tone="green">graded</Badge> : null}
								</span>
								<span className="text-slate-500 dark:text-slate-400">{fmtDateTime(a.at)}</span>
							</li>
						))}
					</ul>
				)}
			</Card>
		</div>
	)
}
