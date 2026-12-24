"use client"

// CA-05 student submission box (used inside the existing student Assignments
// panel when the build flag is on). Shows the server's view of the deadline,
// late status, lock after grading and history, and submits text / link / ONE
// file as multipart to /classroom/my/assignments/{id}/submit. The server
// validates the file type, content signature and size. If the institute's
// server feature is off (404), the existing form is shown instead.

import { useRef, useState, type ReactNode } from "react"
import { api, ApiError } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { LoadingState } from "@/components/ui/states"
import { Badge, Notice, inputClass, primaryBtn } from "@/components/institute-admin/ui"
import { API, ATTACHMENT_EXTENSIONS, fileProblem, safeHref } from "./classroomCore"
import type { MyAssignment } from "./classroomApi"
import { DownloadButton, fmtDateTime } from "./shared"

export default function StudentSubmitBox({
	assignmentId,
	onSubmitted,
	legacy,
}: {
	assignmentId: number
	onSubmitted: () => void
	legacy: ReactNode
}) {
	const mine = useApiResource<MyAssignment>(`${API}/my/assignments/${assignmentId}`)
	const [content, setContent] = useState("")
	const [link, setLink] = useState("")
	const [file, setFile] = useState<File | null>(null)
	const [busy, setBusy] = useState(false)
	const [error, setError] = useState<string | null>(null)
	const [ok, setOk] = useState<string | null>(null)
	const fileInput = useRef<HTMLInputElement>(null)

	if (mine.error === "Not Found") return <>{legacy}</>
	if (mine.error) return <Notice kind="error">{mine.error}</Notice>
	if (!mine.data) return <LoadingState />
	const m = mine.data
	const s = m.submission
	const fProblem = file ? fileProblem(file.name, file.size) : null
	const canSend = m.can_submit && !busy && !fProblem && (content.trim() || link.trim() || file)

	const submit = async () => {
		setBusy(true)
		setError(null)
		setOk(null)
		try {
			const form = new FormData()
			if (content.trim()) form.append("content", content)
			if (link.trim()) form.append("link", link.trim())
			if (file) form.append("file", file)
			await api.postFile(`${API}/my/assignments/${assignmentId}/submit`, form)
			setContent("")
			setLink("")
			setFile(null)
			if (fileInput.current) fileInput.current.value = ""
			setOk("Submitted.")
			mine.reload()
			onSubmitted()
		} catch (e) {
			setError(e instanceof ApiError ? e.message : "Failed to submit")
		} finally {
			setBusy(false)
		}
	}

	return (
		<div className="mt-3 space-y-3 text-sm">
			<p className="text-xs text-slate-500 dark:text-slate-400">
				{m.accepting_submissions
					? m.would_be_late
						? `The due date has passed - a submission now is marked late${m.late_until ? ` (accepted until ${fmtDateTime(m.late_until)})` : ""}.`
						: `Open until ${fmtDateTime(m.due_date)}${m.late_policy === "reject" ? " - late work is not accepted" : ""}.`
					: `Not accepting submissions: ${m.closed_reason ?? "closed"}.`}
			</p>

			{s ? (
				<div className="rounded-md border border-slate-200 p-3 dark:border-white/10">
					<p className="text-xs text-slate-500 dark:text-slate-400">
						Your version {s.revision_no}, submitted {fmtDateTime(s.submitted_at)} {s.is_late ? <Badge tone="amber">late</Badge> : null}
					</p>
					{s.content ? <p className="mt-1 whitespace-pre-wrap">{s.content}</p> : null}
					{s.link ? (
						safeHref(s.link) ? (
							<a className="mt-1 block break-all text-indigo-600 underline dark:text-indigo-300" href={safeHref(s.link) as string} target="_blank" rel="noopener noreferrer nofollow">
								{s.link}
							</a>
						) : (
							<p className="mt-1 break-all">{s.link}</p>
						)
					) : null}
					{s.attachment ? (
						<div className="mt-2">
							<DownloadButton attachmentId={s.attachment.id} filename={s.attachment.filename} />
						</div>
					) : null}
					{s.status === "graded" ? (
						<p className="mt-2 text-emerald-700 dark:text-emerald-300">
							Score: {s.marks} / {m.max_marks}
							{s.feedback ? ` - ${s.feedback}` : ""}
						</p>
					) : null}
				</div>
			) : null}

			{s?.status === "graded" && !m.can_submit ? (
				<p className="text-xs text-slate-500 dark:text-slate-400">
					This work has been graded and is locked. Your teacher can allow a resubmission.
				</p>
			) : null}
			{s?.status === "graded" && m.can_submit ? (
				<p className="text-xs text-amber-700 dark:text-amber-300">
					Your teacher allowed one resubmission. Your current grade is kept in your history and the new version will be graded again.
				</p>
			) : null}

			{m.can_submit ? (
				<div className="space-y-2">
					<label className="block">
						<span className="sr-only">Your answer or notes</span>
						<textarea className={inputClass} rows={2} maxLength={10000} placeholder="Your answer / notes" value={content} onChange={(e) => setContent(e.target.value)} />
					</label>
					<label className="block">
						<span className="sr-only">Link</span>
						<input className={inputClass} maxLength={500} placeholder="Link (https://…)" value={link} onChange={(e) => setLink(e.target.value)} />
					</label>
					<label className="block text-xs text-slate-500 dark:text-slate-400">
						Attach one file ({ATTACHMENT_EXTENSIONS.join(", ")}; up to 10 MB)
						<input
							ref={fileInput}
							type="file"
							accept={ATTACHMENT_EXTENSIONS.join(",")}
							className="mt-1 block w-full text-sm"
							onChange={(e) => setFile(e.target.files?.[0] ?? null)}
						/>
					</label>
					{fProblem ? <p role="alert" className="text-xs text-red-700 dark:text-red-300">{fProblem}</p> : null}
					<button type="button" className={primaryBtn} disabled={!canSend} onClick={submit}>
						{busy ? "Submitting…" : s ? "Submit new version" : "Submit"}
					</button>
				</div>
			) : null}

			{m.revisions.length > 0 ? (
				<details>
					<summary className="cursor-pointer text-xs font-medium">Earlier versions ({m.revisions.length})</summary>
					<ul className="mt-1 space-y-1 text-xs text-slate-600 dark:text-slate-300">
						{m.revisions.map((r) => (
							<li key={r.revision_no}>
								Version {r.revision_no}: {fmtDateTime(r.submitted_at)}
								{r.is_late ? " (late)" : ""}
								{r.marks !== null ? ` - graded ${r.marks}/${m.max_marks}` : ""}
								{r.feedback ? ` - "${r.feedback}"` : ""}
							</li>
						))}
					</ul>
				</details>
			) : null}
			{error ? <Notice kind="error">{error}</Notice> : null}
			{ok ? <Notice kind="success">{ok}</Notice> : null}
		</div>
	)
}
