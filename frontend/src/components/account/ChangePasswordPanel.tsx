/**
 * CA-03.1 / CA-03.3 - change your own password.
 *
 * Used by /dashboard/account/password. When the backend reports
 * must_change_password the panel explains why the change is mandatory; the
 * AuthProvider keeps every other dashboard route redirected here until it is
 * done. On success the backend has already issued fresh session cookies, so we
 * re-read /auth/me and go to the dashboard home (no new login needed).
 *
 * Passwords live only in component state: never logged, never put in a URL or
 * browser storage, and cleared after every submit.
 */

"use client"

import { useRef, useState } from "react"
import { useRouter } from "next/navigation"
import { ApiError } from "@/lib/api"
import { useCurrentUser } from "@/lib/auth"
import { Spinner } from "@/components/ui/states"
import { changePassword } from "./accountApi"
import {
	PASSWORD_MAX_BYTES,
	PASSWORD_MIN_CHARS,
	changePasswordFormProblem,
	newPasswordProblem,
} from "./passwordPolicy"

const inputClass =
	"mt-1 w-full rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-3 py-2 text-sm outline-none focus:border-indigo-400"

function PasswordField({
	id,
	label,
	value,
	onChange,
	autoComplete,
	shown,
	hint,
}: {
	id: string
	label: string
	value: string
	onChange: (v: string) => void
	autoComplete: string
	shown: boolean
	hint?: string | null
}) {
	return (
		<div>
			<label htmlFor={id} className="text-sm text-slate-600 dark:text-slate-300">
				{label}
			</label>
			<input
				id={id}
				type={shown ? "text" : "password"}
				value={value}
				onChange={(e) => onChange(e.target.value)}
				autoComplete={autoComplete}
				spellCheck={false}
				className={inputClass}
				aria-describedby={hint ? `${id}-hint` : undefined}
			/>
			{hint ? (
				<p id={`${id}-hint`} className="mt-1 text-xs text-slate-500 dark:text-slate-400">
					{hint}
				</p>
			) : null}
		</div>
	)
}

export function ChangePasswordPanel() {
	const router = useRouter()
	const { user, reload } = useCurrentUser()
	const [current, setCurrent] = useState("")
	const [next, setNext] = useState("")
	const [confirm, setConfirm] = useState("")
	const [shown, setShown] = useState(false)
	const [submitting, setSubmitting] = useState(false)
	const [error, setError] = useState<string | null>(null)
	const [success, setSuccess] = useState(false)
	// Synchronous guard against double submission (state updates are async).
	const inFlight = useRef(false)

	const forced = Boolean(user?.must_change_password)
	const nextHint = next ? newPasswordProblem(next) : null

	async function onSubmit(e: React.FormEvent) {
		e.preventDefault()
		if (inFlight.current) return
		const problem = changePasswordFormProblem({ current, next, confirm })
		if (problem) {
			setError(problem)
			return
		}
		inFlight.current = true
		setSubmitting(true)
		setError(null)
		try {
			await changePassword(current, next)
			setCurrent("")
			setNext("")
			setConfirm("")
			setSuccess(true)
			// Fresh cookies are already set; refresh who we are, then continue.
			const fresh = await reload()
			if (forced && fresh && !fresh.must_change_password) router.replace("/dashboard")
		} catch (err) {
			setCurrent("")
			if (err instanceof ApiError) {
				setError(
					err.status === 429
						? "Too many attempts. Wait a minute and try again."
						: err.message,
				)
			} else {
				setError("Could not change the password. Check your connection and try again.")
			}
		} finally {
			inFlight.current = false
			setSubmitting(false)
		}
	}

	return (
		<div className="mx-auto max-w-lg">
			<h1 className="text-2xl font-semibold">Change password</h1>
			{forced ? (
				<div
					role="alert"
					className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200"
				>
					<p className="font-medium">You must change your password before you continue.</p>
					<p className="mt-1">
						Your account is using a password that was set by an administrator. Choose a new
						password only you know. The rest of the dashboard opens once it is changed.
					</p>
				</div>
			) : (
				<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
					Changing your password signs you out on every other device. You stay signed in here.
				</p>
			)}

			{success && !forced ? (
				<p
					role="status"
					className="mt-4 rounded-lg border border-emerald-300 bg-emerald-50 p-3 text-sm text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-200"
				>
					Password changed. Other sessions have been signed out.
				</p>
			) : null}

			<form onSubmit={onSubmit} className="mt-6 space-y-4" noValidate>
				<PasswordField
					id="current-password"
					label="Current password"
					value={current}
					onChange={setCurrent}
					autoComplete="current-password"
					shown={shown}
				/>
				<PasswordField
					id="new-password"
					label="New password"
					value={next}
					onChange={setNext}
					autoComplete="new-password"
					shown={shown}
					hint={nextHint ?? `${PASSWORD_MIN_CHARS} or more characters (at most ${PASSWORD_MAX_BYTES} bytes).`}
				/>
				<PasswordField
					id="confirm-password"
					label="Confirm new password"
					value={confirm}
					onChange={setConfirm}
					autoComplete="new-password"
					shown={shown}
					hint={confirm && confirm !== next ? "The new passwords do not match." : null}
				/>
				<label className="flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300">
					<input type="checkbox" checked={shown} onChange={(e) => setShown(e.target.checked)} />
					Show passwords
				</label>

				{error ? (
					<p role="alert" className="text-sm text-red-700 dark:text-red-300">
						{error}
					</p>
				) : null}

				<button
					type="submit"
					disabled={submitting}
					className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-indigo-500 disabled:opacity-60"
				>
					{submitting ? <Spinner /> : null}
					{submitting ? "Changing…" : "Change password"}
				</button>
			</form>
		</div>
	)
}
