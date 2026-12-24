/**
 * Campus AI - Student Skills page (the verified-data moat).
 *
 * Place this file at: src/app/dashboard/skills/page.tsx
 *
 * A student claims a skill with proof (starts `pending`), sees the AI advisory
 * score + the mentor's verify/flag decision, and can delete their own claims.
 * Only `verified` skills count toward resume / placement eligibility.
 *
 * Backend endpoints:
 *   POST   /skills        body: { name, evidence_url?, evidence_note? }
 *   GET    /skills/me
 *   DELETE /skills/{id}
 */

"use client"

import { useId, useState } from "react"
import AiConsentCard from "@/components/ai-consent/AiConsentCard"
import { api } from "@/lib/api"
import { describeApiError, isRetryableStatus, logApiError } from "@/lib/apiErrors"
import { useApiResource } from "@/lib/useApiResource"
import { ErrorState } from "@/components/ui/states"
import { ConfirmButton } from "@/components/institute-admin/ui"

type SkillStatus = "pending" | "verified" | "flagged"

type Skill = {
	id: number
	student_id: number
	name: string
	evidence_url: string | null
	evidence_note: string | null
	status: SkillStatus
	ai_score: number | null
	review_note: string | null
}

type SkillForm = { name: string; evidence_url: string; evidence_note: string }

const EMPTY_FORM: SkillForm = { name: "", evidence_url: "", evidence_note: "" }

const STATUS_STYLES: Record<SkillStatus, string> = {
	pending: "bg-amber-500/15 text-amber-800 dark:text-amber-300",
	verified: "bg-emerald-500/15 text-emerald-800 dark:text-emerald-300",
	flagged: "bg-red-500/15 text-red-700 dark:text-red-300",
}

export default function SkillsPage() {
	// Loading the list and the add/delete actions fail separately: a failed
	// load must never fall through to the "No skills claimed yet" empty state.
	const list = useApiResource<Skill[]>("/skills/me", {
		fallbackMessage: "We couldn't load your skills.",
		friendlyErrors: true,
	})
	const skills = list.data ?? []
	const [submitting, setSubmitting] = useState(false)
	const [error, setError] = useState<string | null>(null)
	const [deletingId, setDeletingId] = useState<number | null>(null)
	const [form, setForm] = useState<SkillForm>(EMPTY_FORM)
	const fieldId = useId()

	function setField(key: keyof SkillForm, val: string) {
		setForm((prev) => ({ ...prev, [key]: val }))
	}

	async function handleSubmit(e: React.FormEvent) {
		e.preventDefault()
		setError(null)
		setSubmitting(true)
		try {
			const payload: Record<string, unknown> = { name: form.name.trim() }
			if (form.evidence_url.trim())
				payload.evidence_url = form.evidence_url.trim()
			if (form.evidence_note.trim())
				payload.evidence_note = form.evidence_note.trim()

			await api.post<Skill>("/skills", payload)
			setForm(EMPTY_FORM)
			list.reload()
		} catch (err) {
			logApiError("POST /skills", err)
			setError(describeApiError(err, "Could not claim the skill.").message)
		} finally {
			setSubmitting(false)
		}
	}

	async function remove(skill: Skill) {
		setDeletingId(skill.id)
		setError(null)
		try {
			await api.delete(`/skills/${skill.id}`)
			list.reload()
		} catch (err) {
			logApiError("DELETE /skills/{id}", err)
			setError(describeApiError(err, "Could not delete the skill.").message)
		} finally {
			setDeletingId(null)
		}
	}

	const inputClass =
		"mt-1 w-full rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-3 py-2 text-sm outline-none focus:border-indigo-400"

	return (
		<div>
			<h1 className="text-2xl font-bold">My Skills</h1>
			<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
				Claim a skill with proof. A mentor verifies it — only verified skills
				count toward your resume and placement eligibility.
			</p>
			<div className="mt-4"><AiConsentCard feature="AI scoring of your skill proofs" /></div>

			{error && (
				<p role="alert" className="mt-4 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
					{error}
				</p>
			)}

			{/* Claim form */}
			<form
				onSubmit={handleSubmit}
				className="mt-6 rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-6"
			>
				<div className="grid gap-4 sm:grid-cols-2">
					<div>
						<label htmlFor={`${fieldId}-name`} className="text-sm text-slate-600 dark:text-slate-300">Skill name *</label>
						<input
							id={`${fieldId}-name`}
							required
							value={form.name}
							onChange={(e) => setField("name", e.target.value)}
							className={inputClass}
							placeholder="FastAPI"
						/>
					</div>
					<div>
						<label htmlFor={`${fieldId}-url`} className="text-sm text-slate-600 dark:text-slate-300">Evidence URL</label>
						<input
							id={`${fieldId}-url`}
							value={form.evidence_url}
							onChange={(e) => setField("evidence_url", e.target.value)}
							className={inputClass}
							placeholder="https://github.com/me/project"
						/>
					</div>
					<div className="sm:col-span-2">
						<label htmlFor={`${fieldId}-note`} className="text-sm text-slate-600 dark:text-slate-300">Evidence note</label>
						<textarea
							id={`${fieldId}-note`}
							value={form.evidence_note}
							onChange={(e) => setField("evidence_note", e.target.value)}
							className={inputClass}
							rows={3}
							placeholder="What did you build / how does this prove the skill?"
						/>
					</div>
				</div>
				<button
					type="submit"
					disabled={submitting}
					className="mt-5 rounded-lg bg-gradient-to-r from-indigo-500 to-violet-500 px-5 py-2.5 text-sm font-medium text-white transition hover:opacity-90 disabled:opacity-50"
				>
					{submitting ? "Claiming..." : "Claim skill"}
				</button>
			</form>

			{/* Skills list */}
			<div className="mt-8">
				{list.error ? (
					<ErrorState
						message={list.error}
						requestId={list.requestId}
						onRetry={isRetryableStatus(list.status) ? list.reload : undefined}
					/>
				) : list.loading && !list.data ? (
					<p className="text-slate-500 dark:text-slate-400">Loading your skills...</p>
				) : skills.length === 0 ? (
					<p className="text-slate-500 dark:text-slate-400">
						No skills claimed yet. Add your first one above.
					</p>
				) : (
					<div className="space-y-3">
						{skills.map((skill) => (
							<div
								key={skill.id}
								className="rounded-xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-4"
							>
								<div className="flex flex-wrap items-center justify-between gap-2">
									<div className="flex items-center gap-2">
										<span className="font-medium">{skill.name}</span>
										<span
											className={`rounded-full px-2 py-0.5 text-xs capitalize ${STATUS_STYLES[skill.status]}`}
										>
											{skill.status}
										</span>
										<span className="text-xs text-slate-500 dark:text-slate-400">
											AI score:{" "}
											{skill.ai_score != null
												? skill.ai_score.toFixed(2)
												: "pending"}
										</span>
									</div>
									<ConfirmButton
										label="Delete"
										ariaLabel={`Delete ${skill.name}`}
										prompt={`Delete the skill "${skill.name}"? This cannot be undone.`}
										confirmLabel="Yes, delete"
										busy={deletingId === skill.id}
										busyLabel="Deleting..."
										onConfirm={() => remove(skill)}
									/>
								</div>

								{skill.evidence_note && (
									<p className="mt-2 text-sm text-slate-600 dark:text-slate-300">
										{skill.evidence_note}
									</p>
								)}
								{skill.evidence_url && (
									<a
										href={skill.evidence_url}
										target="_blank"
										rel="noreferrer"
										className="mt-1 inline-block text-xs text-indigo-600 dark:text-indigo-300 underline"
									>
										{skill.evidence_url}
									</a>
								)}
								{skill.review_note && (
									<p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
										Mentor note: {skill.review_note}
									</p>
								)}
							</div>
						))}
					</div>
				)}
			</div>
		</div>
	)
}
