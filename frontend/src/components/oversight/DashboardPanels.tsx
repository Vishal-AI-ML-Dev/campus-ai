"use client"

// CA-10 principal (institute) and HOD (department) dashboards. Read-only views
// of the server's aggregates; the server enforces the scope on every request
// (an HOD asking for another department gets 404, the institute view 403).

import { useState } from "react"
import Link from "next/link"
import { useApiResource } from "@/lib/useApiResource"
import { Badge, Card, Table, td } from "@/components/institute-admin/ui"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, bandTone, num, pct, type Access } from "./oversightCore"
import type { DepartmentDashboard, DepartmentRow, PrincipalDashboard, Queues, Summary } from "./oversightApi"

function Stat({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
	return (
		<div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-slate-900">
			<div className="text-2xl font-bold">{value}</div>
			<div className="mt-1 text-xs text-slate-500 dark:text-slate-400">{label}</div>
			{hint ? <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">{hint}</div> : null}
		</div>
	)
}

function SummaryStats({ s }: { s: Summary }) {
	return (
		<div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
			<Stat label="Active students" value={s.students} />
			<Stat label="Average attendance" value={pct(s.avg_attendance_pct)} hint={`${s.below_threshold} below 75 %`} />
			<Stat label="Average CGPA (published)" value={num(s.avg_cgpa)} hint={`${s.students_with_results} with results`} />
			<Stat label="At risk" value={s.at_risk} hint={`${s.risk_high} high · ${s.risk_medium} medium`} />
		</div>
	)
}

function QueueStats({ q }: { q: Queues }) {
	return (
		<div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
			<Stat label="Leave / OD awaiting a decision" value={q.leave_pending} />
			<Stat label="Portfolio items awaiting verification" value={q.verifications_pending} />
			<Stat label="Open doubts" value={q.doubts_open} />
			{q.signups_pending !== null ? <Stat label="Sign-up requests" value={q.signups_pending} /> : null}
		</div>
	)
}

function Definitions({ defs }: { defs: Record<string, string> }) {
	const [open, setOpen] = useState(false)
	return (
		<div className="text-sm">
			<button type="button" className="text-indigo-600 underline dark:text-indigo-300" aria-expanded={open} onClick={() => setOpen(!open)}>
				{open ? "Hide definitions" : "How are these numbers calculated?"}
			</button>
			{open ? (
				<dl className="mt-2 space-y-2 text-slate-600 dark:text-slate-300">
					{Object.entries(defs).map(([k, v]) => (
						<div key={k}>
							<dt className="font-medium">{k.replace(/_/g, " ")}</dt>
							<dd>{v}</dd>
						</div>
					))}
				</dl>
			) : null}
		</div>
	)
}

export function DepartmentTable({ rows, linkable }: { rows: DepartmentRow[]; linkable: boolean }) {
	if (rows.length === 0) return <EmptyState title="No departments" description="No department is in your scope yet." />
	return (
		<Table head={["Department", "Sections", "Students", "Attendance", "Below 75 %", "CGPA", "Submissions", "At risk", "Placed"]}>
			{rows.map((d) => (
				<tr key={d.department_id} className="border-t border-slate-100 dark:border-white/5">
					<td className={td}>
						{linkable ? (
							<Link className="text-indigo-600 underline dark:text-indigo-300" href={`?tab=departments&department=${d.department_id}`}>
								{d.name}
							</Link>
						) : (
							d.name
						)}{" "}
						<span className="text-xs text-slate-500 dark:text-slate-400">{d.code}</span> {d.archived ? <Badge>archived</Badge> : null}
					</td>
					<td className={td}>{d.sections}</td>
					<td className={td}>{d.students}</td>
					<td className={td}>{pct(d.avg_attendance_pct)}</td>
					<td className={td}>{d.below_threshold}</td>
					<td className={td}>{num(d.avg_cgpa)}</td>
					<td className={td}>{pct(d.avg_submission_rate)}</td>
					<td className={td}>
						<Badge tone={d.risk_high ? "red" : d.risk_medium ? "amber" : "green"}>{d.at_risk}</Badge>
					</td>
					<td className={td}>
						{d.placed_students} <span className="text-xs text-slate-500 dark:text-slate-400">({pct(d.placement_rate)})</span>
					</td>
				</tr>
			))}
		</Table>
	)
}

export function InstitutePanel() {
	const r = useApiResource<PrincipalDashboard>(`${API}/principal/dashboard`)
	if (r.error) return <ErrorState message={r.error} requestId={r.requestId} onRetry={r.reload} />
	if (!r.data) return <LoadingState />
	const d = r.data
	return (
		<div className="space-y-6">
			<div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
				<Stat label="Departments" value={d.totals.departments} />
				<Stat label="Sections" value={d.totals.sections} />
				<Stat label="Active teachers" value={d.totals.teachers} />
				<Stat label="Placed students" value={d.placement.placed_students} hint={pct(d.placement.placement_rate)} />
			</div>
			<SummaryStats s={d.academics} />
			<Card title="Departments">
				<DepartmentTable rows={d.departments} linkable />
				{d.no_section.students > 0 ? (
					<p className="mt-3 text-sm text-slate-500 dark:text-slate-400">{d.no_section.students} active student(s) have no section yet and are not attributed to a department.</p>
				) : null}
			</Card>
			<Card title="Pending work">
				<QueueStats q={d.queues} />
			</Card>
			<Definitions defs={d.definitions} />
		</div>
	)
}

export function DepartmentsPanel({ access, selected }: { access: Access; selected: number | null }) {
	const list = useApiResource<DepartmentRow[]>(`${API}/departments`)
	const fallback = access.departments.length === 1 ? access.departments[0].id : null
	const id = selected ?? fallback
	if (list.error) return <ErrorState message={list.error} requestId={list.requestId} onRetry={list.reload} />
	if (!list.data) return <LoadingState />
	return (
		<div className="space-y-6">
			<Card title="Department analytics">
				<DepartmentTable rows={list.data} linkable />
			</Card>
			{id !== null ? <DepartmentDetail id={id} /> : <p className="text-sm text-slate-500 dark:text-slate-400">Choose a department to see its sections and students at risk.</p>}
		</div>
	)
}

function DepartmentDetail({ id }: { id: number }) {
	const r = useApiResource<DepartmentDashboard>(`${API}/departments/${id}/dashboard`)
	if (r.error) return <ErrorState message={r.error} requestId={r.requestId} onRetry={r.reload} />
	if (!r.data) return <LoadingState />
	const d = r.data
	return (
		<div className="space-y-6">
			<h2 className="text-lg font-semibold">
				{d.department.name} <span className="text-sm text-slate-500 dark:text-slate-400">{d.department.code}</span>
			</h2>
			<SummaryStats s={d.academics} />
			<Card title="Sections">
				{d.sections.length === 0 ? (
					<p className="text-sm text-slate-500 dark:text-slate-400">No sections.</p>
				) : (
					<Table head={["Section", "Year", "Students", "Attendance", "Below 75 %", "CGPA", "Submissions", "High", "Medium"]}>
						{d.sections.map((s) => (
							<tr key={s.section_id} className="border-t border-slate-100 dark:border-white/5">
								<td className={td}>{s.name}</td>
								<td className={td}>{num(s.year)}</td>
								<td className={td}>{s.students}</td>
								<td className={td}>{pct(s.avg_attendance_pct)}</td>
								<td className={td}>{s.below_threshold}</td>
								<td className={td}>{num(s.avg_cgpa)}</td>
								<td className={td}>{pct(s.avg_submission_rate)}</td>
								<td className={td}>{s.risk_high}</td>
								<td className={td}>{s.risk_medium}</td>
							</tr>
						))}
					</Table>
				)}
			</Card>
			<Card title="Students most at risk">
				{d.top_at_risk.length === 0 ? (
					<p className="text-sm text-slate-500 dark:text-slate-400">No student in this department is at medium or high risk.</p>
				) : (
					<ul className="space-y-2">
						{d.top_at_risk.map((s) => (
							<li key={s.student_id} className="rounded-xl border border-slate-200 p-3 dark:border-white/10">
								<div className="flex flex-wrap items-center gap-2">
									<span className="font-medium">{s.student_name}</span>
									<span className="text-xs text-slate-500 dark:text-slate-400">{s.section_name ?? "No section"}</span>
									<Badge tone={bandTone(s.band)}>
										{s.band} · {s.risk_score}
									</Badge>
								</div>
								{s.reasons.length ? <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{s.reasons.join(" · ")}</p> : null}
							</li>
						))}
					</ul>
				)}
			</Card>
			<Card title="Pending work">
				<QueueStats q={d.queues} />
			</Card>
		</div>
	)
}
