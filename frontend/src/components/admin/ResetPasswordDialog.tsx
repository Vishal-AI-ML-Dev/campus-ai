/**
 * CA-03.2 - one-time display of a temporary password after an admin reset.
 *
 * The password exists only in the parent's React state while this dialog is
 * open; closing the dialog drops it. It is never written to local/session
 * storage, a URL or any log. The backend never shows it again.
 */

"use client"

import { useEffect, useRef, useState } from "react"
import type { AdminPasswordReset } from "@/components/account/accountApi"

export function ResetPasswordDialog({
	result,
	onClose,
}: {
	result: AdminPasswordReset
	onClose: () => void
}) {
	const [copied, setCopied] = useState<"idle" | "done" | "failed">("idle")
	const closeRef = useRef<HTMLButtonElement>(null)

	useEffect(() => {
		closeRef.current?.focus()
		const onKey = (e: KeyboardEvent) => {
			if (e.key === "Escape") onClose()
		}
		document.addEventListener("keydown", onKey)
		return () => document.removeEventListener("keydown", onKey)
	}, [onClose])

	async function copy() {
		try {
			await navigator.clipboard.writeText(result.temporary_password)
			setCopied("done")
		} catch {
			setCopied("failed")
		}
	}

	return (
		<div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/50 p-4">
			<div
				role="dialog"
				aria-modal="true"
				aria-labelledby="reset-password-title"
				className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-xl dark:border-white/10 dark:bg-slate-900"
			>
				<h3 id="reset-password-title" className="text-lg font-semibold">
					Temporary password for {result.user.full_name}
				</h3>
				<p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{result.user.email}</p>

				<div className="mt-4 flex items-center gap-2">
					<code
						data-testid="temporary-password"
						className="flex-1 select-all break-all rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-white/10 dark:bg-slate-950"
					>
						{result.temporary_password}
					</code>
					<button
						type="button"
						onClick={copy}
						className="rounded-lg border border-slate-300 px-3 py-2 text-xs transition hover:bg-slate-100 dark:border-white/15 dark:hover:bg-white/10"
					>
						{copied === "done" ? "Copied" : "Copy"}
					</button>
				</div>
				{copied === "failed" ? (
					<p role="alert" className="mt-2 text-xs text-red-700 dark:text-red-300">
						Copy failed - select the password and copy it manually.
					</p>
				) : null}

				<ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-slate-600 dark:text-slate-300">
					<li>
						<strong className="font-medium">This is shown only once.</strong> It cannot be viewed
						again after you close this window.
					</li>
					<li>Give it to the user privately (in person or a direct, trusted channel).</li>
					<li>They must choose a new password when they next sign in.</li>
					<li>
						Their existing sessions were signed out
						{result.sessions_revoked > 0 ? ` (${result.sessions_revoked})` : ""}.
					</li>
				</ul>

				<div className="mt-6 flex justify-end">
					<button
						ref={closeRef}
						type="button"
						onClick={onClose}
						className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-indigo-500"
					>
						Done
					</button>
				</div>
			</div>
		</div>
	)
}
