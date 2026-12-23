"use client"

// CA-06.11 study materials, CA-06.10/.13 reminders + notification centre and
// CA-06.17 leave/OD tracking. Read state, leave applications and doubts keep
// using their existing routes/pages (/notifications, /leave, /doubts).

import { useState } from "react"
import Link from "next/link"
import { api, ApiError } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Card, Field, Notice, inputClass, secondaryBtn, useAction } from "@/components/institute-admin/ui"
import {
	API,
	NOTIFICATION_FILTERS,
	fmtDate,
	fmtDateTime,
	query,
	safeHref,
	severityTone,
} from "./studentCore"
import type { LeaveEvent, LeaveRequest, Reminder, StudentMaterial, StudentNotification } from "./studentApi"
import { AppLink, Pager, ToneBadge, usePaged } from "./shared"

const MATERIAL_CATEGORIES = ["notes", "slides", "video", "link", "other"]

function OpenStoredFile({ path }: { path: string }) {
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
						// The server checks the file belongs to a record you may read.
						const r = await api.post<{ download_url: string }>("/files/sign-download", { path })
						window.open(r.download_url, "_blank", "noopener,noreferrer")
					} catch (e) {
						setError(e instanceof ApiError ? e.message : "Could not open the file.")
					} finally {
						setBusy(false)
					}
				}}
			>
				{busy ? "Opening…" : "Open file"}
			</button>
			{error ? <span role="alert" className="mt-1 text-xs text-red-600 dark:text-red-300">{error}</span> : null}
		</span>
	)
}

export function MaterialsPanel() {
	const [q, setQ] = useState("")
	const [category, setCategory] = useState("")
	const paged = usePaged<StudentMaterial>(`${API}/materials${query({ q: q.trim(), category })}`)
	return (
		<div className="space-y-4">
			<div className="grid gap-3 sm:grid-cols-2">
				<Field label="Search">
					<input type="search" className={inputClass} value={q} maxLength={100} placeholder="Title or description" onChange={(e) => setQ(e.target.value)} />
				</Field>
				<Field label="Type">
					<select className={inputClass} value={category} onChange={(e) => setCategory(e.target.value)}>
						<option value="">All types</option>
						{MATERIAL_CATEGORIES.map((c) => (
							<option key={c} value={c}>
								{c}
							</option>
						))}
					</select>
				</Field>
			</div>
			{paged.error ? (
				<ErrorState message={paged.error} onRetry={paged.reload} />
			) : paged.loading && paged.rows.length === 0 ? (
				<LoadingState />
			) : paged.rows.length === 0 ? (
				<EmptyState title="No study materials" description="Nothing shared with your section matches this view." />
			) : (
				<>
					<ul className="space-y-3">
						{paged.rows.map((m) => {
							const href = m.link_kind === "url" ? safeHref(m.link) : null
							return (
								<li key={m.id} className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-slate-900">
									<div className="flex flex-wrap items-center gap-2">
										<p className="font-medium">{m.title}</p>
										<ToneBadge tone="slate">{m.category}</ToneBadge>
										{m.subject_name ? <ToneBadge tone="indigo">{m.subject_name}</ToneBadge> : null}
									</div>
									<p className="text-xs text-slate-500 dark:text-slate-400">
										Shared {fmtDateTime(m.created_at)}
										{m.uploaded_by ? ` by ${m.uploaded_by}` : ""}
									</p>
									{m.description ? <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{m.description}</p> : null}
									{m.content ? <p className="mt-1 line-clamp-4 whitespace-pre-wrap text-sm">{m.content}</p> : null}
									<div className="mt-2">
										{href ? (
											<a href={href} target="_blank" rel="noopener noreferrer" className={secondaryBtn}>
												Open link
											</a>
										) : m.link_kind === "file" && m.link ? (
											<OpenStoredFile path={m.link} />
										) : null}
									</div>
								</li>
							)
						})}
					</ul>
					<Pager paged={paged} />
				</>
			)}
			<p className="text-sm">
				Questions about a topic? <Link href="/dashboard/doubts" className="text-indigo-600 underline dark:text-indigo-300">Ask in Doubts</Link>
			</p>
		</div>
	)
}

export function NotificationsPanel() {
	const [category, setCategory] = useState("")
	const [unread, setUnread] = useState(false)
	const reminders = useApiResource<Reminder[]>(`${API}/reminders`)
	const paged = usePaged<StudentNotification>(`${API}/notifications${query({ category, unread_only: unread || undefined })}`)
	const action = useAction()
	return (
		<div className="space-y-4">
			<Card title="Reminders">
				<p className="mb-2 text-xs text-slate-500 dark:text-slate-400">
					Worked out from your real deadlines each time you open this page (shown here only; no e-mail or push messages are sent).
				</p>
				{reminders.error ? (
					<ErrorState message={reminders.error} onRetry={reminders.reload} />
				) : !reminders.data ? (
					<LoadingState />
				) : reminders.data.length === 0 ? (
					<p className="text-sm text-slate-500 dark:text-slate-400">You are all caught up.</p>
				) : (
					<ul className="space-y-2">
						{reminders.data.map((r) => (
							<li key={r.key} className="flex flex-wrap items-center gap-2 text-sm">
								<ToneBadge tone={severityTone(r.severity)}>{r.kind.replaceAll("_", " ")}</ToneBadge>
								<AppLink href={r.link}>{r.title}</AppLink>
								{r.due_at ? <span className="text-xs text-slate-500 dark:text-slate-400">{fmtDateTime(r.due_at)}</span> : null}
								{r.detail ? <span className="text-xs text-slate-500 dark:text-slate-400">{r.detail}</span> : null}
							</li>
						))}
					</ul>
				)}
			</Card>

			<Card
				title="Notifications"
				actions={
					<button
						type="button"
						className={secondaryBtn}
						disabled={action.busy !== null}
						onClick={async () => {
							if (await action.run("all", () => api.post("/notifications/read-all"), "All notifications marked as read.")) paged.reload()
						}}
					>
						Mark all as read
					</button>
				}
			>
				<div className="mb-3 flex flex-wrap items-center gap-2">
					{NOTIFICATION_FILTERS.map((f) => (
						<button key={f.id} type="button" aria-pressed={category === f.id} onClick={() => setCategory(f.id)}
							className={`rounded-full px-3 py-1 text-xs ${category === f.id ? "bg-indigo-500 text-white" : "border border-slate-200 dark:border-white/10"}`}>
							{f.label}
						</button>
					))}
					<label className="ml-auto flex items-center gap-2 text-xs">
						<input type="checkbox" checked={unread} onChange={(e) => setUnread(e.target.checked)} /> Unread only
					</label>
				</div>
				{action.error ? <Notice kind="error">{action.error}</Notice> : null}
				{action.success ? <Notice kind="success">{action.success}</Notice> : null}
				{paged.error ? (
					<ErrorState message={paged.error} onRetry={paged.reload} />
				) : paged.loading && paged.rows.length === 0 ? (
					<LoadingState />
				) : paged.rows.length === 0 ? (
					<EmptyState title="No notifications" description="Nothing in this view." />
				) : (
					<>
						<ul className="divide-y divide-slate-100 dark:divide-white/5">
							{paged.rows.map((n) => (
								<li key={n.id} className={`py-3 ${n.is_read ? "opacity-70" : ""}`}>
									<div className="flex flex-wrap items-start justify-between gap-2">
										<div>
											<p className="text-sm font-medium">
												{!n.is_read ? <span className="mr-1 inline-block h-2 w-2 rounded-full bg-indigo-500" role="img" aria-label="Unread" /> : null}
												<AppLink href={n.link}>{n.title}</AppLink>
											</p>
											{n.body ? <p className="text-sm text-slate-600 dark:text-slate-300">{n.body}</p> : null}
											<p className="text-xs text-slate-500 dark:text-slate-400">
												{n.category} · {fmtDateTime(n.created_at)}
											</p>
										</div>
										{!n.is_read ? (
											<button type="button" className={secondaryBtn} disabled={action.busy !== null}
												onClick={async () => {
													if (await action.run(`n${n.id}`, () => api.post(`/notifications/${n.id}/read`))) paged.reload()
												}}>
												Mark as read
											</button>
										) : null}
									</div>
								</li>
							))}
						</ul>
						<Pager paged={paged} />
					</>
				)}
			</Card>
		</div>
	)
}

const LEAVE_TONE = { approved: "green", rejected: "red", pending: "amber", cancelled: "slate" } as const

function LeaveHistory({ id }: { id: number }) {
	const res = useApiResource<LeaveEvent[]>(`${API}/leave/${id}/history`)
	if (res.error) return <ErrorState message={res.error} onRetry={res.reload} />
	if (!res.data) return <LoadingState />
	return (
		<ol className="mt-2 space-y-1 border-l border-slate-200 pl-3 text-xs dark:border-white/10">
			{res.data.map((e, i) => (
				<li key={i}>
					<span className="font-medium capitalize">{e.kind}</span> · {fmtDateTime(e.at)}
					{e.by ? ` · ${e.by}` : ""}
					{e.note ? <span className="block text-slate-500 dark:text-slate-400">“{e.note}”</span> : null}
				</li>
			))}
		</ol>
	)
}

export function LeavePanel() {
	const paged = usePaged<LeaveRequest>("/leave/me")
	const [open, setOpen] = useState<number | null>(null)
	return (
		<Card title="My leave & OD requests" actions={<Link href="/dashboard/leave" className={secondaryBtn}>Apply for leave / OD</Link>}>
			{paged.error ? (
				<ErrorState message={paged.error} onRetry={paged.reload} />
			) : paged.loading && paged.rows.length === 0 ? (
				<LoadingState />
			) : paged.rows.length === 0 ? (
				<EmptyState title="No requests yet" description="Requests you submit appear here with their decision." />
			) : (
				<>
					<ul className="divide-y divide-slate-100 dark:divide-white/5">
						{paged.rows.map((r) => (
							<li key={r.id} className="py-3 text-sm">
								<div className="flex flex-wrap items-start justify-between gap-2">
									<div>
										<p className="font-medium">
											{r.title} <span className="text-xs uppercase text-slate-500 dark:text-slate-400">{r.request_type}</span>
										</p>
										<p className="text-xs text-slate-500 dark:text-slate-400">
											{fmtDate(r.start_date)} – {fmtDate(r.end_date)} · {r.days} day(s) · {r.category}
										</p>
									</div>
									<ToneBadge tone={LEAVE_TONE[r.status as keyof typeof LEAVE_TONE] ?? "slate"}>{r.status}</ToneBadge>
								</div>
								{r.status === "pending" ? (
									<p className="mt-1 text-xs text-amber-700 dark:text-amber-300">Waiting for a teacher of your section to decide.</p>
								) : null}
								{r.review_note ? (
									<p className="mt-1 text-xs">
										<span className="font-medium">{r.status === "rejected" ? "Reason" : "Note"}:</span> {r.review_note}
										{r.reviewer_name ? ` — ${r.reviewer_name}` : ""}
									</p>
								) : null}
								<button type="button" className={`${secondaryBtn} mt-2`} aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}>
									{open === r.id ? "Hide history" : "Decision history"}
								</button>
								{open === r.id ? <LeaveHistory id={r.id} /> : null}
							</li>
						))}
					</ul>
					<Pager paged={paged} />
				</>
			)}
		</Card>
	)
}
