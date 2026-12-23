/**
 * Campus AI - Student Academics page.
 *
 * Place this file at: src/app/dashboard/academics/page.tsx
 *
 * Shows the student's CGPA, per-semester SGPA, and a subject-wise results
 * breakdown. CGPA/SGPA are credit-weighted averages of 10-point grade points
 * (computed by the backend).
 *
 * Backend endpoints:
 *   GET /academics/me/summary -> { cgpa, total_credits, semesters: [{ semester, sgpa, credits }] }
 *   GET /academics/me/results -> [{ id, student_id, subject_id, marks_obtained, max_marks, grade_point }]
 *   GET /academics/subjects   -> [{ id, name, code, credits, semester, department_id }]  (used to label results)
 */

"use client"

import { isRetryableStatus } from "@/lib/apiErrors"
import { useApiResource } from "@/lib/useApiResource"
import { ErrorState } from "@/components/ui/states"

type SemesterGPA = {
	semester: number
	sgpa: number
	credits: number
}

type Summary = {
	cgpa: number
	total_credits: number
	semesters: SemesterGPA[]
}

type ResultItem = {
	id: number
	student_id: number
	subject_id: number
	marks_obtained: number
	max_marks: number
	grade_point: number
}

type Subject = {
	id: number
	name: string
	code: string
	credits: number
	semester: number
	department_id: number
}

// UI audit H5: the -700 shades keep CGPA/SGPA and the small "GP" figures at
// WCAG AA (4.5:1) on white and on the CGPA card's indigo tint; the old
// text-amber-400 measured 1.44-1.72:1. Dark mode keeps the light -300 shades.
function gpaColor(value: number): string {
	if (value >= 8) return "text-emerald-700 dark:text-emerald-300"
	if (value >= 6.5) return "text-amber-700 dark:text-amber-300"
	return "text-red-700 dark:text-red-400"
}

const LOAD_ERROR = "We couldn't load your academic results."

export default function AcademicsPage() {
	// The page needs all three; if any fails, only the error is shown (never a
	// partial or "No results published yet" view) and "Try again" re-requests
	// the ones that failed.
	const opts = { fallbackMessage: LOAD_ERROR, friendlyErrors: true }
	const summaryRes = useApiResource<Summary>("/academics/me/summary", opts)
	const resultsRes = useApiResource<ResultItem[]>("/academics/me/results", opts)
	const subjectsRes = useApiResource<Subject[]>("/academics/subjects", opts)
	const resources = [summaryRes, resultsRes, subjectsRes]
	const failed = resources.filter((r) => r.error)
	const firstFailure = failed[0]
	const loading = resources.some((r) => r.loading)
	const summary = summaryRes.data
	const results = resultsRes.data ?? []
	const subjects = subjectsRes.data ?? []

	function retryFailed() {
		for (const r of failed) r.reload()
	}

	// Lookup map so each result row can show its subject name + code.
	const subjectById: Record<number, Subject> = {}
	for (const subject of subjects) {
		subjectById[subject.id] = subject
	}

	return (
		<div>
			<h1 className="text-2xl font-bold">My Academics</h1>
			<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
				Your CGPA, per-semester SGPA, and subject results.
			</p>

			{firstFailure ? (
				<div className="mt-4">
					<ErrorState
						message={firstFailure.error ?? LOAD_ERROR}
						requestId={firstFailure.requestId}
						onRetry={
							failed.some((r) => isRetryableStatus(r.status))
								? retryFailed
								: undefined
						}
					/>
				</div>
			) : loading ? (
				<p className="mt-6 text-slate-500 dark:text-slate-400">Loading your academics...</p>
			) : summary && summary.total_credits === 0 ? (
				<p className="mt-6 text-slate-500 dark:text-slate-400">No results published yet.</p>
			) : (
				summary && (
					<>
						{/* CGPA + per-semester SGPA */}
						<div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
							<div className="rounded-2xl border border-indigo-400/30 bg-indigo-500/10 p-6">
								<p className="text-sm text-slate-600 dark:text-slate-300">CGPA</p>
								<p
									className={`mt-1 text-4xl font-bold ${gpaColor(
										summary.cgpa,
									)}`}
								>
									{summary.cgpa.toFixed(2)}
								</p>
								<p className="mt-1 text-xs text-slate-600 dark:text-slate-400">
									{summary.total_credits} total credits
								</p>
							</div>
							{summary.semesters.map((sem) => (
								<div
									key={sem.semester}
									className="rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-6"
								>
									<p className="text-sm text-slate-500 dark:text-slate-400">
										Semester {sem.semester}
									</p>
									<p
										className={`mt-1 text-4xl font-bold ${gpaColor(
											sem.sgpa,
										)}`}
									>
										{sem.sgpa.toFixed(2)}
									</p>
									<p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
										{sem.credits} credits
									</p>
								</div>
							))}
						</div>

						{/* Subject-wise results */}
						<div className="mt-8">
							<h2 className="text-lg font-semibold">Subject results</h2>
							<div className="mt-3 space-y-2">
								{results.map((result) => {
									const subject = subjectById[result.subject_id]
									const percentage = Math.round(
										(result.marks_obtained / result.max_marks) * 100,
									)
									return (
										<div
											key={result.id}
											className="flex items-center justify-between rounded-xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-4 py-3"
										>
											<div>
												<p className="text-sm font-medium text-slate-700 dark:text-slate-200">
													{subject
														? `${subject.name} (${subject.code})`
														: `Subject #${result.subject_id}`}
												</p>
												<p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
													{subject
														? `Sem ${subject.semester} \u00b7 ${subject.credits} credits`
														: ""}
												</p>
											</div>
											<div className="text-right">
												<p className="text-sm text-slate-600 dark:text-slate-300">
													{result.marks_obtained}/{result.max_marks}{" "}
													<span className="text-slate-500 dark:text-slate-400">
														({percentage}%)
													</span>
												</p>
												<p
													className={`text-xs font-semibold ${gpaColor(
													result.grade_point,
												)}`}
												>
													GP {result.grade_point.toFixed(1)}
												</p>
											</div>
										</div>
									)
								})}
							</div>
						</div>
					</>
				)
			)}
		</div>
	)
}
