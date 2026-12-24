"use client"

// CA-04.14 Institute reports: student strength, staff, department / batch /
// section / academic-year summaries and faculty allocation (live API data).

import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API } from "./instituteAdminCore"
import type { InstituteReport } from "./instituteAdminApi"
import { Badge, Card, Table, td } from "./ui"

const STUDENT_LABELS: Record<string, string> = {
	total: "Students",
	active: "Active",
	inactive: "Inactive",
	pending_approval: "Pending approval",
	without_section: "Without a section",
	currently_enrolled: "Currently enrolled",
	graduated: "Graduated",
}
const STAFF_LABELS: Record<string, string> = {
	admin: "Admins",
	tpo: "TPOs",
	teacher: "Teachers",
	recruiter: "Recruiters",
	active: "Active staff",
	inactive: "Inactive staff",
}

function Stats({ values, labels }: { values: Record<string, number>; labels: Record<string, string> }) {
	return (
		<dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
			{Object.entries(labels).map(([key, label]) => (
				<div key={key} className="rounded-xl border border-slate-200 p-3 dark:border-white/10">
					<dt className="text-xs text-slate-500 dark:text-slate-400">{label}</dt>
					<dd className="text-2xl font-semibold">{values[key] ?? 0}</dd>
				</div>
			))}
		</dl>
	)
}

export default function OverviewPanel() {
	const { data, loading, error, requestId, reload } = useApiResource<InstituteReport>(`${API}/reports/overview`)
	if (loading && !data) return <LoadingState message="Loading institute report..." />
	if (error) return <ErrorState message={error} requestId={requestId} onRetry={reload} />
	if (!data) return null
	return (
		<div className="space-y-6">
			<Card title="Student strength">
				<Stats values={data.students} labels={STUDENT_LABELS} />
			</Card>
			<Card title="Staff">
				<Stats values={data.staff} labels={STAFF_LABELS} />
			</Card>
			<Card title="Departments">
				{data.departments.length === 0 ? (
					<EmptyState title="No departments yet" description="Create departments in the structure tab." />
				) : (
					<Table head={["Code", "Department", "Sections", "Subjects", "Batches", "Students", "Teachers assigned"]}>
						{data.departments.map((d) => (
							<tr key={d.id}>
								<td className={td}>{d.code}</td>
								<td className={td}>
									{d.name} {d.archived ? <Badge tone="amber">Archived</Badge> : null}
								</td>
								<td className={td}>{d.sections}</td>
								<td className={td}>{d.subjects}</td>
								<td className={td}>{d.batches}</td>
								<td className={td}>{d.students}</td>
								<td className={td}>{d.teachers_assigned}</td>
							</tr>
						))}
					</Table>
				)}
			</Card>
			<Card title="Batches">
				{data.batches.length === 0 ? (
					<EmptyState title="No batches yet" />
				) : (
					<Table head={["Batch", "Dept", "Admitted", "Years", "Status", "Sections", "Active", "Graduated"]}>
						{data.batches.map((b) => (
							<tr key={b.id}>
								<td className={td}>{b.name}</td>
								<td className={td}>{b.department_code}</td>
								<td className={td}>{b.admission_year}</td>
								<td className={td}>{b.program_years}</td>
								<td className={td}>{b.status}</td>
								<td className={td}>{b.sections}</td>
								<td className={td}>{b.active_students}</td>
								<td className={td}>{b.graduated_students}</td>
							</tr>
						))}
					</Table>
				)}
			</Card>
			<Card title="Academic years">
				{data.academic_years.length === 0 ? (
					<EmptyState title="No academic years yet" />
				) : (
					<Table head={["Year", "Status", "Terms", "Active enrolments", "Promoted", "Graduated"]}>
						{data.academic_years.map((y) => (
							<tr key={y.id}>
								<td className={td}>
									{y.name} {y.is_current ? <Badge tone="indigo">Current</Badge> : null}
								</td>
								<td className={td}>{y.status}</td>
								<td className={td}>{y.terms}</td>
								<td className={td}>{y.active_enrollments}</td>
								<td className={td}>{y.promoted}</td>
								<td className={td}>{y.graduated}</td>
							</tr>
						))}
					</Table>
				)}
			</Card>
			<Card title="Sections">
				{data.sections.length === 0 ? (
					<EmptyState title="No sections yet" />
				) : (
					<>
						<Table head={["Section", "Dept", "Batch", "Year", "Students", "Faculty", "Class teacher"]}>
							{data.sections.map((s) => (
								<tr key={s.id}>
									<td className={td}>
										{s.name} {s.archived ? <Badge tone="amber">Archived</Badge> : null}
									</td>
									<td className={td}>{s.department_code}</td>
									<td className={td}>{s.batch_name ?? "—"}</td>
									<td className={td}>{s.academic_year_name ?? "—"}</td>
									<td className={td}>{s.students}</td>
									<td className={td}>{s.faculty}</td>
									<td className={td}>{s.class_teacher ?? "—"}</td>
								</tr>
							))}
						</Table>
						{data.sections_truncated ? (
							<p className="mt-2 text-xs text-slate-500 dark:text-slate-400">Showing the first 500 sections. Use the structure export for all of them.</p>
						) : null}
					</>
				)}
			</Card>
			<Card title="Faculty allocation">
				{data.faculty.length === 0 ? (
					<EmptyState title="No teachers yet" />
				) : (
					<Table head={["Teacher", "Status", "Subjects", "Sections", "Class teacher of"]}>
						{data.faculty.map((f) => (
							<tr key={f.teacher_id}>
								<td className={td}>{f.name}</td>
								<td className={td}>{f.is_active ? "Active" : <Badge tone="red">Inactive</Badge>}</td>
								<td className={td}>{f.subjects}</td>
								<td className={td}>{f.sections}</td>
								<td className={td}>{f.class_teacher_of}</td>
							</tr>
						))}
					</Table>
				)}
			</Card>
			<p className="text-xs text-slate-500 dark:text-slate-400">Generated {new Date(data.generated_at).toLocaleString()}.</p>
		</div>
	)
}
