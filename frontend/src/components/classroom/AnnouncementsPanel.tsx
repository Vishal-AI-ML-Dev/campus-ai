"use client"

// CA-05.13 Section announcements: draft -> published -> archived, only for the
// caller's sections. Published posts reach that section's students through the
// existing Announcements page and notifications.

import { useState } from "react"
import { api } from "@/lib/api"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Badge, Card, ConfirmButton, Field, Notice, inputClass, primaryBtn, secondaryBtn, useAction } from "@/components/institute-admin/ui"
import { API, query, statusTone } from "./classroomCore"
import type { SectionAnnouncement } from "./classroomApi"
import { Pager, SectionSelect, fmtDateTime, useClasses, usePaged } from "./shared"

export default function AnnouncementsPanel() {
	const classes = useClasses()
	const [filterSection, setFilterSection] = useState<number | null>(null)
	const [editing, setEditing] = useState<SectionAnnouncement | "new" | null>(null)
	const list = usePaged<SectionAnnouncement>(`${API}/announcements${query({ section_id: filterSection })}`, 20)
	const act = useAction()
	if (classes.error) return <ErrorState message={classes.error} onRetry={classes.reload} />
	if (!classes.data) return <LoadingState />
	if (classes.data.length === 0) return <EmptyState title="No classes assigned" description="You can post announcements to the sections you are assigned to." />

	const step = (a: SectionAnnouncement, action: "publish" | "archive") =>
		act.run(`${action}-${a.id}`, async () => {
			await api.post(`${API}/announcements/${a.id}/${action}`)
			list.reload()
		}, action === "publish" ? "Published - the section's students were notified." : "Archived.")

	return (
		<div className="space-y-4">
			<Card
				title="Section announcements"
				actions={
					<button type="button" className={primaryBtn} onClick={() => setEditing(editing === "new" ? null : "new")}>
						{editing === "new" ? "Close form" : "New announcement"}
					</button>
				}
			>
				<SectionSelect classes={classes.data} value={filterSection} onChange={setFilterSection} allowAll label="Show section" />
				{editing ? (
					<AnnouncementForm
						key={editing === "new" ? "new" : editing.id}
						existing={editing === "new" ? null : editing}
						classes={classes.data}
						onDone={() => {
							setEditing(null)
							list.reload()
						}}
					/>
				) : null}
			</Card>
			<Card>
				{list.error ? <Notice kind="error">{list.error}</Notice> : null}
				{list.rows.length === 0 && !list.loading ? (
					<p className="text-sm text-slate-500 dark:text-slate-400">No section announcements yet.</p>
				) : (
					<ul className="divide-y divide-slate-100 dark:divide-white/5">
						{list.rows.map((a) => (
							<li key={a.id} className="py-3">
								<div className="flex flex-wrap items-start justify-between gap-2">
									<div className="min-w-0">
										<p className="font-medium">
											{a.title} <Badge tone={statusTone(a.status)}>{a.status}</Badge>
										</p>
										<p className="text-xs text-slate-500 dark:text-slate-400">
											{a.section_name ?? `Section ${a.section_id}`} · by {a.author_name ?? "-"} · {fmtDateTime(a.published_at ?? a.created_at)}
										</p>
										<p className="mt-1 whitespace-pre-wrap text-sm">{a.body}</p>
									</div>
									<div className="flex flex-wrap gap-2">
										{a.status !== "archived" ? (
											<button type="button" className={secondaryBtn} onClick={() => setEditing(a)}>
												Edit
											</button>
										) : null}
										{a.status === "draft" ? (
											<button type="button" className={secondaryBtn} disabled={act.busy !== null} onClick={() => step(a, "publish")}>
												Publish
											</button>
										) : null}
										{a.status !== "archived" ? (
											<ConfirmButton label="Archive" prompt="Hide this announcement from students?" onConfirm={() => step(a, "archive")} />
										) : null}
									</div>
								</div>
							</li>
						))}
					</ul>
				)}
				<Pager paged={list} limit={20} />
				{act.error ? <Notice kind="error">{act.error}</Notice> : null}
				{act.success ? <Notice kind="success">{act.success}</Notice> : null}
			</Card>
		</div>
	)
}

function AnnouncementForm({
	existing,
	classes,
	onDone,
}: {
	existing: SectionAnnouncement | null
	classes: Parameters<typeof SectionSelect>[0]["classes"]
	onDone: () => void
}) {
	const [sectionId, setSectionId] = useState<number | null>(existing?.section_id ?? classes[0]?.section_id ?? null)
	const [title, setTitle] = useState(existing?.title ?? "")
	const [body, setBody] = useState(existing?.body ?? "")
	const act = useAction()
	const ok = title.trim().length > 0 && body.trim().length > 0 && sectionId !== null
	const save = (publish: boolean) =>
		act.run("save", async () => {
			if (existing) await api.patch(`${API}/announcements/${existing.id}`, { title: title.trim(), body })
			else await api.post(`${API}/announcements`, { section_id: sectionId, title: title.trim(), body, publish })
			onDone()
		})
	return (
		<div className="mt-4 rounded-xl border border-slate-200 p-4 dark:border-white/10">
			<div className="grid gap-3 sm:grid-cols-2">
				{existing ? null : <SectionSelect classes={classes} value={sectionId} onChange={setSectionId} />}
				<Field label="Title">
					<input className={inputClass} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
				</Field>
				<Field label="Message">
					<textarea className={inputClass} rows={4} maxLength={5000} value={body} onChange={(e) => setBody(e.target.value)} />
				</Field>
			</div>
			<div className="mt-3 flex flex-wrap gap-2">
				<button type="button" className={existing ? primaryBtn : secondaryBtn} disabled={!ok || act.busy !== null} onClick={() => save(false)}>
					{existing ? "Save changes" : "Save as draft"}
				</button>
				{existing ? null : (
					<button type="button" className={primaryBtn} disabled={!ok || act.busy !== null} onClick={() => save(true)}>
						Publish now
					</button>
				)}
			</div>
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
		</div>
	)
}
