"use client"

// Shared building blocks for the CA-07 panels. Paging and the pager are the
// CA-05 ones (X-Total-Count), re-used, not copied; the UI kit is CA-04's.

import { useState, type ReactNode } from "react"
import { useApiResource } from "@/lib/useApiResource"
import { Badge, dangerBtn, inputClass, secondaryBtn } from "@/components/institute-admin/ui"
import { ErrorState, LoadingState } from "@/components/ui/states"
import { Pager as ClassroomPager, usePaged as useClassroomPaged, type Paged } from "@/components/classroom/shared"
import { PAGE_SIZE, fmtDateTime, label, type Tone } from "./recruitmentCore"
import type { HistoryEvent } from "./recruitmentApi"

export type { Paged }

export function usePaged<T>(path: string | null, limit: number = PAGE_SIZE): Paged<T> {
	return useClassroomPaged<T>(path, limit)
}

export function Pager<T>({ paged, limit = PAGE_SIZE }: { paged: Paged<T>; limit?: number }) {
	return <ClassroomPager paged={paged} limit={limit} />
}

export function StatusBadge({ tone, value }: { tone: Tone; value: string | null | undefined }) {
	return <Badge tone={tone}>{label(value)}</Badge>
}

export function Stat({ label: text, value, hint }: { label: string; value: ReactNode; hint?: string }) {
	return (
		<div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-slate-900">
			<div className="text-2xl font-bold">{value}</div>
			<div className="mt-1 text-xs text-slate-500 dark:text-slate-400">{text}</div>
			{hint ? <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">{hint}</div> : null}
		</div>
	)
}

/**
 * A button that asks for a reason inline before acting (cancel a drive,
 * reject a company, correct a result, ...). No blocking browser dialog.
 */
export function ReasonButton({
	label: text,
	prompt,
	confirmLabel = "Confirm",
	onConfirm,
	disabled,
	danger = true,
	required = true,
}: {
	label: string
	prompt: string
	confirmLabel?: string
	onConfirm: (reason: string) => void
	disabled?: boolean
	danger?: boolean
	required?: boolean
}) {
	const [open, setOpen] = useState(false)
	const [reason, setReason] = useState("")
	if (!open) {
		return (
			<button type="button" className={danger ? dangerBtn : secondaryBtn} disabled={disabled} onClick={() => setOpen(true)}>
				{text}
			</button>
		)
	}
	return (
		<span className="inline-flex flex-wrap items-center gap-2 text-xs" role="group" aria-label={prompt}>
			<label className="flex items-center gap-2">
				<span className="text-slate-600 dark:text-slate-300">{prompt}</span>
				<input className={`${inputClass} mt-0 w-56`} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
			</label>
			<button
				type="button"
				className={danger ? dangerBtn : secondaryBtn}
				disabled={required && !reason.trim()}
				onClick={() => {
					setOpen(false)
					onConfirm(reason.trim())
					setReason("")
				}}
			>
				{confirmLabel}
			</button>
			<button type="button" className={secondaryBtn} onClick={() => setOpen(false)}>
				Cancel
			</button>
		</span>
	)
}

/** Append-only history of one record (fetched only when opened). */
export function HistoryList({ path }: { path: string }) {
	const res = useApiResource<HistoryEvent[]>(path)
	if (res.loading && !res.data) return <LoadingState />
	if (res.error) return <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} />
	const rows = res.data ?? []
	if (rows.length === 0) return <p className="text-sm text-slate-500 dark:text-slate-400">No history yet.</p>
	return (
		<ol className="space-y-2 text-sm">
			{rows.map((e) => (
				<li key={e.id} className="rounded-lg border border-slate-100 px-3 py-2 dark:border-white/5">
					<div className="flex flex-wrap items-center gap-2">
						<span className="font-medium">{label(e.action)}</span>
						{e.from_value || e.to_value ? (
							<span className="text-xs text-slate-500 dark:text-slate-400">
								{label(e.from_value)} → {label(e.to_value)}
							</span>
						) : null}
						<span className="ml-auto text-xs text-slate-500 dark:text-slate-400">{fmtDateTime(e.created_at)}</span>
					</div>
					<div className="text-xs text-slate-500 dark:text-slate-400">
						{e.actor_name ? `${e.actor_name} (${e.actor_role})` : e.actor_role === "system" ? "System" : e.actor_role ?? ""}
						{e.note ? ` — ${e.note}` : ""}
					</div>
					{e.details && Array.isArray((e.details as { fields?: unknown }).fields) ? (
						<div className="text-xs text-slate-500 dark:text-slate-400">Changed: {((e.details as { fields: string[] }).fields).join(", ")}</div>
					) : null}
				</li>
			))}
		</ol>
	)
}

export function Toggle({ open, onClick, children }: { open: boolean; onClick: () => void; children: ReactNode }) {
	return (
		<button type="button" className={secondaryBtn} aria-expanded={open} onClick={onClick}>
			{children}
		</button>
	)
}
