/**
 * Campus AI - public contact form. Submits to POST /leads; CampusAI operators
 * read the messages on the platform operations page.
 */

"use client"

import { useEffect, useId, useRef, useState } from "react"
import { api, ApiError } from "@/lib/api"
import { LEAD_LIMITS, leadErrorMessage, validateLead, type LeadErrors, type LeadForm } from "@/components/contactFormCore"

const EMPTY: LeadForm = {
	name: "",
	email: "",
	institute: "",
	role: "Administrator",
	message: "",
}

const ROLE_OPTIONS = ["Administrator", "Placement Officer (TPO)", "Teacher", "Student", "Other"]
const labelClass = "text-sm text-slate-600 dark:text-slate-300"
const ORDER = ["name", "email", "message"] as const

export default function ContactForm() {
	const fid = useId() // label/control ids (UI audit H3)
	const [form, setForm] = useState<LeadForm>(EMPTY)
	const [errors, setErrors] = useState<LeadErrors>({})
	const [submitting, setSubmitting] = useState(false)
	const [submitted, setSubmitted] = useState(false)
	const [error, setError] = useState<string | null>(null)
	const busy = useRef(false)
	const doneRef = useRef<HTMLHeadingElement>(null)

	useEffect(() => {
		if (submitted) doneRef.current?.focus()
	}, [submitted])

	function setField(key: keyof LeadForm, val: string) {
		setForm((prev) => ({ ...prev, [key]: val }))
		setErrors((prev) => ({ ...prev, [key]: undefined }))
	}

	async function handleSubmit(e: React.FormEvent) {
		e.preventDefault()
		if (busy.current) return
		setError(null)
		const found = validateLead(form)
		setErrors(found)
		const first = ORDER.find((k) => found[k])
		if (first) {
			document.getElementById(`${fid}-${first}`)?.focus()
			return
		}
		busy.current = true
		setSubmitting(true)
		try {
			await api.post("/leads", {
				name: form.name.trim(),
				email: form.email.trim(),
				institute: form.institute.trim() || null,
				role: form.role,
				message: form.message.trim(),
			})
			setSubmitted(true)
			setForm(EMPTY)
		} catch (err) {
			setError(leadErrorMessage(err instanceof ApiError && err.status > 0 ? err.status : null))
		} finally {
			busy.current = false
			setSubmitting(false)
		}
	}

	/** id, accessibility and value props shared by every text control. */
	function control(key: "name" | "email" | "institute" | "message") {
		const bad = errors[key]
		return {
			id: `${fid}-${key}`,
			value: form[key],
			maxLength: LEAD_LIMITS[key],
			onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setField(key, e.target.value),
			"aria-invalid": bad ? true : undefined,
			"aria-describedby": bad ? `${fid}-${key}-error` : undefined,
			className: `mt-1 w-full rounded-lg border bg-white px-3 py-2 text-sm outline-none focus:border-indigo-400 focus-visible:ring-2 focus-visible:ring-indigo-500 dark:bg-slate-900 ${
				bad ? "border-red-500" : "border-slate-300 dark:border-white/15"
			}`,
		}
	}
	const problem = (key: keyof LeadForm) =>
		errors[key] ? (
			<p id={`${fid}-${key}-error`} className="mt-1 text-sm text-red-700 dark:text-red-300">
				{errors[key]}
			</p>
		) : null

	if (submitted) {
		return (
			<div role="status" className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-8 text-center">
				<div aria-hidden="true" className="text-3xl">✓</div>
				<h2 ref={doneRef} tabIndex={-1} className="mt-3 text-xl font-semibold outline-none">Message sent</h2>
				<p className="mt-2 text-sm text-slate-600 dark:text-slate-300">
					Your message has been recorded for the Campus AI team.
				</p>
				<button
					type="button"
					onClick={() => setSubmitted(false)}
					className="mt-5 rounded-lg border border-slate-300 dark:border-white/15 px-4 py-2 text-sm transition hover:bg-slate-100 dark:hover:bg-white/10"
				>
					Send another
				</button>
			</div>
		)
	}

	return (
		<form
			noValidate
			onSubmit={handleSubmit}
			className="rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-6"
		>
			{error && (
				<p role="alert" className="mb-4 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
					{error}
				</p>
			)}
			<div className="grid gap-4 sm:grid-cols-2">
				<div>
					<label htmlFor={`${fid}-name`} className={labelClass}>Name (required)</label>
					<input required autoComplete="name" {...control("name")} />
					{problem("name")}
				</div>
				<div>
					<label htmlFor={`${fid}-email`} className={labelClass}>Email (required)</label>
					<input required type="email" autoComplete="email" placeholder="you@institute.edu" {...control("email")} />
					{problem("email")}
				</div>
				<div>
					<label htmlFor={`${fid}-institute`} className={labelClass}>Institute</label>
					<input autoComplete="organization" {...control("institute")} />
				</div>
				<div>
					<label htmlFor={`${fid}-role`} className={labelClass}>I am a</label>
					<select
						id={`${fid}-role`}
						value={form.role}
						onChange={(e) => setField("role", e.target.value)}
						className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:border-white/15 dark:bg-slate-900"
					>
						{ROLE_OPTIONS.map((option) => (
							<option key={option} value={option}>
								{option}
							</option>
						))}
					</select>
				</div>
				<div className="sm:col-span-2">
					<label htmlFor={`${fid}-message`} className={labelClass}>Message (required)</label>
					<textarea required rows={4} {...control("message")} />
					{problem("message")}
				</div>
			</div>
			<button
				type="submit"
				disabled={submitting}
				className="mt-5 rounded-lg bg-indigo-600 px-6 py-2.5 text-sm font-medium text-white transition hover:bg-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 disabled:opacity-60 dark:focus-visible:ring-offset-slate-900"
			>
				{submitting ? "Sending…" : "Send message"}
			</button>
		</form>
	)
}
