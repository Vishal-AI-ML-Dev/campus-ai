/**
 * Campus AI - Teacher Gradebook.
 *
 * Place this file at: src/app/dashboard/gradebook/page.tsx
 *
 * Two tabs:
 *   - Subjects: create a subject (department + name + code + credits + semester)
 *     and browse the existing subject list.
 *   - Enter Marks: pick a subject, pick a section roster -> student, enter the
 *     marks, and save. The grade point is derived on the backend. Below the
 *     form you can see all results already recorded for the chosen subject.
 *
 * Backend endpoints:
 *   GET  /admin/departments                  -> [{ id, name, code }]
 *   GET  /admin/departments/{id}/sections     -> [{ id, name, year, department_id }]
 *   GET  /people/students?section_id={id}     -> [{ id, full_name, email, role, ... }]
 *   GET  /academics/subjects                  -> [{ id, name, code, credits, semester, department_id }]
 *   POST /academics/subjects                  body SubjectCreate
 *   POST /academics/results                   body { student_id, subject_id, marks_obtained, max_marks }
 *   GET  /academics/subjects/{id}/results      -> [{ id, student_id, subject_id, marks_obtained, max_marks, grade_point }]
 */

"use client"

import { useCallback, useEffect, useId, useState } from "react"
import { api, ApiError } from "@/lib/api"
import { describeApiError, type DescribedApiError } from "@/lib/apiErrors"
import { LoadFailure } from "@/components/ui/states"

type Department = { id: number; name: string; code: string }
type Section = {
	id: number
	name: string
	year: number | null
	department_id: number
}
type Student = { id: number; full_name: string; email: string }
type Subject = {
	id: number
	name: string
	code: string
	credits: number
	semester: number
	department_id: number
}
type PickError = { failure: DescribedApiError; what: "sections" | "roster" }

type Result = {
	id: number
	student_id: number
	subject_id: number
	marks_obtained: number
	max_marks: number
	grade_point: number
}

function gradeColor(gp: number): string {
	if (gp >= 8) return "text-emerald-700 dark:text-emerald-300"
	if (gp >= 6) return "text-amber-700 dark:text-amber-300"
	return "text-red-700 dark:text-red-300"
}

const inputClass =
	"mt-1 w-full rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-3 py-2 text-sm outline-none focus:border-indigo-400"

export default function GradebookPage() {
	const [tab, setTab] = useState<"subjects" | "marks">("subjects")
	const [departments, setDepartments] = useState<Department[]>([])
	const [subjects, setSubjects] = useState<Subject[]>([])
	const [studentNames, setStudentNames] = useState<Record<number, string>>({})
	const [subjectsError, setSubjectsError] = useState<DescribedApiError | null>(null)
	const [departmentsError, setDepartmentsError] = useState<DescribedApiError | null>(null)

	const loadSubjects = useCallback(async () => {
		try {
			setSubjects(await api.get<Subject[]>("/academics/subjects"))
			setSubjectsError(null)
		} catch (err) {
			setSubjectsError(describeApiError(err, "We couldn't load the subjects."))
		}
	}, [])

	const loadDepartments = useCallback(() => {
		setDepartmentsError(null)
		api
			.get<Department[]>("/admin/departments")
			.then(setDepartments)
			.catch((err) => setDepartmentsError(describeApiError(err, "We couldn't load the departments.")))
	}, [])

	useEffect(() => {
		loadDepartments()
		loadSubjects()
	}, [loadDepartments, loadSubjects])

	const rememberNames = useCallback((students: Student[]) => {
		setStudentNames((prev) => {
			const next = { ...prev }
			for (const s of students) next[s.id] = s.full_name
			return next
		})
	}, [])

	const tabClass = (active: boolean) =>
		`rounded-lg px-4 py-2 text-sm transition ${
			active ? "bg-indigo-50 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-200" : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-white/10"
		}`

	return (
		<div>
			<h1 className="text-2xl font-bold">Gradebook</h1>
			<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
				Manage subjects and record student marks. Grade points are derived
				automatically from the percentage.
			</p>

			<div className="mt-6 flex gap-2">
				<button
					aria-pressed={tab === "subjects"}
					onClick={() => setTab("subjects")}
					className={tabClass(tab === "subjects")}
				>
					Subjects
				</button>
				<button
					aria-pressed={tab === "marks"}
					onClick={() => setTab("marks")}
					className={tabClass(tab === "marks")}
				>
					Enter Marks
				</button>
			</div>

			{departmentsError && (
				<div className="mt-6">
					<LoadFailure failure={departmentsError} onRetry={loadDepartments} />
				</div>
			)}
			{subjectsError && (
				<div className="mt-6">
					<LoadFailure failure={subjectsError} onRetry={loadSubjects} />
				</div>
			)}

			{tab === "subjects" ? (
				<SubjectsTab
					failed={subjectsError !== null}
					departments={departments}
					subjects={subjects}
					onCreated={loadSubjects}
				/>
			) : (
				<MarksTab
					departments={departments}
					subjects={subjects}
					studentNames={studentNames}
					rememberNames={rememberNames}
				/>
			)}
		</div>
	)
}

/* ------------------------------ Subjects tab ------------------------------ */

function SubjectsTab({
	departments,
	subjects,
	failed,
	onCreated,
}: {
	failed: boolean
	departments: Department[]
	subjects: Subject[]
	onCreated: () => void
}) {
	const fid = useId() // label/control ids (UI audit H3)
	const [deptId, setDeptId] = useState<string>("")
	const [name, setName] = useState("")
	const [code, setCode] = useState("")
	const [credits, setCredits] = useState("3")
	const [semester, setSemester] = useState("1")
	const [saving, setSaving] = useState(false)
	const [error, setError] = useState<string | null>(null)
	const [success, setSuccess] = useState<string | null>(null)

	async function create() {
		if (!deptId || !name.trim() || !code.trim()) {
			setError("Department, name and code are required.")
			return
		}
		setSaving(true)
		setError(null)
		setSuccess(null)
		try {
			const payload = {
				department_id: Number(deptId),
				name: name.trim(),
				code: code.trim(),
				credits: Number(credits),
				semester: Number(semester),
			}
			await api.post("/academics/subjects", payload)
			setSuccess(`Subject "${name.trim()}" added.`)
			setName("")
			setCode("")
			onCreated()
		} catch (err) {
			setError(
				err instanceof ApiError ? err.message : "Could not create subject.",
			)
		} finally {
			setSaving(false)
		}
	}

	const deptName = (id: number) =>
		departments.find((d) => d.id === id)?.code ?? `Dept #${id}`

	return (
		<div className="mt-6">
			{/* Create form */}
			<div className="rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-6">
				<h2 className="text-lg font-semibold">Add a subject</h2>
				<div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
					<div className="lg:col-span-1">
						<label htmlFor={`${fid}-department`} className="text-sm text-slate-500 dark:text-slate-400">Department</label>
						<select
							id={`${fid}-department`}
							value={deptId}
							onChange={(e) => setDeptId(e.target.value)}
							className={inputClass}
						>
							<option value="">Select department</option>
							{departments.map((d) => (
								<option key={d.id} value={d.id}>
									{d.name} ({d.code})
								</option>
							))}
						</select>
					</div>
					<div>
						<label htmlFor={`${fid}-subject-name`} className="text-sm text-slate-500 dark:text-slate-400">Subject name</label>
						<input
							id={`${fid}-subject-name`}
							value={name}
							onChange={(e) => setName(e.target.value)}
							className={inputClass}
							placeholder="Data Structures"
						/>
					</div>
					<div>
						<label htmlFor={`${fid}-code`} className="text-sm text-slate-500 dark:text-slate-400">Code</label>
						<input
							id={`${fid}-code`}
							value={code}
							onChange={(e) => setCode(e.target.value)}
							className={inputClass}
							placeholder="CS201"
						/>
					</div>
					<div>
						<label htmlFor={`${fid}-credits-1-10`} className="text-sm text-slate-500 dark:text-slate-400">Credits (1-10)</label>
						<input
							id={`${fid}-credits-1-10`}
							type="number"
							min={1}
							max={10}
							value={credits}
							onChange={(e) => setCredits(e.target.value)}
							className={inputClass}
						/>
					</div>
					<div>
						<label htmlFor={`${fid}-semester-1-12`} className="text-sm text-slate-500 dark:text-slate-400">Semester (1-12)</label>
						<input
							id={`${fid}-semester-1-12`}
							type="number"
							min={1}
							max={12}
							value={semester}
							onChange={(e) => setSemester(e.target.value)}
							className={inputClass}
						/>
					</div>
				</div>

				{error && (
					<p role="alert" className="mt-4 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
						{error}
					</p>
				)}
				{success && (
					<p className="mt-4 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-700 dark:text-emerald-300">
						{success}
					</p>
				)}

				<button
					onClick={create}
					disabled={saving}
					className="mt-4 rounded-lg bg-gradient-to-r from-indigo-500 to-violet-500 px-5 py-2.5 text-sm font-medium text-white transition hover:opacity-90 disabled:opacity-40"
				>
					{saving ? "Adding..." : "Add subject"}
				</button>
			</div>

			{/* List */}
			<div className="mt-8">
				<h2 className="text-lg font-semibold">All subjects</h2>
				{failed ? null : subjects.length === 0 ? (
					<p className="mt-3 text-slate-500 dark:text-slate-400">No subjects yet.</p>
				) : (
					<div className="mt-3 space-y-2">
						{subjects.map((s) => (
							<div
								key={s.id}
								className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-4 py-3"
							>
								<div>
									<p className="font-medium">
										{s.name}{" "}
										<span className="text-xs text-slate-500 dark:text-slate-400">({s.code})</span>
									</p>
									<p className="text-xs text-slate-500 dark:text-slate-400">
										{deptName(s.department_id)} - Sem {s.semester} - {s.credits}{" "}
										credits
									</p>
								</div>
							</div>
						))}
					</div>
				)}
			</div>
		</div>
	)
}

/* ------------------------------- Marks tab ------------------------------- */

function MarksTab({
	departments,
	subjects,
	studentNames,
	rememberNames,
}: {
	departments: Department[]
	subjects: Subject[]
	studentNames: Record<number, string>
	rememberNames: (students: Student[]) => void
}) {
	const fid = useId() // label/control ids (UI audit H3)
	const [subjectId, setSubjectId] = useState<string>("")
	const [deptId, setDeptId] = useState<string>("")
	const [sectionId, setSectionId] = useState<string>("")
	const [studentId, setStudentId] = useState<string>("")
	const [marks, setMarks] = useState("")
	const [maxMarks, setMaxMarks] = useState("100")

	const [sections, setSections] = useState<Section[]>([])
	const [roster, setRoster] = useState<Student[]>([])
	const [results, setResults] = useState<Result[]>([])
	const [pickError, setPickError] = useState<PickError | null>(null)
	const [resultsError, setResultsError] = useState<DescribedApiError | null>(null)

	const [saving, setSaving] = useState(false)
	const [error, setError] = useState<string | null>(null)
	const [success, setSuccess] = useState<string | null>(null)

	const loadSections = useCallback((dept: string) => {
		setPickError(null)
		api
			.get<Section[]>(`/admin/departments/${dept}/sections`)
			.then(setSections)
			.catch((err) =>
				setPickError({
					failure: describeApiError(err, "We couldn't load the sections."),
					what: "sections",
				}),
			)
	}, [])

	const loadRoster = useCallback(
		(section: string) => {
			setPickError(null)
			api
				.get<Student[]>(`/people/students?section_id=${section}`)
				.then((students) => {
					setRoster(students)
					rememberNames(students)
				})
				.catch((err) =>
					setPickError({
						failure: describeApiError(err, "We couldn't load the students."),
						what: "roster",
					}),
				)
		},
		[rememberNames],
	)

	// Load sections when department changes.
	useEffect(() => {
		setSections([])
		setSectionId("")
		setRoster([])
		setStudentId("")
		if (deptId) loadSections(deptId)
	}, [deptId, loadSections])

	// Load roster when section changes.
	useEffect(() => {
		setRoster([])
		setStudentId("")
		if (sectionId) loadRoster(sectionId)
	}, [sectionId, loadRoster])

	const loadResults = useCallback(async (subId: string) => {
		setResultsError(null)
		if (!subId) {
			setResults([])
			return
		}
		try {
			setResults(
				await api.get<Result[]>(`/academics/subjects/${subId}/results`),
			)
		} catch (err) {
			setResults([])
			setResultsError(describeApiError(err, "We couldn't load the recorded results."))
		}
	}, [])

	// Reload results when subject changes.
	useEffect(() => {
		loadResults(subjectId)
	}, [subjectId, loadResults])

	async function save() {
		if (!subjectId || !studentId || !marks) {
			setError("Subject, student and marks are required.")
			return
		}
		setSaving(true)
		setError(null)
		setSuccess(null)
		try {
			const payload = {
				student_id: Number(studentId),
				subject_id: Number(subjectId),
				marks_obtained: Number(marks),
				max_marks: Number(maxMarks) || 100,
			}
			await api.post("/academics/results", payload)
			setSuccess("Marks saved.")
			setMarks("")
			await loadResults(subjectId)
		} catch (err) {
			setError(
				err instanceof ApiError ? err.message : "Could not save marks.",
			)
		} finally {
			setSaving(false)
		}
	}

	const nameFor = (id: number) => studentNames[id] ?? `Student #${id}`

	return (
		<div className="mt-6">
			<div className="rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-6">
				<h2 className="text-lg font-semibold">Record marks</h2>
				{pickError && (
					<div className="mt-3">
						<LoadFailure failure={pickError.failure} onRetry={() => (pickError.what === "roster" ? loadRoster(sectionId) : loadSections(deptId))} />
					</div>
				)}

				<div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
					<div>
						<label htmlFor={`${fid}-subject`} className="text-sm text-slate-500 dark:text-slate-400">Subject</label>
						<select
							id={`${fid}-subject`}
							value={subjectId}
							onChange={(e) => setSubjectId(e.target.value)}
							className={inputClass}
						>
							<option value="">Select subject</option>
							{subjects.map((s) => (
								<option key={s.id} value={s.id}>
									{s.name} ({s.code}) - Sem {s.semester}
								</option>
							))}
						</select>
					</div>
					<div>
						<label htmlFor={`${fid}-department-2`} className="text-sm text-slate-500 dark:text-slate-400">Department</label>
						<select
							id={`${fid}-department-2`}
							value={deptId}
							onChange={(e) => setDeptId(e.target.value)}
							className={inputClass}
						>
							<option value="">Select department</option>
							{departments.map((d) => (
								<option key={d.id} value={d.id}>
									{d.name} ({d.code})
								</option>
							))}
						</select>
					</div>
					<div>
						<label htmlFor={`${fid}-section`} className="text-sm text-slate-500 dark:text-slate-400">Section</label>
						<select
							id={`${fid}-section`}
							value={sectionId}
							onChange={(e) => setSectionId(e.target.value)}
							disabled={!deptId}
							className={inputClass}
						>
							<option value="">Select section</option>
							{sections.map((s) => (
								<option key={s.id} value={s.id}>
									{s.name}
									{s.year ? ` - Year ${s.year}` : ""}
								</option>
							))}
						</select>
					</div>
					<div>
						<label htmlFor={`${fid}-student`} className="text-sm text-slate-500 dark:text-slate-400">Student</label>
						<select
							id={`${fid}-student`}
							value={studentId}
							onChange={(e) => setStudentId(e.target.value)}
							disabled={!sectionId}
							className={inputClass}
						>
							<option value="">Select student</option>
							{roster.map((s) => (
								<option key={s.id} value={s.id}>
									{s.full_name}
								</option>
							))}
						</select>
					</div>
					<div>
						<label htmlFor={`${fid}-marks-obtained`} className="text-sm text-slate-500 dark:text-slate-400">Marks obtained</label>
						<input
							id={`${fid}-marks-obtained`}
							type="number"
							value={marks}
							onChange={(e) => setMarks(e.target.value)}
							className={inputClass}
							placeholder="78"
						/>
					</div>
					<div>
						<label htmlFor={`${fid}-max-marks`} className="text-sm text-slate-500 dark:text-slate-400">Max marks</label>
						<input
							id={`${fid}-max-marks`}
							type="number"
							value={maxMarks}
							onChange={(e) => setMaxMarks(e.target.value)}
							className={inputClass}
						/>
					</div>
				</div>

				{error && (
					<p role="alert" className="mt-4 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
						{error}
					</p>
				)}
				{success && (
					<p className="mt-4 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-700 dark:text-emerald-300">
						{success}
					</p>
				)}

				<button
					onClick={save}
					disabled={saving}
					className="mt-4 rounded-lg bg-gradient-to-r from-indigo-500 to-violet-500 px-5 py-2.5 text-sm font-medium text-white transition hover:opacity-90 disabled:opacity-40"
				>
					{saving ? "Saving..." : "Save marks"}
				</button>
			</div>

			{/* Results for the selected subject */}
			{subjectId && (
				<div className="mt-8">
					<h2 className="text-lg font-semibold">Recorded results</h2>
					{resultsError ? (
						<div className="mt-3">
							<LoadFailure failure={resultsError} onRetry={() => loadResults(subjectId)} />
						</div>
					) : results.length === 0 ? (
						<p className="mt-3 text-slate-500 dark:text-slate-400">
							No marks recorded for this subject yet.
						</p>
					) : (
						<div className="mt-3 space-y-2">
							{results.map((r) => {
								const pct = Math.round(
									(r.marks_obtained / r.max_marks) * 100,
								)
								return (
									<div
										key={r.id}
										className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-4 py-3"
									>
										<span className="text-sm text-slate-700 dark:text-slate-200">
											{nameFor(r.student_id)}
										</span>
										<span className="text-sm text-slate-500 dark:text-slate-400">
											{r.marks_obtained}/{r.max_marks} ({pct}%) -{" "}
											<span className={gradeColor(r.grade_point)}>
												GP {r.grade_point}
											</span>
										</span>
									</div>
								)
							})}
						</div>
					)}
				</div>
			)}
		</div>
	)
}
