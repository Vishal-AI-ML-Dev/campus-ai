"use client"

// CA-04.15 institute exports (CSV / XLSX). The server scopes every export to
// this institute, validates the filters, caps the size and audits each
// download; contact emails are excluded unless explicitly requested.

import { useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { ErrorState, LoadingState } from "@/components/ui/states"
import { API, EXPORT_KINDS, exportPath, query, type ExportKind } from "./instituteAdminCore"
import type { AcademicYear, Batch, DepartmentRow, SectionRow } from "./instituteAdminApi"
import { Card, Field, Notice, inputClass, primaryBtn, useAction } from "./ui"

export default function ExportsPanel() {
	const depts = useApiResource<DepartmentRow[]>(`${API}/departments`)
	const batches = useApiResource<Batch[]>(`${API}/batches`)
	const years = useApiResource<AcademicYear[]>(`${API}/academic-years`)
	const [kind, setKind] = useState<ExportKind>("students")
	const [format, setFormat] = useState<"csv" | "xlsx">("xlsx")
	const [dept, setDept] = useState("")
	const [section, setSection] = useState("")
	const [batch, setBatch] = useState("")
	const [year, setYear] = useState("")
	const [includeEmail, setIncludeEmail] = useState(false)
	const sections = useApiResource<SectionRow[]>(dept ? `${API}/sections${query({ department_id: dept })}` : null)
	const action = useAction()
	const meta = EXPORT_KINDS.find((k) => k.id === kind)

	const lookupError = depts.error || batches.error || years.error
	if (lookupError) return <ErrorState message={lookupError} onRetry={() => { depts.reload(); batches.reload(); years.reload() }} />
	if (!depts.data || !batches.data || !years.data) return <LoadingState />

	async function download() {
		const path = exportPath(kind, format, {
			department_id: dept ? Number(dept) : null,
			section_id: section ? Number(section) : null,
			batch_id: batch ? Number(batch) : null,
			academic_year_id: year ? Number(year) : null,
			include_email: Boolean(meta?.personal && includeEmail),
		})
		await action.run(
			"download",
			async () => {
				const blob = await api.getBlob(path)
				const url = URL.createObjectURL(blob)
				const a = document.createElement("a")
				a.href = url
				a.download = `institute_${kind}_${new Date().toISOString().slice(0, 10)}.${format}`
				document.body.appendChild(a)
				a.click()
				a.remove()
				setTimeout(() => URL.revokeObjectURL(url), 1000)
			},
			"Export downloaded. The download has been recorded in the audit log.",
		)
	}

	return (
		<Card title="Export institute data">
			<div className="grid gap-3 sm:grid-cols-3">
				<Field label="What">
					<select className={inputClass} value={kind} onChange={(e) => setKind(e.target.value as ExportKind)}>
						{EXPORT_KINDS.map((k) => (
							<option key={k.id} value={k.id}>{k.label}</option>
						))}
					</select>
				</Field>
				<Field label="Format">
					<select className={inputClass} value={format} onChange={(e) => setFormat(e.target.value as "csv" | "xlsx")}>
						<option value="xlsx">Excel (.xlsx)</option>
						<option value="csv">CSV</option>
					</select>
				</Field>
				<Field label="Department">
					<select className={inputClass} value={dept} onChange={(e) => { setDept(e.target.value); setSection("") }}>
						<option value="">All</option>
						{depts.data.map((d) => (
							<option key={d.id} value={d.id}>{d.code}</option>
						))}
					</select>
				</Field>
				<Field label="Section">
					<select className={inputClass} value={section} disabled={!dept} onChange={(e) => setSection(e.target.value)}>
						<option value="">{dept ? "All" : "Choose a department first"}</option>
						{sections.data?.map((s) => (
							<option key={s.id} value={s.id}>{s.name}</option>
						))}
					</select>
				</Field>
				<Field label="Batch">
					<select className={inputClass} value={batch} onChange={(e) => setBatch(e.target.value)}>
						<option value="">All</option>
						{batches.data.map((b) => (
							<option key={b.id} value={b.id}>{b.name}</option>
						))}
					</select>
				</Field>
				<Field label="Academic year">
					<select className={inputClass} value={year} onChange={(e) => setYear(e.target.value)}>
						<option value="">All</option>
						{years.data.map((y) => (
							<option key={y.id} value={y.id}>{y.name}</option>
						))}
					</select>
				</Field>
			</div>
			{meta?.personal ? (
				<label className="mt-4 flex items-start gap-2 text-sm">
					<input type="checkbox" className="mt-1" checked={includeEmail} onChange={(e) => setIncludeEmail(e.target.checked)} />
					<span>
						Include email addresses.{" "}
						<span className="text-slate-500 dark:text-slate-400">Personal data: only include it when needed, and store the file securely.</span>
					</span>
				</label>
			) : null}
			<p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
				Up to 10,000 rows per export; narrow the filters for larger institutes. Passwords and other credentials are never exported.
			</p>
			<button type="button" className={`${primaryBtn} mt-4`} disabled={action.busy !== null} onClick={download}>
				{action.busy ? "Preparing..." : "Download"}
			</button>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
		</Card>
	)
}
