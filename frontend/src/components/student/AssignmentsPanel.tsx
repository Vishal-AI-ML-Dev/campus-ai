"use client"

// CA-06.6-.9: assignment dashboard (server-computed states), and marks &
// feedback with grade history and earlier versions. Submitting reuses the
// existing assignment page (legacy form, or the CA-05 submission box with
// attachments when the classroom feature is on) - no second submit flow.

import { useState } from "react"
import Link from "next/link"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Card, Field, inputClass, secondaryBtn } from "@/components/institute-admin/ui"
import { API, ASSIGNMENT_BUCKETS, dueText, fmtDateTime, query, stateTone, type BucketId } from "./studentCore"
import type { StudentAssignment, StudentGrade } from "./studentApi"
import { Pager, ToneBadge, usePaged } from "./shared"

type Summary = { counts: Record<string, number>; subjects: { id: number; name: string }[]; has_section: boolean }

export function AssignmentsPanel() {
	const [bucket, setBucket] = useState<BucketId>("pending")
	const [q, setQ] = useState("")
	const [subject, setSubject] = useState("")
	const summary = useApiResource<Summary>(`${API}/assignments/summary`)
	const paged = usePaged<StudentAssignment>(`${API}/assignments${query({ bucket, q: q.trim(), subject_id: subject })}`)
	if (summary.error) return <ErrorState message={summary.error} requestId={summary.requestId} onRetry={summary.reload} />
	if (summary.data && !summary.data.has_section) {
		return <EmptyState title="You are not in a section yet" description="Assignments appear once your institute assigns you to a section." />
	}
	return (
		<div className="space-y-4">
			<div className="-mx-4 overflow-x-auto px-4">
				<div className="flex gap-2 pb-1" role="group" aria-label="Assignment status">
					{ASSIGNMENT_BUCKETS.map((b) => (
						<button
							key={b.id}
							type="button"
							aria-pressed={bucket === b.id}
							onClick={() => setBucket(b.id)}
							className={`whitespace-nowrap rounded-full px-3 py-1.5 text-sm ${
								bucket === b.id ? "bg-indigo-500 text-white" : "border border-slate-200 hover:bg-slate-100 dark:border-white/10 dark:hover:bg-white/10"
							}`}
						>
							{b.label}
							{summary.data ? <span className="ml-1 opacity-75">({summary.data.counts[b.id] ?? 0})</span> : null}
						</button>
					))}
				</div>
			</div>
			<div className="grid gap-3 sm:grid-cols-2">
				<Field label="Search">
					<input type="search" className={inputClass} value={q} maxLength={100} placeholder="Title or subject" onChange={(e) => setQ(e.target.value)} />
				</Field>
				<Field label="Subject">
					<select className={inputClass} value={subject} onChange={(e) => setSubject(e.target.value)}>
						<option value="">All subjects</option>
						{(summary.data?.subjects ?? []).map((s) => (
							<option key={s.id} value={s.id}>
								{s.name}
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
				<EmptyState title="Nothing here" description="No assignments match this view." />
			) : (
				<>
					<ul className="space-y-3">
						{paged.rows.map((a) => (
							<li key={a.id} className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-slate-900">
								<div className="flex flex-wrap items-start justify-between gap-2">
									<div>
										<p className="font-medium">{a.title}</p>
										<p className="text-xs text-slate-500 dark:text-slate-400">
											{a.subject_name ?? "General"} · due {fmtDateTime(a.due_date)}
											{a.state === "upcoming" || a.state === "overdue" ? ` (${dueText(a.due_date)})` : ""} · max {a.max_marks}
										</p>
									</div>
									<ToneBadge tone={stateTone(a.state)}>{a.state_label}</ToneBadge>
								</div>
								{a.description ? <p className="mt-2 line-clamp-3 whitespace-pre-wrap text-sm text-slate-600 dark:text-slate-300">{a.description}</p> : null}
								<div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-slate-500 dark:text-slate-400">
									{a.submitted_at ? <span>Submitted {fmtDateTime(a.submitted_at)}{a.is_late ? " (late)" : ""}</span> : null}
									{a.revision_no && a.revision_no > 1 ? <span>Version {a.revision_no}</span> : null}
									{a.marks !== null ? (
										<span className="font-semibold text-emerald-600 dark:text-emerald-300">
											{a.marks} / {a.max_marks}
										</span>
									) : null}
									{a.late_policy === "reject" && a.state === "upcoming" ? <span>No late submissions</span> : null}
								</div>
								{a.feedback ? (
									<p className="mt-2 rounded-lg bg-emerald-500/10 p-2 text-sm">
										<span className="font-medium">Feedback: </span>
										{a.feedback}
									</p>
								) : null}
								{a.accepting ? (
									<Link href="/dashboard/assignments" className={`${secondaryBtn} mt-3 inline-block`}>
										{a.state === "resubmission_open" ? "Resubmit" : "Open and submit"}
									</Link>
								) : null}
							</li>
						))}
					</ul>
					<Pager paged={paged} />
				</>
			)}
		</div>
	)
}

export function GradesPanel() {
	const paged = usePaged<StudentGrade>(`${API}/grades`)
	const [open, setOpen] = useState<number | null>(null)
	if (paged.error) return <ErrorState message={paged.error} onRetry={paged.reload} />
	if (paged.loading && paged.rows.length === 0) return <LoadingState />
	if (paged.rows.length === 0) return <EmptyState title="No graded work yet" description="Marks and feedback appear here as soon as your teacher grades a submission." />
	return (
		<Card title="Marks & feedback">
			<ul className="divide-y divide-slate-100 dark:divide-white/5">
				{paged.rows.map((g) => (
					<li key={g.submission_id} className="py-3">
						<div className="flex flex-wrap items-start justify-between gap-2">
							<div>
								<p className="font-medium">{g.assignment_title}</p>
								<p className="text-xs text-slate-500 dark:text-slate-400">
									{g.subject_name ?? "General"} · graded {fmtDateTime(g.graded_at)}
									{g.revision_no > 1 ? ` · version ${g.revision_no}` : ""}
									{g.is_late ? " · submitted late" : ""}
								</p>
							</div>
							<div className="text-right">
								<p className="text-lg font-semibold">
									{g.marks} / {g.max_marks}
								</p>
								{g.corrected ? <ToneBadge tone="amber">Corrected</ToneBadge> : null}
							</div>
						</div>
						{g.feedback ? <p className="mt-1 whitespace-pre-wrap text-sm text-slate-600 dark:text-slate-300">{g.feedback}</p> : null}
						{g.history.length > 1 || g.earlier_versions.length > 0 ? (
							<button type="button" className={`${secondaryBtn} mt-2`} aria-expanded={open === g.submission_id}
								onClick={() => setOpen(open === g.submission_id ? null : g.submission_id)}>
								{open === g.submission_id ? "Hide history" : "Show grade history"}
							</button>
						) : null}
						{open === g.submission_id ? (
							<div className="mt-2 space-y-2 rounded-xl bg-slate-50 p-3 text-xs dark:bg-white/5">
								<ul className="space-y-1">
									{g.history.map((h, i) => (
										<li key={i}>
											{fmtDateTime(h.at)} · {h.kind} (version {h.revision_no}):{" "}
											{h.old_marks !== null ? `${h.old_marks} → ` : ""}
											{h.new_marks}
											{h.reason ? ` · reason: ${h.reason}` : ""}
										</li>
									))}
								</ul>
								{g.earlier_versions.length > 0 ? (
									<div>
										<p className="font-medium">Earlier versions (kept, never erased)</p>
										<ul className="mt-1 space-y-1">
											{g.earlier_versions.map((v) => (
												<li key={v.revision_no}>
													Version {v.revision_no}: submitted {fmtDateTime(v.submitted_at)}
													{v.marks !== null ? ` · ${v.marks} marks` : " · not graded"}
													{v.feedback ? ` · "${v.feedback}"` : ""}
												</li>
											))}
										</ul>
									</div>
								) : null}
							</div>
						) : null}
					</li>
				))}
			</ul>
			<Pager paged={paged} />
		</Card>
	)
}
