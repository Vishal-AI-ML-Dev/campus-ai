"use client"

import { useState } from "react"

import { api } from "@/lib/api"
import { describeApiError, isRetryableStatus, logApiError } from "@/lib/apiErrors"
import { useApiResource } from "@/lib/useApiResource"
import { ErrorState } from "@/components/ui/states"

import { formatDateTime } from "./assignmentsApi"
import { classroomEnabled } from "@/components/classroom/classroomCore"
import StudentSubmitBox from "@/components/classroom/StudentSubmitBox"
import type { AssignmentWithStatus, SubmissionOut } from "./assignmentsApi"

// Student view: list this section's assignments, submit work, see grades.
// CA-05 (build flag NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED): each card opens the
// classroom submission box (deadline/late state, file attachment, lock after
// grading, history); it falls back to this form when the server feature is off.
const CLASSROOM_UI = classroomEnabled()

export default function AssignmentStudentPanel() {
	// A failed load shows the error only, never "No assignments for your
	// section yet". A reload of the same list keeps it on screen (so an open
	// classroom card and its confirmation stay visible after submitting).
	const list = useApiResource<AssignmentWithStatus[]>("/assignments/me", {
		fallbackMessage: "We couldn't load your assignments.",
		friendlyErrors: true,
	})
	const items = list.data ?? []
	const [error, setError] = useState<string | null>(null)
	const [forms, setForms] = useState<
		Record<number, { content: string; link: string }>
	>({})
	const [savingId, setSavingId] = useState<number | null>(null)
	const [feedbacks, setFeedbacks] = useState<Record<number, SubmissionOut>>({})
	const [openId, setOpenId] = useState<number | null>(null)

	async function handleSubmit(assignmentId: number) {
		const form = forms[assignmentId] ?? { content: "", link: "" }
		if (!form.content && !form.link) {
			setError("Add some text or a link before submitting")
			return
		}
		setSavingId(assignmentId)
		setError(null)
		try {
			await api.post(`/assignments/${assignmentId}/submit`, {
				content: form.content || null,
				link: form.link || null,
			})
			list.reload()
		} catch (e) {
			logApiError("POST /assignments/{id}/submit", e)
			setError(describeApiError(e, "Failed to submit.").message)
		} finally {
			setSavingId(null)
		}
	}

	async function viewFeedback(assignmentId: number) {
		try {
			const data = await api.get(`/assignments/${assignmentId}/my-submission`)
			setFeedbacks((prev) => ({ ...prev, [assignmentId]: data as SubmissionOut }))
		} catch (e) {
			logApiError("GET /assignments/{id}/my-submission", e)
			setError(describeApiError(e, "Failed to load feedback.").message)
		}
	}

	const gradedBadge =
		"rounded-full bg-emerald-500/15 px-2 py-0.5 text-xs text-emerald-800 dark:text-emerald-300"
	const submittedBadge =
		"rounded-full bg-amber-500/15 px-2 py-0.5 text-xs text-amber-800 dark:text-amber-400"
	const pendingBadge =
		"rounded-full bg-slate-100 dark:bg-slate-800 px-2 py-0.5 text-xs text-slate-600 dark:text-slate-400"

	if (list.error)
		return (
			<ErrorState
				message={list.error}
				requestId={list.requestId}
				onRetry={isRetryableStatus(list.status) ? list.reload : undefined}
			/>
		)
	if (list.loading && !list.data)
		return <p className="text-sm text-slate-500 dark:text-slate-400">Loading…</p>

	return (
		<div className="space-y-4">
			{error ? (
				<p role="alert" className="rounded-md bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-400">
					{error}
				</p>
			) : null}

			{items.length === 0 ? (
				<p className="text-sm text-slate-500 dark:text-slate-400">
					No assignments for your section yet.
				</p>
			) : (
				items.map((a) => {
					const form = forms[a.id] ?? { content: "", link: "" }
					const fb = feedbacks[a.id]
					const badgeClass =
						a.submission_status === "graded"
							? gradedBadge
							: a.submitted
								? submittedBadge
								: pendingBadge
					const badgeLabel =
						a.submission_status === "graded"
							? "graded"
							: a.submitted
								? "submitted"
								: "pending"
					return (
						<div
							key={a.id}
							className="rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-4"
						>
							<div className="flex items-start justify-between gap-3">
								<div>
									<p className="font-medium text-slate-900 dark:text-slate-100">{a.title}</p>
									{a.description ? (
										<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{a.description}</p>
									) : null}
									<p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
										Due {formatDateTime(a.due_date)} · Max {a.max_marks}
									</p>
								</div>
								<span className={badgeClass}>{badgeLabel}</span>
							</div>

							{CLASSROOM_UI ? (
								<button
									type="button"
									onClick={() => setOpenId(openId === a.id ? null : a.id)}
									aria-expanded={openId === a.id}
									className="mt-3 text-xs font-medium text-indigo-600 underline dark:text-indigo-300"
								>
									{openId === a.id ? "Hide details" : a.submitted ? "View my submission" : "Open and submit"}
								</button>
							) : null}
							{CLASSROOM_UI && openId !== a.id ? null : CLASSROOM_UI ? (
								<StudentSubmitBox assignmentId={a.id} onSubmitted={list.reload} legacy={legacyBody(a, form, fb)} />
							) : (
								legacyBody(a, form, fb)
							)}
						</div>
					)
				})
			)}
		</div>
	)

	function legacyBody(a: AssignmentWithStatus, form: { content: string; link: string }, fb: SubmissionOut | undefined) {
		return (
			<>
							{a.submission_status === "graded" ? (
								<div className="mt-3 rounded-md bg-emerald-500/10 p-3 text-sm text-emerald-700 dark:text-emerald-300">
									Score: {a.marks} / {a.max_marks}
									{fb ? (
										fb.feedback ? (
											<p className="mt-1 text-emerald-700 dark:text-emerald-200/80">📝 {fb.feedback}</p>
										) : (
											<p className="mt-1 text-emerald-700 dark:text-emerald-200/60">
												No written feedback.
											</p>
										)
									) : (
										<button
											onClick={() => viewFeedback(a.id)}
											className="ml-2 text-xs underline"
										>
											View feedback
										</button>
									)}
								</div>
							) : (
								<div className="mt-3 space-y-2">
									<textarea
										value={form.content}
										onChange={(e) =>
											setForms((prev) => ({
												...prev,
												[a.id]: { ...form, content: e.target.value },
											}))
										}
										aria-label={`Your answer for ${a.title}`}
										placeholder="Your answer / notes"
										rows={2}
										className="w-full rounded-md border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
									/>
									<input
										value={form.link}
										onChange={(e) =>
											setForms((prev) => ({
												...prev,
												[a.id]: { ...form, link: e.target.value },
											}))
										}
										aria-label={`Link to your work for ${a.title}`}
										placeholder="Link (Google Drive, GitHub, etc.)"
										className="w-full rounded-md border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
									/>
									<button
										onClick={() => handleSubmit(a.id)}
										disabled={savingId === a.id}
										className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
									>
										{savingId === a.id
											? "Submitting…"
											: a.submitted
												? "Re-submit"
												: "Submit"}
									</button>
								</div>
							)}
			</>
		)
	}
}
