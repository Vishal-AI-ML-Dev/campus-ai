"use client"

// CA-05.12 Results: prepare draft results for a subject in a section (students
// do not see drafts), publish them, and correct a published result with a
// reason (old and new values kept in the history).

import { useEffect, useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Badge, Card, ConfirmButton, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, useAction } from "@/components/institute-admin/ui"
import { API, marksProblem, query, reasonProblem } from "./classroomCore"
import type { ResultEvent, ResultRow, ResultsReport } from "./classroomApi"
import { Pager, SectionSelect, SubjectSelect, fmtDateTime, useClasses, usePaged } from "./shared"

export default function ResultsPanel() {
	const classes = useClasses()
	const [sectionId, setSectionId] = useState<number | null>(null)
	const [subjectId, setSubjectId] = useState<number | null>(null)
	useEffect(() => {
		if (sectionId === null && classes.data && classes.data.length > 0) setSectionId(classes.data[0].section_id)
	}, [classes.data, sectionId])
	const cls = classes.data?.find((c) => c.section_id === sectionId)
	useEffect(() => {
		if (cls && subjectId === null && cls.subjects.length > 0) setSubjectId(cls.subjects[0].id)
	}, [cls, subjectId])

	if (classes.error) return <ErrorState message={classes.error} onRetry={classes.reload} />
	if (!classes.data) return <LoadingState />
	if (classes.data.length === 0) return <EmptyState title="No classes assigned" description="Results are prepared for the subjects you teach." />
	return (
		<div className="space-y-4">
			<Card>
				<div className="grid gap-3 sm:grid-cols-2">
					<SectionSelect classes={classes.data} value={sectionId} onChange={(v) => { setSectionId(v); setSubjectId(null) }} />
					<SubjectSelect cls={cls} value={subjectId} onChange={setSubjectId} />
				</div>
				{cls && cls.subjects.length === 0 ? (
					<p className="mt-3 text-sm text-slate-500 dark:text-slate-400">You are not assigned a subject in this section.</p>
				) : null}
			</Card>
			{sectionId && subjectId ? <ResultsTable key={`${sectionId}-${subjectId}`} sectionId={sectionId} subjectId={subjectId} /> : null}
		</div>
	)
}

function ResultsTable({ sectionId, subjectId }: { sectionId: number; subjectId: number }) {
	const rows = usePaged<ResultRow>(`${API}/results${query({ subject_id: subjectId, section_id: sectionId })}`)
	const report = useApiResource<ResultsReport>(`${API}/reports/results${query({ subject_id: subjectId, section_id: sectionId })}`)
	const [editing, setEditing] = useState<ResultRow | null>(null)
	const act = useAction()
	const refresh = () => {
		rows.reload()
		report.reload()
	}
	return (
		<Card
			title="Results"
			actions={
				report.data && report.data.draft > 0 ? (
					<ConfirmButton
						label={`Publish ${report.data.draft} draft(s)`}
						prompt="Publish these results to the students? Later changes need a reason."
						danger={false}
						onConfirm={() =>
							act.run("publish", async () => {
								const out = await api.post<{ published: number }>(`${API}/results/publish`, { subject_id: subjectId, section_id: sectionId })
								refresh()
								act.setSuccess(`Published ${out.published} result(s).`)
							})
						}
					/>
				) : null
			}
		>
			{report.data ? (
				<p className="mb-3 text-sm text-slate-500 dark:text-slate-400">
					{report.data.published} published · {report.data.draft} draft · {report.data.missing} missing
					{report.data.average_percentage !== null ? ` · average ${report.data.average_percentage}%` : ""} · {report.data.pass_count} at or above 40%
				</p>
			) : null}
			{rows.error ? <Notice kind="error">{rows.error}</Notice> : null}
			<Table head={["Student", "Marks", "Grade point", "Status", ""]}>
				{rows.rows.map((r) => (
					<tr key={r.student_id}>
						<td className="px-3 py-2">{r.full_name}</td>
						<td className="px-3 py-2">{r.result ? `${r.result.marks_obtained}/${r.result.max_marks}` : "-"}</td>
						<td className="px-3 py-2">{r.result?.grade_point ?? "-"}</td>
						<td className="px-3 py-2">
							{r.result ? <Badge tone={r.result.status === "published" ? "green" : "amber"}>{r.result.status}</Badge> : <Badge>missing</Badge>}
						</td>
						<td className="px-3 py-2">
							<button type="button" className={secondaryBtn} onClick={() => setEditing(editing?.student_id === r.student_id ? null : r)}>
								{editing?.student_id === r.student_id ? "Close" : r.result?.status === "published" ? "Correct" : r.result ? "Edit draft" : "Enter"}
							</button>
						</td>
					</tr>
				))}
			</Table>
			<Pager paged={rows} />
			{editing ? (
				<ResultForm
					key={editing.student_id}
					row={editing}
					subjectId={subjectId}
					onDone={() => {
						setEditing(null)
						refresh()
					}}
				/>
			) : null}
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			{act.success ? <Notice kind="success">{act.success}</Notice> : null}
		</Card>
	)
}

function ResultForm({ row, subjectId, onDone }: { row: ResultRow; subjectId: number; onDone: () => void }) {
	const r = row.result
	const published = r?.status === "published"
	const [marks, setMarks] = useState(r ? String(r.marks_obtained) : "")
	const [max, setMax] = useState(r ? String(r.max_marks) : "100")
	const [reason, setReason] = useState("")
	const history = useApiResource<ResultEvent[]>(r ? `${API}/results/${r.id}/history` : null)
	const act = useAction()
	const maxN = Number(max)
	const problem = (maxN > 0 ? null : "Maximum marks must be positive.") ?? marksProblem(marks, maxN) ?? (published ? reasonProblem(reason) : null)
	return (
		<div className="mt-4 rounded-xl border border-slate-200 p-4 dark:border-white/10">
			<h4 className="font-medium">
				{row.full_name} - {published ? "correct a published result" : r ? "edit draft" : "enter a draft result"}
			</h4>
			<div className="mt-2 grid gap-3 sm:grid-cols-3">
				<Field label="Marks obtained">
					<input type="number" min={0} className={inputClass} value={marks} onChange={(e) => setMarks(e.target.value)} />
				</Field>
				<Field label="Out of">
					<input type="number" min={1} className={inputClass} value={max} onChange={(e) => setMax(e.target.value)} />
				</Field>
				{published ? (
					<Field label="Reason (required, audited)">
						<input className={inputClass} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
					</Field>
				) : null}
			</div>
			<button
				type="button"
				className={`${primaryBtn} mt-3`}
				disabled={problem !== null || act.busy !== null}
				onClick={() =>
					act.run("save", async () => {
						if (published && r) {
							await api.post(`${API}/results/${r.id}/correct`, {
								marks_obtained: Number(marks),
								max_marks: maxN,
								reason: reason.trim(),
								expected_marks: r.marks_obtained,
							})
						} else {
							await api.post(`${API}/results`, { student_id: row.student_id, subject_id: subjectId, marks_obtained: Number(marks), max_marks: maxN })
						}
						onDone()
					})
				}
			>
				{published ? "Save correction" : "Save draft"}
			</button>
			{(marks || reason) && problem ? <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">{problem}</p> : null}
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			{history.data && history.data.length > 0 ? (
				<ul className="mt-3 space-y-1 text-xs text-slate-600 dark:text-slate-300">
					{history.data.map((e) => (
						<li key={e.id}>
							{fmtDateTime(e.created_at)} · {e.kind.replace("_", " ")} by {e.actor_name ?? "unknown"}
							{e.old_marks !== null ? `: ${e.old_marks}/${e.old_max_marks} → ${e.new_marks}/${e.new_max_marks}` : e.new_marks !== null ? `: ${e.new_marks}/${e.new_max_marks}` : ""}
							{e.reason ? ` - ${e.reason}` : ""}
						</li>
					))}
				</ul>
			) : null}
		</div>
	)
}
