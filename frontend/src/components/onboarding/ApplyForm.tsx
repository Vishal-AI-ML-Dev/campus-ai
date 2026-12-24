"use client"

// Reviewed onboarding: an institute applies; CampusAI checks the application
// before any account exists. The status code is shown once and never put in a URL.

import { useState, type FormEvent } from "react"
import Link from "next/link"
import { api } from "@/lib/api"
import { describeApiError } from "@/lib/apiErrors"
import { Field, Notice, inputClass, primaryBtn } from "@/components/institute-admin/ui"

export default function ApplyForm() {
	const [code, setCode] = useState<string | null>(null)
	const [error, setError] = useState<string | null>(null)
	const [busy, setBusy] = useState(false)

	async function submit(e: FormEvent<HTMLFormElement>) {
		e.preventDefault()
		const f = new FormData(e.currentTarget)
		const value = (k: string) => String(f.get(k) ?? "").trim() || null
		setBusy(true)
		setError(null)
		try {
			const r = await api.post<{ status_token: string }>("/institute-applications", {
				institution_name: value("institution_name"),
				slug: value("slug"),
				contact_name: value("contact_name"),
				contact_email: value("contact_email"),
				contact_phone: value("contact_phone"),
				website: value("website"),
				message: value("message"),
			})
			setCode(r.status_token)
		} catch (err) {
			setError(describeApiError(err, "We couldn't send your application.").message)
		} finally {
			setBusy(false)
		}
	}

	if (code) {
		return (
			<div role="status" className="mt-6 space-y-3 text-sm">
				<p className="font-medium">Your application was received and is waiting for review.</p>
				<p>Save this status code. It is shown only once and lets you follow the application:</p>
				<p className="break-all rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono dark:border-white/10 dark:bg-slate-950">{code}</p>
				<p>If it is approved, the contact person receives a private link to create the first admin account.</p>
				<Link href="/create-institution/status" className="font-medium text-indigo-600 dark:text-indigo-300">Check an application</Link>
			</div>
		)
	}
	return (
		<form onSubmit={submit} className="mt-6 space-y-4">
			<Field label="Institution name"><input name="institution_name" required minLength={2} maxLength={255} autoComplete="organization" className={inputClass} /></Field>
			<Field label="Institution code" hint="Short name used at sign-in, for example acme-institute. Lowercase letters, numbers and hyphens.">
				<input name="slug" required minLength={2} maxLength={63} pattern="[a-z0-9]([a-z0-9\-]*[a-z0-9])?" className={inputClass} />
			</Field>
			<Field label="Contact person"><input name="contact_name" required maxLength={255} autoComplete="name" className={inputClass} /></Field>
			<Field label="Official e-mail" hint="This person becomes the first admin."><input name="contact_email" type="email" required autoComplete="email" className={inputClass} /></Field>
			<Field label="Phone (optional)"><input name="contact_phone" type="tel" maxLength={30} autoComplete="tel" className={inputClass} /></Field>
			<Field label="Website (optional)"><input name="website" type="url" maxLength={300} placeholder="https://" className={inputClass} /></Field>
			<Field label="Anything we should know (optional)"><textarea name="message" rows={3} maxLength={2000} className={inputClass} /></Field>
			{error ? <Notice kind="error">{error}</Notice> : null}
			<button type="submit" disabled={busy} className={`${primaryBtn} w-full`}>{busy ? "Sending…" : "Send application"}</button>
			<p className="text-center text-sm text-slate-500 dark:text-slate-400">
				Already applied? <Link href="/create-institution/status" className="font-medium text-indigo-600 dark:text-indigo-300">Check an application</Link>
			</p>
		</form>
	)
}
