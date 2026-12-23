"use client"

// Route: /create-institution/status - follow an institute application with the
// code shown when it was sent (typed in, never part of the address).

import { useState, type FormEvent } from "react"
import Link from "next/link"
import { api } from "@/lib/api"
import { describeApiError } from "@/lib/apiErrors"
import { Card, Field, Notice, inputClass, primaryBtn } from "@/components/institute-admin/ui"

type Status = { institution_name: string; status: string; note: string | null; created_at: string }

const TEXT: Record<string, string> = {
	pending_review: "Waiting for review.",
	more_info_requested: "We need more information before we can decide.",
	approved: "Approved. The contact person receives a private link to create the first admin account.",
	rejected: "Not approved.",
}

export default function ApplicationStatusPage() {
	const [token, setToken] = useState("")
	const [message, setMessage] = useState("")
	const [state, setState] = useState<Status | null>(null)
	const [error, setError] = useState<string | null>(null)
	const [busy, setBusy] = useState(false)

	async function send(e: FormEvent, path: string, body: Record<string, string>) {
		e.preventDefault()
		setBusy(true)
		setError(null)
		try {
			setState(await api.post<Status>(path, body))
			setMessage("")
		} catch (err) {
			setState(null)
			const d = describeApiError(err, "We couldn't check the application.")
			setError(d.status === 404 ? "No application matches this code." : d.message)
		} finally {
			setBusy(false)
		}
	}

	return (
		<main className="mx-auto w-full max-w-xl space-y-4 px-6 py-16">
			<h1 className="text-2xl font-bold">Application status</h1>
			<Card>
				<form onSubmit={(e) => send(e, "/institute-applications/status", { token: token.trim() })} className="space-y-3">
					<Field label="Status code"><input required minLength={20} maxLength={100} autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} className={inputClass} /></Field>
					<button type="submit" disabled={busy} className={primaryBtn}>{busy ? "Checking…" : "Check"}</button>
				</form>
				{error ? <Notice kind="error">{error}</Notice> : null}
			</Card>
			{state ? (
				<Card title={state.institution_name}>
					<p role="status" className="text-sm">{TEXT[state.status] ?? state.status}</p>
					{state.note ? <p className="mt-2 whitespace-pre-wrap text-sm text-slate-600 dark:text-slate-300">{state.note}</p> : null}
					{state.status === "more_info_requested" ? (
						<form onSubmit={(e) => send(e, "/institute-applications/provide-info", { token: token.trim(), message })} className="mt-4 space-y-3">
							<Field label="Your answer"><textarea required rows={4} maxLength={2000} value={message} onChange={(e) => setMessage(e.target.value)} className={inputClass} /></Field>
							<button type="submit" disabled={busy} className={primaryBtn}>Send answer</button>
						</form>
					) : null}
				</Card>
			) : null}
			<Link href="/" className="text-sm font-medium text-indigo-600 dark:text-indigo-300">Back to the home page</Link>
		</main>
	)
}
