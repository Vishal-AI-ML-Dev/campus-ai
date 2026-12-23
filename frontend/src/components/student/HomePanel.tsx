"use client"

// CA-06.3 Student home: one request to GET /student/dashboard; every number is
// computed by the server from the student's own records. Nothing is invented:
// a value the server cannot compute (e.g. attendance with no records) shows "—".

import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Card } from "@/components/institute-admin/ui"
import { API, STUDENT_PATH, applicationTone, dueText, fmtDate, percent, severityTone, stateTone } from "./studentCore"
import type { Dashboard } from "./studentApi"
import { AppLink, Stat, ToneBadge } from "./shared"

const tab = (id: string) => `${STUDENT_PATH}?tab=${id}`

export default function HomePanel({ hideWhenOff = false }: { hideWhenOff?: boolean }) {
	const res = useApiResource<Dashboard>(`${API}/dashboard`)
	if (res.error) {
		if (hideWhenOff && res.error === "Not Found") return null
		return <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} />
	}
	if (!res.data) return <LoadingState />
	const d = res.data
	const att = d.attendance
	const attTone = att.percentage === null ? "slate" : att.percentage < att.threshold ? "red" : "green"
	const c = d.assignments.counts
	const completion = d.portfolio.completion
	return (
		<div className="space-y-6">
			<div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
				<Stat label="Attendance" value={percent(att.percentage)} tone={attTone}
					hint={att.total ? `${att.present + att.late}/${att.total - att.excused} days` : "No attendance recorded yet"} />
				<Stat label="CGPA (published)" value={d.academic.cgpa ?? "—"} tone="indigo"
					hint={d.academic.published_subjects ? `${d.academic.published_subjects} subjects` : "No published results yet"} />
				<Stat label="Assignments to do" value={c.pending ?? 0} tone={(c.overdue ?? 0) > 0 ? "red" : "amber"}
					hint={(c.overdue ?? 0) > 0 ? `${c.overdue} overdue` : undefined} />
				<Stat label="Awaiting review" value={c.submitted ?? 0} />
				<Stat label="Unread notifications" value={d.notifications.unread} tone={d.notifications.unread ? "indigo" : "slate"} />
				<Stat label="Portfolio" value={`${completion.done}/${completion.total}`} hint="profile checklist" tone="green" />
			</div>

			{d.reminders.length > 0 ? (
				<Card title="Reminders">
					<ul className="space-y-2">
						{d.reminders.map((r) => (
							<li key={r.key} className="flex flex-wrap items-center gap-2 text-sm">
								<ToneBadge tone={severityTone(r.severity)}>{r.kind.replaceAll("_", " ")}</ToneBadge>
								<AppLink href={r.link}>{r.title}</AppLink>
								{r.detail ? <span className="text-slate-500 dark:text-slate-400">· {r.detail}</span> : null}
							</li>
						))}
					</ul>
				</Card>
			) : null}

			<div className="grid gap-4 lg:grid-cols-2">
				<Card title="Upcoming work" actions={<AppLink href={tab("assignments")}>All assignments</AppLink>}>
					{d.assignments.upcoming.length === 0 ? (
						<p className="text-sm text-slate-500 dark:text-slate-400">Nothing due right now.</p>
					) : (
						<ul className="divide-y divide-slate-100 dark:divide-white/5">
							{d.assignments.upcoming.map((a) => (
								<li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
									<span>
										<span className="font-medium">{a.title}</span>
										{a.subject_name ? <span className="text-slate-500 dark:text-slate-400"> · {a.subject_name}</span> : null}
									</span>
									<span className="flex items-center gap-2">
										<span className="text-xs text-slate-500 dark:text-slate-400">{dueText(a.due_date)}</span>
										<ToneBadge tone={stateTone(a.state)}>{a.state_label}</ToneBadge>
									</span>
								</li>
							))}
						</ul>
					)}
				</Card>

				<Card title="Recent grades" actions={<AppLink href={tab("grades")}>All grades</AppLink>}>
					{d.recent_grades.length === 0 ? (
						<p className="text-sm text-slate-500 dark:text-slate-400">No graded work yet.</p>
					) : (
						<ul className="divide-y divide-slate-100 dark:divide-white/5">
							{d.recent_grades.map((g) => (
								<li key={g.submission_id} className="py-2 text-sm">
									<div className="flex flex-wrap justify-between gap-2">
										<span className="font-medium">{g.assignment_title}</span>
										<span className="font-semibold">
											{g.marks} / {g.max_marks}
										</span>
									</div>
									{g.feedback ? <p className="mt-0.5 line-clamp-2 text-slate-500 dark:text-slate-400">{g.feedback}</p> : null}
								</li>
							))}
						</ul>
					)}
				</Card>

				{/* The Overview (hideWhenOff) already shows the announcements feed below. */}
				{hideWhenOff ? null : <Card title="Announcements">
					{d.announcements.length === 0 ? (
						<p className="text-sm text-slate-500 dark:text-slate-400">No announcements for you.</p>
					) : (
						<ul className="space-y-3">
							{d.announcements.map((a) => (
								<li key={a.id} className="text-sm">
									<div className="flex flex-wrap items-center gap-2">
										<span className="font-medium">{a.title}</span>
										{a.section_only ? <ToneBadge tone="indigo">Your section</ToneBadge> : null}
										<span className="text-xs text-slate-500 dark:text-slate-400">{fmtDate(a.created_at)}</span>
									</div>
									<p className="mt-0.5 line-clamp-3 whitespace-pre-wrap text-slate-600 dark:text-slate-300">{a.body}</p>
								</li>
							))}
						</ul>
					)}
				</Card>}

				<Card title="Leave & placement">
					<dl className="grid grid-cols-2 gap-3 text-sm">
						<div>
							<dt className="text-xs text-slate-500 dark:text-slate-400">Leave / OD</dt>
							<dd>
								{d.leave.pending} pending · {d.leave.approved} approved · {d.leave.rejected} rejected
							</dd>
							{d.leave.latest ? (
								<dd className="mt-1 text-xs text-slate-500 dark:text-slate-400">
									Latest: {d.leave.latest.title} ({d.leave.latest.status})
								</dd>
							) : null}
							<dd className="mt-1"><AppLink href={tab("leave")}>View requests</AppLink></dd>
						</div>
						<div>
							<dt className="text-xs text-slate-500 dark:text-slate-400">Placement</dt>
							<dd>{d.placement.applications} application(s) · {d.placement.open_offers} open offer(s)</dd>
							<dd className="mt-1 flex flex-wrap gap-1">
								{Object.entries(d.placement.counts).map(([s, n]) => (
									<ToneBadge key={s} tone={applicationTone(s)}>
										{s} {n}
									</ToneBadge>
								))}
							</dd>
							{d.placement.final_placement ? (
								<dd className="mt-1 text-xs text-emerald-700 dark:text-emerald-300">
									Placed: {d.placement.final_placement.role_title} at {d.placement.final_placement.company_name}
								</dd>
							) : null}
							<dd className="mt-1"><AppLink href={tab("placement")}>Track applications</AppLink></dd>
						</div>
					</dl>
				</Card>
			</div>

			{d.academic.section === null ? (
				<EmptyState title="You are not in a section yet" description="Assignments, materials and attendance appear once your institute assigns you to a section." />
			) : null}
		</div>
	)
}
