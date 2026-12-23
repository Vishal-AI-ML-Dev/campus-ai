"use client"

// CA-05.5-05.11 Assignments & grading: lifecycle (draft -> published ->
// closed -> archived, reopen, safe delete), deadlines and late policy, the
// submission list with late / graded state, attachments, grading, audited
// grade corrections and one-time resubmission permission. Every rule is
// enforced by the server; the UI only mirrors it.

import { useEffect, useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import {
	Badge,
	Card,
	ConfirmButton,
	Field,
	Notice,
	Table,
	inputClass,
	primaryBtn,
	secondaryBtn,
	useAction,
} from "@/components/institute-admin/ui"
import {
	API,
	assignmentActions,
	deadlineProblem,
	isoToLocalInput,
	localInputToISO,
	marksProblem,
	query,
	reasonProblem,
	safeHref,
	stateTone,
	statusTone,
	submissionStateLabel,
	type AssignmentStatus,
	type SubmissionState,
} from "./classroomCore"
import type { ClassInfo, ClassroomAssignment, SubmissionDetail, SubmissionRow } from "./classroomApi"
import { DownloadButton, Pager, SectionSelect, SubjectSelect, fmtDateTime, useClasses, usePaged } from "./shared"

const STATUS_FILTERS: (AssignmentStatus | "")[] = ["", "draft", "published", "closed", "archived"]

export default function AssignmentsPanel() {
	const classes = useClasses()
	const [sectionId, setSectionId] = useState<number | null>(null)
	const [statusFilter, setStatusFilter] = useState<AssignmentStatus | "">("")
	const [creating, setCreating] = useState(false)
	const [editing, setEditing] = useState<ClassroomAssignment | null>(null)
	const [openId, setOpenId] = useState<number | null>(null)
	const list = usePaged<ClassroomAssignment>(`${API}/assignments${query({ section_id: sectionId, status: statusFilter })}`, 20)
	const act = useAction()

	if (classes.error) return <ErrorState message={classes.error} onRetry={classes.reload} />
	if (!classes.data) return <LoadingState />
	if (classes.data.length === 0) return <EmptyState title="No classes assigned" description="Assignments can be posted once you are assigned to a section." />

	const transition = (a: ClassroomAssignment, action: string, body?: Record<string, string>) =>
		act.run(
			`${action}-${a.id}`,
			async () => {
				if (action === "delete") await api.delete(`${API}/assignments/${a.id}`)
				else await api.post(`${API}/assignments/${a.id}/${action}`, body ?? {})
				list.reload()
			},
			`Assignment ${action === "delete" ? "deleted" : `${action}${action.endsWith("e") ? "d" : "ed"}`}.`,
		)

	if (openId !== null) {
		return <Submissions assignmentId={openId} onBack={() => { setOpenId(null); list.reload() }} />
	}

	return (
		<div className="space-y-4">
			<Card
				title="Assignments"
				actions={
					<button type="button" className={primaryBtn} onClick={() => { setEditing(null); setCreating((v) => !v) }}>
						{creating ? "Close form" : "New assignment"}
					</button>
				}
			>
				<div className="grid gap-3 sm:grid-cols-2">
					<SectionSelect classes={classes.data} value={sectionId} onChange={setSectionId} allowAll />
					<Field label="Status">
						<select className={inputClass} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value as AssignmentStatus | "")}>
							{STATUS_FILTERS.map((s) => (
								<option key={s || "all"} value={s}>
									{s || "All"}
								</option>
							))}
						</select>
					</Field>
				</div>
				{creating || editing ? (
					<AssignmentForm
						classes={classes.data}
						existing={editing}
						onDone={() => {
							setCreating(false)
							setEditing(null)
							list.reload()
						}}
					/>
				) : null}
			</Card>

			<Card>
				{list.error ? <Notice kind="error">{list.error}</Notice> : null}
				{list.loading && list.rows.length === 0 ? <LoadingState /> : null}
				{!list.loading && list.rows.length === 0 ? (
					<p className="text-sm text-slate-500 dark:text-slate-400">No assignments match these filters.</p>
				) : (
					<ul className="divide-y divide-slate-100 dark:divide-white/5">
						{list.rows.map((a) => {
							const actions = assignmentActions(a.status, a.submitted > 0)
							return (
								<li key={a.id} className="py-3">
									<div className="flex flex-wrap items-start justify-between gap-2">
										<div>
											<p className="font-medium">
												{a.title} <Badge tone={statusTone(a.status)}>{a.status}</Badge>{" "}
												{a.late_policy === "reject" ? <Badge>no late work</Badge> : null}
											</p>
											<p className="text-xs text-slate-500 dark:text-slate-400">
												{a.section_name ?? `Section ${a.section_id}`}
												{a.subject_code ? ` · ${a.subject_code}` : ""} · due {fmtDateTime(a.due_date)}
												{a.late_until ? ` · late until ${fmtDateTime(a.late_until)}` : ""} · max {a.max_marks}
											</p>
											<p className="text-xs text-slate-500 dark:text-slate-400">
												{a.submitted}/{a.roster} submitted · {a.late} late · {a.graded} graded · {a.awaiting_grading} awaiting grading
											</p>
										</div>
										<div className="flex flex-wrap gap-2">
											<button type="button" className={secondaryBtn} onClick={() => setOpenId(a.id)}>
												Submissions
											</button>
											{actions.includes("edit") ? (
												<button type="button" className={secondaryBtn} onClick={() => { setCreating(false); setEditing(a) }}>
													Edit
												</button>
											) : null}
											{actions.includes("publish") ? (
												<button type="button" className={secondaryBtn} disabled={act.busy !== null} onClick={() => transition(a, "publish")}>
													Publish
												</button>
											) : null}
											{actions.includes("close") ? (
												<ConfirmButton label="Close" prompt="Stop accepting submissions?" danger={false} onConfirm={() => transition(a, "close")} />
											) : null}
											{actions.includes("reopen") ? <ReopenButton a={a} onReopen={(due) => transition(a, "reopen", due ? { due_date: due } : {})} /> : null}
											{actions.includes("archive") ? (
												<ConfirmButton label="Archive" prompt="Archive? Submissions and grades are kept." onConfirm={() => transition(a, "archive")} />
											) : null}
											{actions.includes("delete") ? (
												<ConfirmButton label="Delete" prompt="Delete permanently? (only possible without submissions)" onConfirm={() => transition(a, "delete")} />
											) : null}
										</div>
									</div>
								</li>
							)
						})}
					</ul>
				)}
				<Pager paged={list} limit={20} />
				{act.error ? <Notice kind="error">{act.error}</Notice> : null}
				{act.success ? <Notice kind="success">{act.success}</Notice> : null}
			</Card>
		</div>
	)
}

function ReopenButton({ a, onReopen }: { a: ClassroomAssignment; onReopen: (due: string | null) => void }) {
	const [open, setOpen] = useState(false)
	const [due, setDue] = useState("")
	if (!open) {
		return (
			<button type="button" className={secondaryBtn} onClick={() => setOpen(true)}>
				Reopen
			</button>
		)
	}
	const iso = localInputToISO(due)
	const problem = due ? deadlineProblem(iso, a.late_policy, null) : null
	return (
		<span className="inline-flex flex-wrap items-center gap-2 text-xs">
			<label className="inline-flex items-center gap-1">
				New due date (optional)
				<input type="datetime-local" className="rounded border border-slate-200 px-2 py-1 dark:border-white/10 dark:bg-slate-900" value={due} onChange={(e) => setDue(e.target.value)} />
			</label>
			<button type="button" className={secondaryBtn} disabled={problem !== null} onClick={() => { setOpen(false); onReopen(iso) }}>
				Reopen now
			</button>
			<button type="button" className={secondaryBtn} onClick={() => setOpen(false)}>
				Cancel
			</button>
			{problem ? <span className="text-amber-700 dark:text-amber-300">{problem}</span> : null}
		</span>
	)
}

function AssignmentForm({ classes, existing, onDone }: { classes: ClassInfo[]; existing: ClassroomAssignment | null; onDone: () => void }) {
	const [sectionId, setSectionId] = useState<number | null>(existing?.section_id ?? classes[0]?.section_id ?? null)
	const [subjectId, setSubjectId] = useState<number | null>(existing?.subject_id ?? null)
	const [title, setTitle] = useState(existing?.title ?? "")
	const [description, setDescription] = useState(existing?.description ?? "")
	const [due, setDue] = useState(isoToLocalInput(existing?.due_date))
	const [maxMarks, setMaxMarks] = useState(String(existing?.max_marks ?? 100))
	const [latePolicy, setLatePolicy] = useState<"allow" | "reject">(existing?.late_policy ?? "allow")
	const [lateUntil, setLateUntil] = useState(isoToLocalInput(existing?.late_until))
	const act = useAction()
	const cls = classes.find((c) => c.section_id === sectionId)
	const dueISO = localInputToISO(due)
	const lateISO = latePolicy === "allow" ? localInputToISO(lateUntil) : null
	const dueChanged = !existing || dueISO !== existing.due_date
	const problem =
		(!title.trim() ? "Enter a title." : null) ??
		(Number(maxMarks) > 0 ? null : "Maximum marks must be positive.") ??
		deadlineProblem(dueISO, latePolicy, lateISO, new Date(), dueChanged && existing?.status !== "closed")

	const submit = (publish: boolean) =>
		act.run(
			publish ? "publish" : "save",
			async () => {
				if (existing) {
					await api.patch(`${API}/assignments/${existing.id}`, {
						title: title.trim(),
						description: description || null,
						due_date: dueISO,
						max_marks: Number(maxMarks),
						late_policy: latePolicy,
						late_until: lateISO,
						clear_late_until: !lateISO,
					})
				} else {
					await api.post(`${API}/assignments`, {
						section_id: sectionId,
						subject_id: subjectId,
						title: title.trim(),
						description: description || null,
						due_date: dueISO,
						max_marks: Number(maxMarks),
						late_policy: latePolicy,
						late_until: lateISO,
						publish,
					})
				}
				onDone()
			},
		)

	return (
		<div className="mt-4 rounded-xl border border-slate-200 p-4 dark:border-white/10">
			<h3 className="font-medium">{existing ? `Edit "${existing.title}"` : "New assignment"}</h3>
			<div className="mt-2 grid gap-3 sm:grid-cols-2">
				{existing ? null : (
					<>
						<SectionSelect classes={classes} value={sectionId} onChange={(v) => { setSectionId(v); setSubjectId(null) }} />
						<SubjectSelect cls={cls} value={subjectId} onChange={setSubjectId} allowNone />
					</>
				)}
				<Field label="Title">
					<input className={inputClass} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
				</Field>
				<Field label="Maximum marks" hint={existing && existing.graded > 0 ? "Locked: grading has started." : undefined}>
					<input type="number" min={1} className={inputClass} value={maxMarks} disabled={!!existing && existing.graded > 0} onChange={(e) => setMaxMarks(e.target.value)} />
				</Field>
				<Field label="Due date and time">
					<input type="datetime-local" className={inputClass} value={due} onChange={(e) => setDue(e.target.value)} />
				</Field>
				<Field label="Late work">
					<select className={inputClass} value={latePolicy} onChange={(e) => setLatePolicy(e.target.value as "allow" | "reject")}>
						<option value="allow">Accept, marked late</option>
						<option value="reject">Do not accept after the due date</option>
					</select>
				</Field>
				{latePolicy === "allow" ? (
					<Field label="Accept late work until (optional)">
						<input type="datetime-local" className={inputClass} value={lateUntil} onChange={(e) => setLateUntil(e.target.value)} />
					</Field>
				) : null}
				<Field label="Instructions">
					<textarea className={inputClass} rows={3} maxLength={5000} value={description} onChange={(e) => setDescription(e.target.value)} />
				</Field>
			</div>
			{existing ? (
				<p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
					Changing the deadline does not change the late flag of work already submitted.
				</p>
			) : null}
			<div className="mt-3 flex flex-wrap gap-2">
				<button type="button" className={existing ? primaryBtn : secondaryBtn} disabled={problem !== null || act.busy !== null || !sectionId} onClick={() => submit(false)}>
					{existing ? "Save changes" : "Save as draft"}
				</button>
				{existing ? null : (
					<button type="button" className={primaryBtn} disabled={problem !== null || act.busy !== null || !sectionId} onClick={() => submit(true)}>
						Publish
					</button>
				)}
			</div>
			{problem && (title || due) ? <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">{problem}</p> : null}
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
		</div>
	)
}

const STATES: (SubmissionState | "")[] = ["", "pending", "submitted", "late", "graded"]

function Submissions({ assignmentId, onBack }: { assignmentId: number; onBack: () => void }) {
	const a = useApiResource<ClassroomAssignment>(`${API}/assignments/${assignmentId}`)
	const [state, setState] = useState<SubmissionState | "">("")
	const rows = usePaged<SubmissionRow>(`${API}/assignments/${assignmentId}/submissions${query({ state })}`)
	const [openSub, setOpenSub] = useState<number | null>(null)
	return (
		<div className="space-y-4">
			<button type="button" className={secondaryBtn} onClick={onBack}>
				← Back to assignments
			</button>
			<Card title={a.data ? `${a.data.title} - submissions` : "Submissions"}>
				{a.data ? (
					<p className="mb-3 text-sm text-slate-500 dark:text-slate-400">
						Due {fmtDateTime(a.data.due_date)} · max {a.data.max_marks} · {a.data.submitted}/{a.data.roster} submitted · {a.data.awaiting_grading} awaiting grading
					</p>
				) : null}
				<Field label="Show">
					<select className={inputClass} value={state} onChange={(e) => setState(e.target.value as SubmissionState | "")}>
						{STATES.map((s) => (
							<option key={s || "all"} value={s}>
								{s ? submissionStateLabel(s) : "Everyone"}
							</option>
						))}
					</select>
				</Field>
				{rows.error ? <Notice kind="error">{rows.error}</Notice> : null}
				<div className="mt-3">
					<Table head={["Student", "State", "Submitted", "Marks", ""]}>
						{rows.rows.map((r) => (
							<tr key={r.student_id}>
								<td className="px-3 py-2">
									{r.full_name}
									{!r.in_section ? <span className="ml-1 text-xs text-slate-500 dark:text-slate-400">(moved)</span> : null}
								</td>
								<td className="px-3 py-2">
									<Badge tone={stateTone(r.state)}>{submissionStateLabel(r.state)}</Badge>
									{r.revision_no && r.revision_no > 1 ? <span className="ml-1 text-xs">v{r.revision_no}</span> : null}
								</td>
								<td className="px-3 py-2 text-xs">{fmtDateTime(r.submitted_at)}</td>
								<td className="px-3 py-2">{r.marks ?? "-"}</td>
								<td className="px-3 py-2">
									{r.submission_id ? (
										<button type="button" className={secondaryBtn} onClick={() => setOpenSub(openSub === r.submission_id ? null : r.submission_id)}>
											{openSub === r.submission_id ? "Close" : r.state === "graded" ? "Review" : "Grade"}
										</button>
									) : null}
								</td>
							</tr>
						))}
					</Table>
				</div>
				<Pager paged={rows} />
			</Card>
			{openSub !== null ? (
				<SubmissionCard
					key={openSub}
					submissionId={openSub}
					onChanged={() => {
						rows.reload()
						a.reload()
					}}
				/>
			) : null}
		</div>
	)
}

function SubmissionCard({ submissionId, onChanged }: { submissionId: number; onChanged: () => void }) {
	const detail = useApiResource<SubmissionDetail>(`${API}/submissions/${submissionId}`)
	const [marks, setMarks] = useState("")
	const [feedback, setFeedback] = useState("")
	const [reason, setReason] = useState("")
	const act = useAction()
	useEffect(() => {
		if (!detail.data) return
		setMarks(detail.data.marks === null ? "" : String(detail.data.marks))
		setFeedback(detail.data.feedback ?? "")
		setReason("")
	}, [detail.data])
	if (detail.error) return <ErrorState message={detail.error} onRetry={detail.reload} />
	if (!detail.data) return <LoadingState />
	const d = detail.data
	const graded = d.status === "graded"
	const mProblem = marksProblem(marks, d.max_marks)
	const rProblem = graded ? reasonProblem(reason) : null
	const current = d.attachments.filter((x) => x.revision_no === d.revision_no)
	const refresh = () => {
		detail.reload()
		onChanged()
	}

	return (
		<Card title={`${d.student_name ?? "Student"} - version ${d.revision_no}`}>
			<p className="text-xs text-slate-500 dark:text-slate-400">
				Submitted {fmtDateTime(d.submitted_at)} {d.is_late ? <Badge tone="amber">late</Badge> : null}
				{graded ? ` · graded ${fmtDateTime(d.graded_at)}` : ""}
			</p>
			{d.content ? <p className="mt-3 whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm dark:bg-white/5">{d.content}</p> : null}
			{d.link ? (
				<p className="mt-2 break-all text-sm">
					Link:{" "}
					{safeHref(d.link) ? (
						<a className="text-indigo-600 underline dark:text-indigo-300" href={safeHref(d.link) as string} target="_blank" rel="noopener noreferrer nofollow">
							{d.link}
						</a>
					) : (
						<span>{d.link}</span>
					)}
				</p>
			) : null}
			{current.length > 0 ? (
				<div className="mt-2 flex flex-wrap gap-2">
					{current.map((x) => (
						<DownloadButton key={x.id} attachmentId={x.id} filename={x.filename} />
					))}
				</div>
			) : null}

			<div className="mt-4 grid gap-3 sm:grid-cols-2">
				<Field label={`Marks (out of ${d.max_marks})`}>
					<input type="number" min={0} max={d.max_marks} step="0.5" className={inputClass} value={marks} onChange={(e) => setMarks(e.target.value)} />
				</Field>
				<Field label="Feedback">
					<textarea className={inputClass} rows={2} maxLength={2000} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
				</Field>
				{graded ? (
					<Field label="Reason for the correction (required, audited)">
						<input className={inputClass} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
					</Field>
				) : null}
			</div>
			<div className="mt-3 flex flex-wrap gap-2">
				{graded ? (
					<button
						type="button"
						className={primaryBtn}
						disabled={mProblem !== null || rProblem !== null || act.busy !== null}
						onClick={() =>
							act.run("correct", async () => {
								await api.post(`${API}/submissions/${d.id}/correct-grade`, {
									marks: Number(marks),
									feedback: feedback || null,
									reason: reason.trim(),
									expected_marks: d.marks,
								})
								refresh()
							}, "Grade corrected.")
						}
					>
						Save correction
					</button>
				) : (
					<button
						type="button"
						className={primaryBtn}
						disabled={mProblem !== null || act.busy !== null}
						onClick={() =>
							act.run("grade", async () => {
								await api.post(`${API}/submissions/${d.id}/grade`, { marks: Number(marks), feedback: feedback || null })
								refresh()
							}, "Graded.")
						}
					>
						Save grade
					</button>
				)}
				{graded ? (
					<ConfirmButton
						label={d.resubmission_allowed ? "Withdraw resubmission permission" : "Allow one resubmission"}
						prompt={d.resubmission_allowed ? "Lock the submission again?" : "Let the student submit once more? This grade is kept in the history."}
						danger={false}
						onConfirm={() =>
							act.run("resub", async () => {
								await api.post(`${API}/submissions/${d.id}/resubmission`, { allow: !d.resubmission_allowed })
								refresh()
							})
						}
					/>
				) : null}
			</div>
			{marks && mProblem ? <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">{mProblem}</p> : null}
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			{act.success ? <Notice kind="success">{act.success}</Notice> : null}

			{d.revisions.length > 0 || d.grade_events.length > 0 ? (
				<details className="mt-4 text-sm">
					<summary className="cursor-pointer font-medium">History ({d.revisions.length} earlier version(s), {d.grade_events.length} grading event(s))</summary>
					<ul className="mt-2 space-y-1 text-xs text-slate-600 dark:text-slate-300">
						{d.revisions.map((r) => (
							<li key={`r${r.revision_no}`}>
								Version {r.revision_no}: submitted {fmtDateTime(r.submitted_at)}
								{r.is_late ? " (late)" : ""} · {r.marks !== null ? `graded ${r.marks}` : "not graded"}
								{r.feedback ? ` - "${r.feedback}"` : ""}
							</li>
						))}
						{d.grade_events.map((e) => (
							<li key={`e${e.id}`}>
								{fmtDateTime(e.created_at)} · {e.kind} (v{e.revision_no}) by {e.actor_name ?? "unknown"}: {e.old_marks ?? "-"} → {e.new_marks}
								{e.reason ? ` - ${e.reason}` : ""}
							</li>
						))}
					</ul>
				</details>
			) : null}
			{d.attachments.length > current.length ? (
				<div className="mt-3 flex flex-wrap gap-2 text-xs">
					<span className="text-slate-500 dark:text-slate-400">Earlier files:</span>
					{d.attachments
						.filter((x) => x.revision_no !== d.revision_no)
						.map((x) => (
							<DownloadButton key={x.id} attachmentId={x.id} filename={`${x.filename} (v${x.revision_no})`} />
						))}
				</div>
			) : null}
		</Card>
	)
}
