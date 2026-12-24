"use client"

// Smart Timetable: one-day substitute lectures. Teachers ask, answer and see their
// day; students see their day; admins get a read-only history. The weekly
// timetable is never changed here, and the server decides who is eligible.

import { useState, type FormEvent } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { Badge, Card, ConfirmButton, Field, Notice, inputClass, primaryBtn, secondaryBtn, useAction } from "@/components/institute-admin/ui"
import { STATUS_LABEL, lectureLabel, localToday, smartTimetableEnabled, weekdayOf, type Adjustment, type DayLecture, type Lecture } from "./adjustmentCore"
import type { Role, TimetableEntry } from "./timetableApi"

const API = "/lecture-adjustments"
const tone = { pending: "amber", accepted: "green", declined: "red", cancelled: "slate", closed: "slate" } as const

function DayCard() {
	const [date, setDate] = useState(localToday)
	const res = useApiResource<DayLecture[]>(date ? `${API}/day?date=${date}` : null, { friendlyErrors: true })
	return (
		<Card title="Lectures on a date">
			<Field label="Date">
				<input type="date" className={inputClass} value={date} onChange={(e) => setDate(e.target.value)} />
			</Field>
			<div className="mt-3">
				{res.error ? <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} /> : null}
				{res.loading && !res.data ? <LoadingState /> : null}
				{res.data?.length === 0 ? <EmptyState title="No lectures on this date" /> : null}
				<ul className="space-y-2">
					{res.data?.map((l) => (
						<li key={`${l.start_time}-${l.section_name}-${l.subject_name}`} className="rounded-lg border border-slate-200 px-3 py-2 text-sm dark:border-white/10">
							<span className="font-medium">{lectureLabel(l)}</span>
							<span className="block text-slate-600 dark:text-slate-300">
								{l.teacher_name ?? "No teacher set"}
								{l.adjusted ? ` (substitute for ${l.original_teacher_name ?? "the usual teacher"})` : ""}
							</span>
						</li>
					))}
				</ul>
			</div>
		</Card>
	)
}

function RequestCard({ onDone }: { onDone: () => void }) {
	const slots = useApiResource<TimetableEntry[]>("/timetable/teaching?limit=200", { friendlyErrors: true })
	const [date, setDate] = useState("")
	const [entryId, setEntryId] = useState("")
	const [reason, setReason] = useState("")
	const act = useAction()
	const day = weekdayOf(date)
	const choices = (slots.data ?? []).filter((s) => s.day_of_week === day)

	async function submit(e: FormEvent) {
		e.preventDefault()
		const ok = await act.run(
			"send",
			() => api.post(API, { timetable_entry_id: Number(entryId), date, reason }),
			"Request sent. You will be notified when a teacher answers.",
		)
		if (ok) {
			setEntryId("")
			setReason("")
			onDone()
		}
	}

	return (
		<Card title="Ask for a substitute">
			{slots.error ? <ErrorState message={slots.error} requestId={slots.requestId} onRetry={slots.reload} /> : null}
			<form onSubmit={submit} className="space-y-3">
				<Field label="Date">
					<input type="date" required min={localToday()} className={inputClass} value={date} onChange={(e) => { setDate(e.target.value); setEntryId("") }} />
				</Field>
				<Field label="Lecture" hint={date && slots.data && choices.length === 0 ? "You have no lecture on this weekday." : undefined}>
					<select required className={inputClass} value={entryId} disabled={choices.length === 0} onChange={(e) => setEntryId(e.target.value)}>
						<option value="">Choose a lecture</option>
						{choices.map((s) => (
							<option key={s.id} value={s.id}>
								{lectureLabel({ ...s, date, start_time: s.start_time.slice(0, 5), end_time: s.end_time.slice(0, 5) })}
							</option>
						))}
					</select>
				</Field>
				<Field label="Reason" hint="Shown to your institute admin in the history.">
					<textarea required minLength={3} maxLength={500} rows={2} className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)} />
				</Field>
				<button type="submit" className={primaryBtn} disabled={act.busy !== null}>{act.busy ? "Sending…" : "Send request"}</button>
			</form>
			{act.error ? <Notice kind="error">{act.error}</Notice> : null}
			{act.success ? <Notice kind="success">{act.success}</Notice> : null}
		</Card>
	)
}

function TeacherPanel() {
	const res = useApiResource<Adjustment[]>(`${API}/mine`, { friendlyErrors: true })
	const act = useAction()
	const [dayKey, setDayKey] = useState(0)
	const answer = async (id: number, what: "accept" | "reject" | "cancel", done: string) => {
		await act.run(`${what}-${id}`, () => api.post(`${API}/${id}/${what}`, {}), done)
		// A refused answer (e.g. someone was faster) also changed what is shown.
		res.reload()
		setDayKey((k) => k + 1)
	}
	const offers = (res.data ?? []).filter((a) => a.my_offer === "offered" && a.status === "pending")
	const own = (res.data ?? []).filter((a) => a.requested_by_me)
	return (
		<>
			<Card title="Requests for you">
				{act.error ? <Notice kind="error">{act.error}</Notice> : null}
				{act.success ? <Notice kind="success">{act.success}</Notice> : null}
				{res.error ? <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} /> : null}
				{res.loading && !res.data ? <LoadingState /> : null}
				{res.data && offers.length === 0 ? <EmptyState title="No open requests" /> : null}
				<ul className="space-y-3">
					{offers.map((a) => (
						<li key={a.id} className="rounded-lg border border-slate-200 p-3 text-sm dark:border-white/10">
							<p className="font-medium">{a.lecture.date} · {lectureLabel(a.lecture)}</p>
							<p className="text-slate-600 dark:text-slate-300">For {a.lecture.teacher_name}. The first teacher to accept takes this lecture.</p>
							<div className="mt-2 flex gap-2">
								<button type="button" className={primaryBtn} disabled={act.busy !== null} onClick={() => answer(a.id, "accept", "The lecture is now in your schedule for that date.")}>Accept</button>
								<button type="button" className={secondaryBtn} disabled={act.busy !== null} onClick={() => answer(a.id, "reject", "You declined the request.")}>Decline</button>
							</div>
						</li>
					))}
				</ul>
			</Card>
			<RequestCard onDone={res.reload} />
			{own.length > 0 ? (
				<Card title="Your requests">
					<ul className="space-y-3">
						{own.map((a) => (
							<li key={a.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
								<span>
									{a.lecture.date} · {lectureLabel(a.lecture)}
									{a.substitute_name ? <span className="block text-slate-600 dark:text-slate-300">Taken by {a.substitute_name}</span> : null}
								</span>
								<span className="flex items-center gap-2">
									<Badge tone={tone[a.status]}>{STATUS_LABEL[a.status]}</Badge>
									{a.status === "pending" ? (
										<ConfirmButton label="Cancel request" prompt="Cancel this request?" confirmLabel="Yes, cancel it" disabled={act.busy !== null} onConfirm={() => answer(a.id, "cancel", "The request was cancelled.")} />
									) : null}
								</span>
							</li>
						))}
					</ul>
				</Card>
			) : null}
			<DayCard key={dayKey} />
		</>
	)
}

type AuditRow = {
	id: number
	status: Adjustment["status"]
	reason: string
	created_at: string
	accepted_at: string | null
	requested_by: string | null
	previous_state: Lecture
	updated_state: Lecture | null
	system_generated: boolean
	attendance_records: number
	events: { action: string; actor_name: string | null; system_generated: boolean; detail: string | null; created_at: string }[]
}

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "-")
const PAGE = 20

function AuditPanel() {
	const [offset, setOffset] = useState(0)
	const res = useApiResource<AuditRow[]>(`${API}/audit?limit=${PAGE}&offset=${offset}`, { friendlyErrors: true })
	return (
		<Card title="Lecture adjustments (read-only history)">
			{res.error ? <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} /> : null}
			{res.loading && !res.data ? <LoadingState /> : null}
			{res.data?.length === 0 ? <EmptyState title="No lecture adjustments" /> : null}
			<ul className="space-y-3">
				{res.data?.map((a) => (
					<li key={a.id} className="rounded-lg border border-slate-200 p-3 text-sm dark:border-white/10">
						<div className="flex flex-wrap items-center justify-between gap-2">
							<span className="font-medium">{a.previous_state.date} · {lectureLabel(a.previous_state)}</span>
							<Badge tone={tone[a.status]}>{STATUS_LABEL[a.status]}</Badge>
						</div>
						<dl className="mt-2 grid gap-x-4 gap-y-1 text-slate-600 sm:grid-cols-2 dark:text-slate-300">
							<div><dt className="inline font-medium">Requested by: </dt><dd className="inline">{a.requested_by ?? "-"} ({when(a.created_at)})</dd></div>
							<div><dt className="inline font-medium">Reason: </dt><dd className="inline">{a.reason}</dd></div>
							<div><dt className="inline font-medium">Before: </dt><dd className="inline">{a.previous_state.teacher_name ?? "-"}</dd></div>
							<div><dt className="inline font-medium">After: </dt><dd className="inline">{a.updated_state?.teacher_name ?? "unchanged"}</dd></div>
							<div><dt className="inline font-medium">Accepted: </dt><dd className="inline">{when(a.accepted_at)}{a.system_generated ? " · applied automatically" : ""}</dd></div>
							<div><dt className="inline font-medium">Attendance marked by the substitute: </dt><dd className="inline">{a.attendance_records} student(s)</dd></div>
						</dl>
						<details className="mt-2">
							<summary className="cursor-pointer">Full history</summary>
							<ol className="mt-1 list-decimal space-y-1 pl-5">
								{a.events.map((e, i) => (
									<li key={i}>{when(e.created_at)}: {e.action} by {e.system_generated ? "the system" : (e.actor_name ?? "a deleted account")}{e.detail ? ` (${e.detail})` : ""}</li>
								))}
							</ol>
						</details>
					</li>
				))}
			</ul>
			<div className="mt-3 flex gap-2">
				<button type="button" className={secondaryBtn} disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Newer</button>
				<button type="button" className={secondaryBtn} disabled={(res.data?.length ?? 0) < PAGE} onClick={() => setOffset(offset + PAGE)}>Older</button>
			</div>
		</Card>
	)
}

/** Nothing (and no request) unless the build flag and the server have it on. */
export default function LectureAdjustments({ role }: { role: Role }) {
	const on = smartTimetableEnabled() && role !== "tpo"
	const access = useApiResource<{ enabled: boolean }>(on ? `${API}/access` : null)
	if (!on || !access.data?.enabled) return null
	return (
		<section aria-label="Lecture adjustments" className="mb-8 space-y-4">
			{role === "teacher" ? <TeacherPanel /> : role === "admin" ? <AuditPanel /> : <DayCard />}
		</section>
	)
}
