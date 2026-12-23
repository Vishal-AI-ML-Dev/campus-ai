"use client"

// Small shared building blocks for the Institute Control Center panels, in the
// same Tailwind vocabulary as the existing admin pages (departments, users).

import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react"
import { ApiError } from "@/lib/api"

export const inputClass =
	"mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-indigo-400 dark:border-white/10 dark:bg-slate-900"
export const primaryBtn =
	"rounded-lg bg-gradient-to-r from-indigo-500 to-violet-500 px-4 py-2 text-sm font-medium text-white transition hover:opacity-90 disabled:opacity-40"
export const secondaryBtn =
	"rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 disabled:opacity-40 dark:border-white/10 dark:hover:bg-white/10"
export const dangerBtn =
	"rounded-lg border border-red-300 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50 disabled:opacity-40 dark:border-red-500/40 dark:text-red-300 dark:hover:bg-red-500/10"

export function Card({ title, children, actions }: { title?: string; children: ReactNode; actions?: ReactNode }) {
	return (
		<section className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-6 dark:border-white/10 dark:bg-slate-900">
			{title || actions ? (
				<div className="mb-3 flex flex-wrap items-center justify-between gap-2">
					{title ? <h2 className="text-lg font-semibold">{title}</h2> : <span />}
					{actions}
				</div>
			) : null}
			{children}
		</section>
	)
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
	return (
		<label className="block text-sm text-slate-500 dark:text-slate-400">
			{label}
			{children}
			{hint ? <span className="mt-1 block text-xs">{hint}</span> : null}
		</label>
	)
}

export function Notice({ kind, children }: { kind: "error" | "success"; children: ReactNode }) {
	const cls =
		kind === "error"
			? "border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300"
			: "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
	return (
		<p role={kind === "error" ? "alert" : "status"} className={`mt-3 rounded-lg border px-3 py-2 text-sm ${cls}`}>
			{children}
		</p>
	)
}

export function Badge({ children, tone = "slate" }: { children: ReactNode; tone?: "slate" | "green" | "amber" | "red" | "indigo" }) {
	const tones = {
		slate: "bg-slate-100 text-slate-700 dark:bg-white/10 dark:text-slate-300",
		green: "bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300",
		amber: "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300",
		red: "bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300",
		indigo: "bg-indigo-100 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300",
	}
	return <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${tones[tone]}`}>{children}</span>
}

/** Run an async action with busy / error / success state. */
export function useAction() {
	const [busy, setBusy] = useState<string | null>(null)
	const [error, setError] = useState<string | null>(null)
	const [success, setSuccess] = useState<string | null>(null)
	const run = useCallback(async (key: string, fn: () => Promise<unknown>, okMessage?: string) => {
		setBusy(key)
		setError(null)
		setSuccess(null)
		try {
			await fn()
			if (okMessage) setSuccess(okMessage)
			return true
		} catch (e) {
			setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.")
			return false
		} finally {
			setBusy(null)
		}
	}, [])
	return { busy, error, success, run, setError, setSuccess }
}

/**
 * A destructive button that asks for an inline confirmation before acting
 * (no blocking browser dialog, keyboard accessible).
 *
 * Asking moves focus to Cancel, so a repeated Enter or double click on the
 * trigger can never confirm; Escape or Cancel returns focus to the trigger.
 * One question confirms at most once, and `busy` keeps the trigger disabled
 * (showing `busyLabel`) until the request finishes, so it cannot be sent twice.
 */
export function ConfirmButton({
	label,
	confirmLabel = "Confirm",
	prompt,
	onConfirm,
	disabled,
	danger = true,
	busy = false,
	busyLabel,
	ariaLabel,
}: {
	label: string
	confirmLabel?: string
	prompt: string
	onConfirm: () => void
	disabled?: boolean
	danger?: boolean
	busy?: boolean
	busyLabel?: string
	/** Names the item when `label` alone is ambiguous in a list. */
	ariaLabel?: string
}) {
	const [asking, setAsking] = useState(false)
	const triggerRef = useRef<HTMLButtonElement>(null)
	const cancelRef = useRef<HTMLButtonElement>(null)
	const wasAsking = useRef(false)
	const confirmed = useRef(false)
	useEffect(() => {
		if (asking) {
			confirmed.current = false
			cancelRef.current?.focus()
		} else if (wasAsking.current) {
			triggerRef.current?.focus()
		}
		wasAsking.current = asking
	}, [asking])
	if (!asking) {
		return (
			<button
				ref={triggerRef}
				type="button"
				aria-label={ariaLabel}
				className={danger ? dangerBtn : secondaryBtn}
				disabled={disabled || busy}
				onClick={() => setAsking(true)}
			>
				{busy && busyLabel ? busyLabel : label}
			</button>
		)
	}
	const onKeyDown = (e: KeyboardEvent) => {
		if (e.key !== "Escape") return
		e.stopPropagation()
		setAsking(false)
	}
	return (
		<span className="inline-flex flex-wrap items-center gap-2 text-xs" role="group" aria-label={prompt} onKeyDown={onKeyDown}>
			<span className="text-slate-600 dark:text-slate-300">{prompt}</span>
			<button
				type="button"
				className={dangerBtn}
				onClick={() => {
					if (confirmed.current) return
					confirmed.current = true
					setAsking(false)
					onConfirm()
				}}
			>
				{confirmLabel}
			</button>
			<button ref={cancelRef} type="button" className={secondaryBtn} onClick={() => setAsking(false)}>
				Cancel
			</button>
		</span>
	)
}

/** Responsive table wrapper: scrolls horizontally inside the card on phones. */
export function Table({ head, children }: { head: string[]; children: ReactNode }) {
	return (
		<div role="region" aria-label="Table, scrolls sideways" tabIndex={0} className="-mx-4 overflow-x-auto sm:mx-0">
			<table className="min-w-full text-left text-sm">
				<thead className="text-xs uppercase text-slate-500 dark:text-slate-400">
					<tr>
						{head.map((h) => (
							<th key={h} className="whitespace-nowrap px-3 py-2 font-medium">
								{h}
							</th>
						))}
					</tr>
				</thead>
				<tbody className="divide-y divide-slate-100 dark:divide-white/5">{children}</tbody>
			</table>
		</div>
	)
}

export const td = "whitespace-nowrap px-3 py-2 align-top"
