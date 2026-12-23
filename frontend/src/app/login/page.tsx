/**
 * Campus AI - login page (client component).
 *
 * Place this file at: src/app/login/page.tsx
 *
 * Posts credentials to the backend's OAuth2 /auth/login endpoint (form-encoded,
 * `username` = email), stores the returned JWT, and redirects to /dashboard.
 */

"use client"

import { useRef, useState } from "react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { api, ApiError } from "@/lib/api"
import { describeApiError } from "@/lib/apiErrors"
import ThemeToggle from "@/components/ThemeToggle"

type LoginResponse = { access_token: string; token_type: string }

/**
 * What to tell the user when signing in fails. The backend answers a wrong
 * password, a pending account and a disabled account with the same 401 on
 * purpose, so the approval hint is shown for every 401 and never confirms that
 * an account exists. A 429 keeps the backend's text; server and network
 * failures never show server internals.
 */
function signInError(err: unknown): { message: string; approvalHint: boolean } {
	if (err instanceof ApiError && err.status === 429) return { message: err.message, approvalHint: false }
	const { message, status } = describeApiError(err, "We couldn't sign you in.")
	return { message, approvalHint: status === 401 }
}

export default function LoginPage() {
	const router = useRouter()
	const [email, setEmail] = useState("")
	const [password, setPassword] = useState("")
	const [error, setError] = useState<ReturnType<typeof signInError> | null>(null)
	const [loading, setLoading] = useState(false)
	// Blocks a second submit; the button itself stays focusable (aria-disabled)
	// so keyboard focus is not lost when a sign-in fails.
	const submitting = useRef(false)

	async function handleSubmit(e: React.FormEvent) {
		e.preventDefault()
		if (submitting.current) return
		submitting.current = true
		setError(null)
		setLoading(true)
		try {
			// OAuth2PasswordRequestForm expects the email under `username`.
			// Backend sets httpOnly access + refresh cookies on success; nothing
			// is stored in localStorage anymore.
			await api.postForm<LoginResponse>("/auth/login", {
				username: email,
				password,
			})
			router.push("/dashboard")
		} catch (err) {
			setError(signInError(err))
		} finally {
			submitting.current = false
			setLoading(false)
		}
	}

	return (
		<main className="relative flex min-h-screen items-center justify-center bg-slate-50 dark:bg-slate-950 px-6 text-slate-900 dark:text-slate-100">
			<div className="absolute right-4 top-4"><ThemeToggle /></div>
			<div className="w-full max-w-sm">
				<Link href="/" className="mb-8 flex items-center justify-center gap-2 font-semibold">
					<span className="grid h-9 w-9 place-items-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-500 text-sm font-bold">
						C
					</span>
					<span className="text-xl">Campus AI</span>
				</Link>

				<div className="rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 p-8">
					<h1 className="text-2xl font-bold">Welcome back</h1>
					<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
						Sign in to your Campus AI account.
					</p>

					<form onSubmit={handleSubmit} className="mt-6 space-y-4">
						<div>
							<label htmlFor="email" className="block text-sm font-medium text-slate-600 dark:text-slate-300">
								Email
							</label>
							<input
								id="email"
								type="email"
								autoComplete="email"
								required
								value={email}
								onChange={(e) => setEmail(e.target.value)}
								className="mt-1 w-full rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-3 py-2 text-sm outline-none focus:border-indigo-400"
								placeholder="you@campus.ai"
							/>
						</div>

						<div>
							<label htmlFor="password" className="block text-sm font-medium text-slate-600 dark:text-slate-300">
								Password
							</label>
							<input
								id="password"
								type="password"
								autoComplete="current-password"
								required
								value={password}
								onChange={(e) => setPassword(e.target.value)}
								className="mt-1 w-full rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-slate-900 px-3 py-2 text-sm outline-none focus:border-indigo-400"
								placeholder="••••••••"
							/>
						</div>

						{error && (
							<div role="alert" className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
								<p>{error.message}</p>
								{error.approvalHint && (
									<p className="mt-1 text-xs text-slate-600 dark:text-slate-300">
										Requested a student account recently? You can sign in only after an admin of your institute approves it.
								</p>
								)}
							</div>
						)}

						<button
							type="submit"
							aria-disabled={loading}
							className="w-full rounded-lg bg-gradient-to-r from-indigo-500 to-violet-500 px-4 py-2.5 font-medium text-white transition hover:opacity-90 aria-disabled:opacity-50"
						>
							{loading ? "Signing in..." : "Sign in"}
						</button>
					</form>
				</div>

				<p className="mt-4 text-center text-sm text-slate-500 dark:text-slate-400">
					Student?{" "}
					<Link href="/register" className="font-medium text-indigo-600 hover:text-indigo-500 dark:text-indigo-300">
						Request to join your institute
					</Link>
				</p>

				<p className="mt-2 text-center text-sm text-slate-500 dark:text-slate-400">
					New college?{" "}
					<Link href="/create-institution" className="font-medium text-indigo-600 hover:text-indigo-500 dark:text-indigo-300">
						Create your institution
					</Link>
				</p>

				<p className="mt-6 text-center text-sm text-slate-500 dark:text-slate-400">
					<Link href="/" className="hover:text-slate-600">
						← Back to home
					</Link>
				</p>
			</div>
		</main>
	)
}
