"use client"

// Shared building blocks for the CA-06 student hub panels. The paginated list
// hook and pager are the CA-05 ones (X-Total-Count), re-used, not copied.

import { useState, type ReactNode } from "react"
import Link from "next/link"
import { api, ApiError } from "@/lib/api"
import { Badge, secondaryBtn } from "@/components/institute-admin/ui"
import { Pager as ClassroomPager, usePaged as useClassroomPaged, type Paged } from "@/components/classroom/shared"
import { PAGE_SIZE, internalLink, type Tone } from "./studentCore"

export function usePaged<T>(path: string | null, limit: number = PAGE_SIZE): Paged<T> {
	return useClassroomPaged<T>(path, limit)
}

export function Pager<T>({ paged, limit = PAGE_SIZE }: { paged: Paged<T>; limit?: number }) {
	return <ClassroomPager paged={paged} limit={limit} />
}

export function Stat({ label, value, hint, tone = "slate" }: { label: string; value: ReactNode; hint?: string; tone?: Tone }) {
	const color = {
		slate: "text-slate-900 dark:text-slate-100",
		green: "text-emerald-600 dark:text-emerald-300",
		amber: "text-amber-600 dark:text-amber-300",
		red: "text-red-600 dark:text-red-300",
		indigo: "text-indigo-600 dark:text-indigo-300",
	}[tone]
	return (
		<div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-slate-900">
			<div className={`text-2xl font-bold ${color}`}>{value}</div>
			<div className="mt-1 text-xs text-slate-500 dark:text-slate-400">{label}</div>
			{hint ? <div className="mt-1 text-xs text-slate-400 dark:text-slate-500">{hint}</div> : null}
		</div>
	)
}

export function ToneBadge({ tone, children }: { tone: Tone; children: ReactNode }) {
	return <Badge tone={tone}>{children}</Badge>
}

/** An in-app link (only "/..." targets) or plain text when the link is unsafe. */
export function AppLink({ href, children, className }: { href: string | null | undefined; children: ReactNode; className?: string }) {
	const target = internalLink(href)
	if (!target) return <span className={className}>{children}</span>
	return (
		<Link href={target} className={className ?? "text-indigo-600 hover:underline dark:text-indigo-300"}>
			{children}
		</Link>
	)
}

/** Download a file served by the API (cookies/Bearer auth) and save it locally. */
export function DownloadBlobButton({
	path,
	filename,
	label,
	busyLabel = "Preparing…",
	disabled,
	className = secondaryBtn,
}: {
	path: string | null
	filename: string
	label: string
	busyLabel?: string
	disabled?: boolean
	className?: string
}) {
	const [busy, setBusy] = useState(false)
	const [error, setError] = useState<string | null>(null)
	const [done, setDone] = useState(false)
	return (
		<span className="inline-flex flex-col">
			<button
				type="button"
				className={className}
				disabled={busy || disabled || !path}
				onClick={async () => {
					if (!path) return
					setBusy(true)
					setError(null)
					setDone(false)
					try {
						const blob = await api.getBlob(path)
						const url = URL.createObjectURL(blob)
						const a = document.createElement("a")
						a.href = url
						a.download = filename
						document.body.appendChild(a)
						a.click()
						a.remove()
						URL.revokeObjectURL(url)
						setDone(true)
					} catch (e) {
						setError(e instanceof ApiError ? e.message : "The download failed. Please try again.")
					} finally {
						setBusy(false)
					}
				}}
			>
				{busy ? busyLabel : label}
			</button>
			{error ? (
				<span role="alert" className="mt-1 text-xs text-red-600 dark:text-red-300">
					{error}
				</span>
			) : null}
			{done ? (
				<span role="status" className="mt-1 text-xs text-emerald-600 dark:text-emerald-300">
					Downloaded {filename}
				</span>
			) : null}
		</span>
	)
}

export function SectionTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
	return (
		<div className="mb-2 flex flex-wrap items-center justify-between gap-2">
			<h4 className="text-sm font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">{children}</h4>
			{aside}
		</div>
	)
}

export function Unavailable({ children }: { children: ReactNode }) {
	return <p className="text-sm italic text-slate-500 dark:text-slate-400">{children}</p>
}
