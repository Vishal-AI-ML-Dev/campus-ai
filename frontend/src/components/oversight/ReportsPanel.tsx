"use client"

// CA-10 attendance and performance reports with CSV/XLSX export. The export
// uses exactly the report's filters; the server applies the same scope to both
// (HOD: own departments only), caps the size and audits every download.

import { useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { Card, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, td, useAction } from "@/components/institute-admin/ui"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import {
	API,
	PAGE_SIZE,
	cellText,
	dateRangeProblem,
	exportPath,
	query,
	reportPath,
	type Access,
	type ReportFilters,
	type ReportGroup,
	type ReportKind,
} from "./oversightCore"
import type { Report, SectionOption } from "./oversightApi"

export async function downloadFile(path: string, filename: string): Promise<void> {
	const blob = await api.getBlob(path)
	const url = URL.createObjectURL(blob)
	const a = document.createElement("a")
	a.href = url
	a.download = filename
	document.body.appendChild(a)
	a.click()
	a.remove()
	setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export default function ReportsPanel({ access }: { access: Access }) {
	const [kind, setKind] = useState<ReportKind>("attendance")
	const [group, setGroup] = useState<ReportGroup>("student")
	const [dept, setDept] = useState("")
	const [section, setSection] = useState("")
	const [from, setFrom] = useState("")
	const [to, setTo] = useState("")
	const [band, setBand] = useState("")
	const [below, setBelow] = useState(false)
	const [q, setQ] = useState("")
	const [offset, setOffset] = useState(0)
	const sections = useApiResource<SectionOption[]>(`${API}/sections${query({ department_id: dept || null })}`)
	const action = useAction()

	const filters: ReportFilters = {
		department_id: dept ? Number(dept) : null,
		section_id: section ? Number(section) : null,
		date_from: from || null,
		date_to: to || null,
		group,
		band: band ? (band as ReportFilters["band"]) : null,
		below_threshold: below,
		q,
	}
	const rangeProblem = kind === "attendance" ? dateRangeProblem(from, to) : null
	const report = useApiResource<Report>(rangeProblem ? null : reportPath(kind, filters, { limit: PAGE_SIZE, offset }))
	const reset = <T,>(set: (v: T) => void) => (v: T) => {
		set(v)
		setOffset(0)
	}

	async function download(format: "csv" | "xlsx") {
		await action.run(
			`export-${format}`,
			() => downloadFile(exportPath(kind, filters, format), `${kind}_${group}_report_${new Date().toISOString().slice(0, 10)}.${format}`),
			"Report downloaded. The download has been recorded in the audit log.",
		)
	}

	return (
		<div className="space-y-6">
			<Card title="Report">
				<div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
					<Field label="Report">
						<select className={inputClass} value={kind} onChange={(e) => reset(setKind)(e.target.value as ReportKind)}>
							<option value="attendance">Attendance</option>
							<option value="performance">Performance (CGPA, submissions, risk)</option>
						</select>
					</Field>
					<Field label="Group by">
						<select className={inputClass} value={group} onChange={(e) => reset(setGroup)(e.target.value as ReportGroup)}>
							<option value="student">Student</option>
							<option value="section">Section</option>
							<option value="department">Department</option>
						</select>
					</Field>
					<Field label="Department">
						<select
							className={inputClass}
							value={dept}
							onChange={(e) => {
								setSection("")
								reset(setDept)(e.target.value)
							}}
						>
							<option value="">{access.institute_wide ? "All departments" : "All my departments"}</option>
							{access.departments.map((d) => (
								<option key={d.id} value={d.id}>
									{d.name}
								</option>
							))}
						</select>
					</Field>
					<Field label="Section">
						<select className={inputClass} value={section} onChange={(e) => reset(setSection)(e.target.value)}>
							<option value="">All sections</option>
							{(sections.data ?? []).map((s) => (
								<option key={s.id} value={s.id}>
									{s.name}
								</option>
							))}
						</select>
					</Field>
					{kind === "attendance" ? (
						<>
							<Field label="From">
								<input type="date" className={inputClass} value={from} onChange={(e) => reset(setFrom)(e.target.value)} />
							</Field>
							<Field label="To">
								<input type="date" className={inputClass} value={to} onChange={(e) => reset(setTo)(e.target.value)} />
							</Field>
						</>
					) : null}
					{group === "student" ? (
						<Field label="Search student" hint="Name or e-mail">
							<input className={inputClass} value={q} maxLength={100} onChange={(e) => reset(setQ)(e.target.value)} />
						</Field>
					) : null}
					{group === "student" && kind === "performance" ? (
						<Field label="Risk band">
							<select className={inputClass} value={band} onChange={(e) => reset(setBand)(e.target.value)}>
								<option value="">Any</option>
								<option value="high">High</option>
								<option value="medium">Medium</option>
								<option value="low">Low</option>
							</select>
						</Field>
					) : null}
					{group === "student" && kind === "attendance" ? (
						<label className="mt-6 flex items-center gap-2 text-sm">
							<input type="checkbox" checked={below} onChange={(e) => reset(setBelow)(e.target.checked)} /> Only below 75 %
						</label>
					) : null}
				</div>
				<div className="mt-4 flex flex-wrap gap-2">
					<button type="button" className={primaryBtn} disabled={action.busy !== null || Boolean(rangeProblem)} onClick={() => download("xlsx")}>
						Export XLSX
					</button>
					<button type="button" className={secondaryBtn} disabled={action.busy !== null || Boolean(rangeProblem)} onClick={() => download("csv")}>
						Export CSV
					</button>
				</div>
				{rangeProblem ? <Notice kind="error">{rangeProblem}</Notice> : null}
				{action.error ? <Notice kind="error">{action.error}</Notice> : null}
				{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			</Card>
			<ReportTable report={report.data} loading={report.loading} error={report.error} requestId={report.requestId} reload={report.reload} offset={offset} setOffset={setOffset} />
		</div>
	)
}

function ReportTable({
	report,
	loading,
	error,
	requestId,
	reload,
	offset,
	setOffset,
}: {
	report: Report | null
	loading: boolean
	error: string | null
	requestId?: string
	reload: () => void
	offset: number
	setOffset: (n: number) => void
}) {
	if (error) return <ErrorState message={error} requestId={requestId} onRetry={reload} />
	if (!report) return loading ? <LoadingState /> : null
	if (report.total === 0) return <EmptyState title="No rows" description="Nothing matches these filters." />
	const last = Math.min(offset + PAGE_SIZE, report.total)
	return (
		<Card title={`${report.total} row(s)`}>
			<Table head={report.header}>
				{report.rows.map((row, i) => (
					<tr key={`${offset}-${i}`} className="border-t border-slate-100 dark:border-white/5">
						{row.map((cell, j) => (
							<td key={j} className={td}>
								{cellText(cell)}
							</td>
						))}
					</tr>
				))}
			</Table>
			<div className="mt-3 flex items-center gap-3 text-sm">
				<button type="button" className={secondaryBtn} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
					Previous
				</button>
				<span>
					{offset + 1}–{last} of {report.total}
				</span>
				<button type="button" className={secondaryBtn} disabled={last >= report.total} onClick={() => setOffset(offset + PAGE_SIZE)}>
					Next
				</button>
			</div>
		</Card>
	)
}
