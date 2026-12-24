"use client"

// Shared building blocks for the CA-05 Classroom panels: the caller's classes
// (from the server - never a client-side guess), a paginated list hook that
// reads X-Total-Count, a pager, and a download button for attachments.

import { useCallback, useEffect, useRef, useState } from "react"
import { api, ApiError } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { inputClass, secondaryBtn } from "@/components/institute-admin/ui"
import { API, PAGE_SIZE, pageInfo, query } from "./classroomCore"
import type { ClassInfo, DownloadLink } from "./classroomApi"

/** The caller's assigned classes (sections + the subjects they teach there). */
export function useClasses() {
	return useApiResource<ClassInfo[]>(`${API}/classes`)
}

/** Attendance only: every section of the teacher's own institute (owner decision C). */
export function useAttendanceSections() {
	return useApiResource<ClassInfo[]>(`${API}/attendance/sections`)
}

export type Paged<T> = {
	rows: T[]
	total: number
	offset: number
	loading: boolean
	error: string | null
	setOffset: (n: number) => void
	reload: () => void
}

/** GET a list with limit/offset and the X-Total-Count header. `path` null = idle. */
export function usePaged<T>(path: string | null, limit: number = PAGE_SIZE): Paged<T> {
	const [rows, setRows] = useState<T[]>([])
	const [total, setTotal] = useState(0)
	const [offset, setOffset] = useState(0)
	const [loading, setLoading] = useState(false)
	const [error, setError] = useState<string | null>(null)
	const seq = useRef(0)
	const lastPath = useRef<string | null>(null)

	const load = useCallback(() => {
		const id = ++seq.current
		if (path === null) {
			setRows([])
			setTotal(0)
			setLoading(false)
			return
		}
		setLoading(true)
		setError(null)
		const sep = path.includes("?") ? "&" : "?"
		api
			.getWithHeaders<T[]>(`${path}${sep}${query({ limit, offset }).slice(1)}`)
			.then(({ data, headers }) => {
				if (id !== seq.current) return
				setRows(data)
				setTotal(Number(headers.get("X-Total-Count") ?? data.length))
			})
			.catch((e) => {
				if (id !== seq.current) return
				setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.")
			})
			.finally(() => {
				if (id === seq.current) setLoading(false)
			})
	}, [path, limit, offset])

	useEffect(() => {
		// A new filter starts again from the first page.
		if (lastPath.current !== path) {
			lastPath.current = path
			if (offset !== 0) {
				setOffset(0)
				return
			}
		}
		load()
	}, [path, offset, load])

	return { rows, total, offset, loading, error, setOffset, reload: load }
}

export function Pager<T>({ paged, limit = PAGE_SIZE }: { paged: Paged<T>; limit?: number }) {
	const info = pageInfo(paged.offset, limit, paged.total)
	if (paged.total <= limit) return null
	return (
		<div className="mt-3 flex items-center justify-between gap-2 text-xs text-slate-500 dark:text-slate-400">
			<span>
				{info.from}-{info.to} of {paged.total}
			</span>
			<span className="flex gap-2">
				<button type="button" className={secondaryBtn} disabled={!info.hasPrev || paged.loading} onClick={() => paged.setOffset(Math.max(0, paged.offset - limit))}>
					Previous
				</button>
				<button type="button" className={secondaryBtn} disabled={!info.hasNext || paged.loading} onClick={() => paged.setOffset(paged.offset + limit)}>
					Next
				</button>
			</span>
		</div>
	)
}

export function classLabel(c: ClassInfo): string {
	return `${c.department_name ? `${c.department_name} · ` : ""}${c.section_name}${c.year ? ` (year ${c.year})` : ""}`
}

/** Section picker over the caller's classes only. */
export function SectionSelect({
	classes,
	value,
	onChange,
	label = "Section",
	allowAll = false,
}: {
	classes: ClassInfo[]
	value: number | null
	onChange: (id: number | null) => void
	label?: string
	allowAll?: boolean
}) {
	return (
		<label className="block text-sm text-slate-500 dark:text-slate-400">
			{label}
			<select
				className={inputClass}
				value={value ?? ""}
				onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
			>
				<option value="">{allowAll ? "All my sections" : "Choose a section"}</option>
				{classes.map((c) => (
					<option key={c.section_id} value={c.section_id}>
						{classLabel(c)}
					</option>
				))}
			</select>
		</label>
	)
}

/** Subject picker limited to the subjects the caller teaches in one section. */
export function SubjectSelect({
	cls,
	value,
	onChange,
	allowNone = false,
}: {
	cls: ClassInfo | undefined
	value: number | null
	onChange: (id: number | null) => void
	allowNone?: boolean
}) {
	return (
		<label className="block text-sm text-slate-500 dark:text-slate-400">
			Subject
			<select
				className={inputClass}
				value={value ?? ""}
				disabled={!cls}
				onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
			>
				<option value="">{allowNone ? "No specific subject" : "Choose a subject"}</option>
				{(cls?.subjects ?? []).map((s) => (
					<option key={s.id} value={s.id}>
						{s.code} - {s.name}
					</option>
				))}
			</select>
		</label>
	)
}

/** Fetch a short-lived signed URL from the server, then open it. */
export function DownloadButton({ attachmentId, filename }: { attachmentId: number; filename: string }) {
	const [busy, setBusy] = useState(false)
	const [error, setError] = useState<string | null>(null)
	return (
		<span className="inline-flex flex-col">
			<button
				type="button"
				className={secondaryBtn}
				disabled={busy}
				onClick={async () => {
					setBusy(true)
					setError(null)
					try {
						const link = await api.post<DownloadLink>(`${API}/attachments/${attachmentId}/download`)
						window.open(link.download_url, "_blank", "noopener,noreferrer")
					} catch (e) {
						setError(e instanceof ApiError ? e.message : "Could not open the file.")
					} finally {
						setBusy(false)
					}
				}}
			>
				{busy ? "Opening…" : `Download ${filename}`}
			</button>
			{error ? (
				<span role="alert" className="mt-1 text-xs text-red-600 dark:text-red-300">
					{error}
				</span>
			) : null}
		</span>
	)
}

export function fmtDateTime(iso: string | null | undefined): string {
	if (!iso) return "-"
	const d = new Date(iso)
	return Number.isNaN(d.getTime()) ? "-" : d.toLocaleString()
}
