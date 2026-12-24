"use client"

// CA-04.12 enrolment + promotion and CA-04.13 graduation. Every bulk action
// is previewed first (dry_run) and can be confirmed only when every selected
// student is eligible; the server applies it all-or-nothing and never touches
// grades, attendance or submissions.

import { useMemo, useState } from "react"
import { api, ApiError } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, accountStatusLabel, canConfirmProgression, query } from "./instituteAdminCore"
import type { AcademicTerm, AcademicYear, Batch, Enrollment, ProgressionResult, ProgressionRun, SectionRow, StudentRow } from "./instituteAdminApi"
import { Badge, Card, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, td, useAction } from "./ui"

type Mode = "enroll" | "promote" | "graduate"
const MODES: { id: Mode; label: string }[] = [
	{ id: "enroll", label: "Enrol" },
	{ id: "promote", label: "Promote" },
	{ id: "graduate", label: "Graduate" },
]

export default function StudentsPanel() {
	const batches = useApiResource<Batch[]>(`${API}/batches`)
	const years = useApiResource<AcademicYear[]>(`${API}/academic-years`)
	const terms = useApiResource<AcademicTerm[]>(`${API}/academic-terms`)
	const [batchId, setBatchId] = useState("")
	const batch = batches.data?.find((b) => String(b.id) === batchId) ?? null
	const sections = useApiResource<SectionRow[]>(batch ? `${API}/sections${query({ department_id: batch.department_id, include_archived: false })}` : null)
	const [mode, setMode] = useState<Mode>("enroll")
	const [scope, setScope] = useState<"batch" | "selected">("selected")
	const [q, setQ] = useState("")
	const [listFilter, setListFilter] = useState("")
	const [selected, setSelected] = useState<Set<number>>(new Set())
	const [historyOf, setHistoryOf] = useState<StudentRow | null>(null)

	// Enrolment lists students without an active enrolment; promotion and
	// graduation list the batch's students.
	const studentsPath = useMemo(() => {
		if (!batch) return null
		const base = mode === "enroll"
			? { q: q.trim(), department_id: listFilter === "dept" ? batch.department_id : undefined, enrollment_status: listFilter === "dept" ? undefined : listFilter || "none" }
			: { q: q.trim(), batch_id: batch.id, enrollment_status: "active" }
		return `${API}/students${query({ ...base, limit: 200 })}`
	}, [batch, mode, q, listFilter])
	const students = useApiResource<StudentRow[]>(studentsPath)
	const runs = useApiResource<ProgressionRun[]>(`${API}/progression-runs${query({ batch_id: batch?.id, limit: 20 })}`)

	const lookupError = batches.error || years.error || terms.error
	if (lookupError) return <ErrorState message={lookupError} onRetry={() => { batches.reload(); years.reload(); terms.reload() }} />
	if (!batches.data || !years.data || !terms.data) return <LoadingState />

	const toggle = (id: number) => {
		const next = new Set(selected)
		if (next.has(id)) next.delete(id)
		else next.add(id)
		setSelected(next)
	}
	const allIds = students.data?.map((s) => s.id) ?? []
	const activeBatches = batches.data.filter((b) => b.status === "active")

	return (
		<div className="space-y-6">
			<Card title="Batch">
				{activeBatches.length === 0 ? (
					<EmptyState title="No active batches" description="Create a batch in the structure tab first." />
				) : (
					<div className="grid gap-3 sm:grid-cols-2">
						<Field label="Batch">
							<select className={inputClass} value={batchId} onChange={(e) => { setBatchId(e.target.value); setSelected(new Set()) }}>
								<option value="">Choose a batch...</option>
								{activeBatches.map((b) => (
									<option key={b.id} value={b.id}>{b.name} ({b.department_code}, {b.active_students} active)</option>
								))}
							</select>
						</Field>
						<Field label="Action">
							<div className="mt-1 flex gap-2" role="tablist" aria-label="Student action">
								{MODES.map((m) => (
									<button key={m.id} type="button" role="tab" aria-selected={mode === m.id} className={mode === m.id ? primaryBtn : secondaryBtn} onClick={() => { setMode(m.id); setSelected(new Set()) }}>
										{m.label}
									</button>
								))}
							</div>
						</Field>
					</div>
				)}
			</Card>

			{batch ? (
				<>
					<Card title={mode === "enroll" ? "Students to enrol" : `Active students of ${batch.name}`}>
						<div className="grid gap-3 sm:grid-cols-3">
							<Field label="Search">
								<input className={inputClass} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or email" />
							</Field>
							{mode === "enroll" ? (
								<Field label="Show">
									<select className={inputClass} value={listFilter} onChange={(e) => setListFilter(e.target.value)}>
										<option value="">Students never enrolled</option>
										<option value="dept">Students in this department&apos;s sections</option>
									</select>
								</Field>
							) : (
								<Field label="Apply to">
									<select className={inputClass} value={scope} onChange={(e) => setScope(e.target.value as "batch" | "selected")}>
										<option value="selected">Selected students</option>
										<option value="batch">Every active student of the batch in the chosen period</option>
									</select>
								</Field>
							)}
						</div>
						<div className="mt-4">
							{students.error ? (
								<ErrorState message={students.error} onRetry={students.reload} />
							) : students.loading && !students.data ? (
								<LoadingState />
							) : !students.data?.length ? (
								<EmptyState title="No students here" />
							) : (
								<>
									<div className="mb-2 flex gap-2 text-xs">
										<button type="button" className={secondaryBtn} onClick={() => setSelected(new Set(allIds))}>Select all shown ({allIds.length})</button>
										<button type="button" className={secondaryBtn} onClick={() => setSelected(new Set())}>Clear</button>
										<span className="self-center text-slate-500 dark:text-slate-400">{selected.size} selected</span>
									</div>
									<Table head={["", "Student", "Account", "Section", "Enrolment", ""]}>
										{students.data.map((s) => (
											<tr key={s.id}>
												<td className={td}>
													<input type="checkbox" aria-label={`Select ${s.full_name}`} checked={selected.has(s.id)} onChange={() => toggle(s.id)} />
												</td>
												<td className={td}>
													{s.full_name}
													<span className="block text-xs text-slate-500 dark:text-slate-400">{s.email}</span>
												</td>
												<td className={td}>{accountStatusLabel(s)}</td>
												<td className={td}>{s.section_name ?? "—"}</td>
												<td className={td}>
													{s.enrollment ? `${s.enrollment.academic_year_name} · year ${s.enrollment.year_of_study} · ${s.enrollment.status}` : "Not enrolled"}
												</td>
												<td className={td}>
													<button type="button" className={secondaryBtn} onClick={() => setHistoryOf(s)}>History</button>
												</td>
											</tr>
										))}
									</Table>
								</>
							)}
						</div>
					</Card>

					<ActionForm
						key={`${batch.id}-${mode}`}
						mode={mode}
						batch={batch}
						years={years.data}
						terms={terms.data}
						sections={sections.data ?? []}
						studentIds={mode !== "enroll" && scope === "batch" ? null : [...selected]}
						onDone={() => {
							setSelected(new Set())
							students.reload()
							runs.reload()
							batches.reload()
						}}
					/>

					{historyOf ? <StudentHistory key={historyOf.id} student={historyOf} onClose={() => setHistoryOf(null)} /> : null}

					<Card title="Recent promotions and graduations">
						{runs.error ? (
							<ErrorState message={runs.error} onRetry={runs.reload} />
						) : !runs.data ? (
							<LoadingState />
						) : runs.data.length === 0 ? (
							<EmptyState title="Nothing recorded for this batch yet" />
						) : (
							<Table head={["#", "Kind", "From", "To", "Students", "Effective", "By"]}>
								{runs.data.map((r) => (
									<tr key={r.id}>
										<td className={td}>{r.id}</td>
										<td className={td}><Badge tone={r.kind === "graduation" ? "green" : "indigo"}>{r.kind}</Badge></td>
										<td className={td}>{r.from_academic_year_name}</td>
										<td className={td}>{r.to_academic_year_name ?? "—"}</td>
										<td className={td}>{r.student_count}</td>
										<td className={td}>{r.effective_date}</td>
										<td className={td}>{r.performed_by_email ?? "—"}</td>
									</tr>
								))}
							</Table>
						)}
					</Card>
				</>
			) : null}
		</div>
	)
}

function ActionForm({
	mode,
	batch,
	years,
	terms,
	sections,
	studentIds,
	onDone,
}: {
	mode: Mode
	batch: Batch
	years: AcademicYear[]
	terms: AcademicTerm[]
	sections: SectionRow[]
	studentIds: number[] | null
	onDone: () => void
}) {
	const openYears = years.filter((y) => y.status !== "closed")
	const [f, setF] = useState({
		year: "", term: "", toYear: "", toTerm: "", section: "", yearOfStudy: "1", semester: "",
		increment: "1", date: "", note: "",
	})
	const [preview, setPreview] = useState<ProgressionResult | null>(null)
	const [previewKey, setPreviewKey] = useState("")
	const action = useAction()
	const termsOf = (yearId: string) => terms.filter((t) => String(t.academic_year_id) === yearId)
	const num = (v: string) => (v ? Number(v) : null)

	const body = (): Record<string, unknown> | string => {
		if (studentIds !== null && studentIds.length === 0) return "Select at least one student."
		if (!f.year) return mode === "promote" ? "Choose the current academic year." : "Choose the academic year."
		const ids = studentIds === null ? undefined : studentIds
		if (mode === "enroll") {
			return {
				batch_id: batch.id, academic_year_id: Number(f.year), academic_term_id: num(f.term), section_id: num(f.section),
				year_of_study: Number(f.yearOfStudy), semester_number: num(f.semester), student_ids: ids,
			}
		}
		if (mode === "promote") {
			if (!f.toYear) return "Choose the target academic year."
			return {
				batch_id: batch.id, from_academic_year_id: Number(f.year), from_academic_term_id: num(f.term),
				to_academic_year_id: Number(f.toYear), to_academic_term_id: num(f.toTerm), to_section_id: num(f.section),
				year_increment: Number(f.increment), to_semester_number: num(f.semester), effective_date: f.date || null,
				note: f.note.trim() || null, student_ids: ids,
			}
		}
		if (!f.date) return "Enter the graduation date."
		return { batch_id: batch.id, academic_year_id: Number(f.year), graduation_date: f.date, note: f.note.trim() || null, student_ids: ids }
	}
	const path = mode === "enroll" ? `${API}/enrollments` : mode === "promote" ? `${API}/promotions` : `${API}/graduations`
	const current = body()
	const currentKey = typeof current === "string" ? "" : JSON.stringify(current)
	// A preview is only valid for exactly the inputs it was made with.
	const previewValid = preview !== null && previewKey === currentKey

	async function runPreview() {
		if (typeof current === "string") return action.setError(current)
		await action.run("preview", async () => {
			const res = await api.post<ProgressionResult>(path, { ...current, dry_run: true })
			setPreview(res)
			setPreviewKey(currentKey)
		})
	}

	async function applyConfirmed() {
		if (typeof current === "string" || !previewValid) return
		const ok = await action.run("apply", async () => {
			try {
				const res = await api.post<ProgressionResult>(path, { ...current, dry_run: false })
				action.setSuccess(`${res.processed_count} student(s) ${mode === "enroll" ? "enrolled" : mode === "promote" ? "promoted" : "graduated"}.`)
			} catch (e) {
				setPreview(null)
				throw e instanceof ApiError ? e : new ApiError(500, "The operation failed; nothing was changed.")
			}
		})
		if (ok) {
			setPreview(null)
			onDone()
		}
	}

	const set = (k: keyof typeof f, v: string) => setF({ ...f, [k]: v })
	const verb = mode === "enroll" ? "Enrol" : mode === "promote" ? "Promote" : "Graduate"

	return (
		<Card title={`${verb} – ${batch.name}`}>
			<div className="grid gap-3 sm:grid-cols-3">
				<Field label={mode === "promote" ? "Current academic year" : "Academic year"}>
					<select className={inputClass} value={f.year} onChange={(e) => setF({ ...f, year: e.target.value, term: "" })}>
						<option value="">Choose...</option>
						{(mode === "enroll" ? openYears : years).map((y) => (
							<option key={y.id} value={y.id}>{y.name}{y.is_current ? " (current)" : ""}</option>
						))}
					</select>
				</Field>
				{mode !== "graduate" ? (
					<Field label={mode === "promote" ? "Current term (optional)" : "Term (optional)"}>
						<select className={inputClass} value={f.term} onChange={(e) => set("term", e.target.value)}>
							<option value="">Whole year</option>
							{termsOf(f.year).map((t) => (
								<option key={t.id} value={t.id}>{t.name}</option>
							))}
						</select>
					</Field>
				) : null}
				{mode === "promote" ? (
					<>
						<Field label="Promote to academic year">
							<select className={inputClass} value={f.toYear} onChange={(e) => setF({ ...f, toYear: e.target.value, toTerm: "" })}>
								<option value="">Choose...</option>
								{openYears.map((y) => (
									<option key={y.id} value={y.id}>{y.name}</option>
								))}
							</select>
						</Field>
						<Field label="Target term (optional)">
							<select className={inputClass} value={f.toTerm} onChange={(e) => set("toTerm", e.target.value)}>
								<option value="">Whole year</option>
								{termsOf(f.toYear).map((t) => (
									<option key={t.id} value={t.id}>{t.name}</option>
								))}
							</select>
						</Field>
						<Field label="Year of study">
							<select className={inputClass} value={f.increment} onChange={(e) => set("increment", e.target.value)}>
								<option value="1">Move up one year</option>
								<option value="0">Same year (next term)</option>
							</select>
						</Field>
					</>
				) : null}
				{mode !== "graduate" ? (
					<>
						<Field label={mode === "promote" ? "New section (optional)" : "Section (optional)"}>
							<select className={inputClass} value={f.section} onChange={(e) => set("section", e.target.value)}>
								<option value="">{mode === "promote" ? "Keep current section" : "No section"}</option>
								{sections.map((s) => (
									<option key={s.id} value={s.id}>{s.name}</option>
								))}
							</select>
						</Field>
						{mode === "enroll" ? (
							<Field label="Year of study">
								<select className={inputClass} value={f.yearOfStudy} onChange={(e) => set("yearOfStudy", e.target.value)}>
									{Array.from({ length: batch.program_years }, (_, i) => i + 1).map((n) => (
										<option key={n} value={n}>{n}</option>
									))}
								</select>
							</Field>
						) : null}
						<Field label="Semester number (optional)">
							<input className={inputClass} type="number" min={1} max={16} value={f.semester} onChange={(e) => set("semester", e.target.value)} />
						</Field>
					</>
				) : null}
				{mode !== "enroll" ? (
					<>
						<Field label={mode === "graduate" ? "Graduation date" : "Effective date (optional)"}>
							<input className={inputClass} type="date" value={f.date} onChange={(e) => set("date", e.target.value)} />
						</Field>
						<Field label="Note (optional)">
							<input className={inputClass} value={f.note} maxLength={300} onChange={(e) => set("note", e.target.value)} />
						</Field>
					</>
				) : null}
			</div>
			<p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
				{studentIds === null ? "Applies to every active student of the batch in the chosen period." : `Applies to ${studentIds.length} selected student(s).`}{" "}
				Grades, attendance and submissions are never changed.
				{mode === "graduate" ? " Graduated students keep their account, results and placement records." : ""}
			</p>
			<div className="mt-4 flex flex-wrap gap-2">
				<button type="button" className={secondaryBtn} disabled={action.busy !== null} onClick={runPreview}>
					{action.busy === "preview" ? "Checking..." : "Preview"}
				</button>
				<button type="button" className={primaryBtn} disabled={action.busy !== null || !previewValid || !canConfirmProgression(preview)} onClick={applyConfirmed}>
					{action.busy === "apply" ? "Working..." : `Confirm: ${verb.toLowerCase()} ${preview?.eligible.length ?? 0} student(s)`}
				</button>
			</div>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			{preview && !previewValid ? <p className="mt-3 text-xs text-amber-700 dark:text-amber-300">The inputs changed since the preview; preview again.</p> : null}
			{preview && previewValid ? (
				<div className="mt-4 grid gap-4 sm:grid-cols-2">
					<div>
						<h3 className="text-sm font-semibold text-emerald-700 dark:text-emerald-300">Eligible ({preview.eligible.length})</h3>
						<ul className="mt-1 max-h-48 overflow-auto text-sm">
							{preview.eligible.map((s) => (
								<li key={s.student_id}>
									{s.full_name ?? `#${s.student_id}`}
									{s.to_year_of_study ? <span className="text-xs text-slate-500 dark:text-slate-400"> {"→"} year {s.to_year_of_study}</span> : null}
								</li>
							))}
						</ul>
					</div>
					<div>
						<h3 className="text-sm font-semibold text-red-700 dark:text-red-300">Not eligible ({preview.ineligible.length})</h3>
						{preview.ineligible.length ? (
							<ul className="mt-1 max-h-48 overflow-auto text-sm">
								{preview.ineligible.map((s) => (
									<li key={s.student_id}>
										{s.full_name ?? `#${s.student_id}`}: <span className="text-slate-500 dark:text-slate-400">{s.reason}</span>
									</li>
								))}
							</ul>
						) : (
							<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">None.</p>
						)}
						{preview.ineligible.length ? (
							<p className="mt-2 text-xs text-slate-500 dark:text-slate-400">Nothing is applied while any selected student is ineligible. Deselect them or fix their records.</p>
						) : null}
					</div>
				</div>
			) : null}
		</Card>
	)
}

function StudentHistory({ student, onClose }: { student: StudentRow; onClose: () => void }) {
	const hist = useApiResource<Enrollment[]>(`${API}/students/${student.id}/enrollments`)
	return (
		<Card title={`Academic history: ${student.full_name}`} actions={<button type="button" className={secondaryBtn} onClick={onClose}>Close</button>}>
			{hist.error ? (
				<ErrorState message={hist.error} onRetry={hist.reload} />
			) : !hist.data ? (
				<LoadingState />
			) : hist.data.length === 0 ? (
				<EmptyState title="No enrolment history yet" />
			) : (
				<Table head={["Year", "Term", "Batch", "Section", "Year of study", "Status", "Dates"]}>
					{hist.data.map((e) => (
						<tr key={e.id}>
							<td className={td}>{e.academic_year_name}</td>
							<td className={td}>{e.academic_term_name ?? "—"}</td>
							<td className={td}>{e.batch_name}</td>
							<td className={td}>{e.section_name ?? "—"}</td>
							<td className={td}>{e.year_of_study}{e.semester_number ? ` (sem ${e.semester_number})` : ""}</td>
							<td className={td}>{e.status}{e.graduated_on ? ` on ${e.graduated_on}` : ""}</td>
							<td className={td}>{e.started_on ?? "?"} {"→"} {e.ended_on ?? "now"}</td>
						</tr>
					))}
				</Table>
			)}
		</Card>
	)
}
