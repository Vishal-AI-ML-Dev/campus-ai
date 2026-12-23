"use client"

// CA-04.4 academic years + CA-04.5 terms/semesters. Client checks mirror the
// server rules (dates in order, terms inside their year); the server stays
// authoritative for overlaps and uniqueness.

import { useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, dateRangeProblem, query, termRangeProblem } from "./instituteAdminCore"
import type { AcademicTerm, AcademicYear, YearStatus } from "./instituteAdminApi"
import { Badge, Card, ConfirmButton, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, td, useAction } from "./ui"

const STATUSES: YearStatus[] = ["planned", "active", "closed"]

export default function CalendarPanel() {
	const years = useApiResource<AcademicYear[]>(`${API}/academic-years`)
	const [selected, setSelected] = useState<number | null>(null)
	const [name, setName] = useState("")
	const [start, setStart] = useState("")
	const [end, setEnd] = useState("")
	const action = useAction()

	async function createYear() {
		const problem = name.trim().length < 2 ? "Give the year a name such as 2026-27." : dateRangeProblem(start, end)
		if (problem) return action.setError(problem)
		const ok = await action.run(
			"create",
			() => api.post(`${API}/academic-years`, { name: name.trim(), start_date: start, end_date: end }),
			`Academic year ${name.trim()} created.`,
		)
		if (ok) {
			setName("")
			setStart("")
			setEnd("")
			years.reload()
		}
	}

	async function act(key: string, fn: () => Promise<unknown>, msg: string) {
		if (await action.run(key, fn, msg)) years.reload()
	}

	const year = years.data?.find((y) => y.id === selected) ?? null

	return (
		<div className="space-y-6">
			<Card title="Add an academic year">
				<div className="grid gap-3 sm:grid-cols-3">
					<Field label="Name">
						<input className={inputClass} value={name} maxLength={20} placeholder="2026-27" onChange={(e) => setName(e.target.value)} />
					</Field>
					<Field label="Starts">
						<input className={inputClass} type="date" value={start} onChange={(e) => setStart(e.target.value)} />
					</Field>
					<Field label="Ends">
						<input className={inputClass} type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
					</Field>
				</div>
				<button type="button" className={`${primaryBtn} mt-4`} disabled={action.busy !== null} onClick={createYear}>
					{action.busy === "create" ? "Adding..." : "Add academic year"}
				</button>
				{action.error ? <Notice kind="error">{action.error}</Notice> : null}
				{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			</Card>

			<Card title="Academic years">
				{years.error ? (
					<ErrorState message={years.error} requestId={years.requestId} onRetry={years.reload} />
				) : years.loading && !years.data ? (
					<LoadingState />
				) : !years.data?.length ? (
					<EmptyState title="No academic years yet" description="Add the current year above to start." />
				) : (
					<Table head={["Year", "Dates", "Status", "Terms", "Enrolments", "Actions"]}>
						{years.data.map((y) => (
							<tr key={y.id} className={y.id === selected ? "bg-indigo-500/5" : undefined}>
								<td className={td}>
									{y.name} {y.is_current ? <Badge tone="indigo">Current</Badge> : null}
								</td>
								<td className={td}>
									{y.start_date} {"–"} {y.end_date}
								</td>
								<td className={td}>
									<select
										aria-label={`Status of ${y.name}`}
										className="rounded border border-slate-200 bg-transparent px-2 py-1 text-xs dark:border-white/10"
										value={y.status}
										disabled={action.busy !== null}
										onChange={(e) => act(`st${y.id}`, () => api.patch(`${API}/academic-years/${y.id}`, { status: e.target.value }), `${y.name} is now ${e.target.value}.`)}
									>
										{STATUSES.map((s) => (
											<option key={s} value={s}>{s}</option>
										))}
									</select>
								</td>
								<td className={td}>{y.term_count}</td>
								<td className={td}>{y.enrollment_count}</td>
								<td className={`${td} space-x-2`}>
									<button type="button" className={secondaryBtn} onClick={() => setSelected(y.id)}>
										Terms
									</button>
									{!y.is_current && y.status !== "closed" ? (
										<button type="button" className={secondaryBtn} disabled={action.busy !== null} onClick={() => act(`cur${y.id}`, () => api.post(`${API}/academic-years/${y.id}/make-current`), `${y.name} is now the current year.`)}>
											Make current
										</button>
									) : null}
									{y.term_count === 0 && y.enrollment_count === 0 ? (
										<ConfirmButton
											label="Delete"
											prompt={`Delete ${y.name}?`}
											onConfirm={() => act(`del${y.id}`, () => api.delete(`${API}/academic-years/${y.id}`), `${y.name} deleted.`)}
										/>
									) : null}
								</td>
							</tr>
						))}
					</Table>
				)}
			</Card>

			{year ? <TermsCard key={year.id} year={year} onChange={years.reload} /> : null}
		</div>
	)
}

function TermsCard({ year, onChange }: { year: AcademicYear; onChange: () => void }) {
	const terms = useApiResource<AcademicTerm[]>(`${API}/academic-terms${query({ academic_year_id: year.id })}`)
	const [name, setName] = useState("")
	const [num, setNum] = useState("1")
	const [start, setStart] = useState("")
	const [end, setEnd] = useState("")
	const action = useAction()

	async function create() {
		const problem = !name.trim() ? "Give the term a name, e.g. Odd semester." : termRangeProblem(start, end, year)
		if (problem) return action.setError(problem)
		const ok = await action.run(
			"create",
			() => api.post(`${API}/academic-terms`, { academic_year_id: year.id, name: name.trim(), term_number: Number(num), start_date: start, end_date: end }),
			`Term ${name.trim()} added.`,
		)
		if (ok) {
			setName("")
			setStart("")
			setEnd("")
			terms.reload()
			onChange()
		}
	}

	async function act(key: string, fn: () => Promise<unknown>, msg: string) {
		if (await action.run(key, fn, msg)) {
			terms.reload()
			onChange()
		}
	}

	return (
		<Card title={`Terms / semesters in ${year.name}`}>
			<div className="grid gap-3 sm:grid-cols-4">
				<Field label="Name">
					<input className={inputClass} value={name} maxLength={50} placeholder="Odd semester" onChange={(e) => setName(e.target.value)} />
				</Field>
				<Field label="Number">
					<select className={inputClass} value={num} onChange={(e) => setNum(e.target.value)}>
						{[1, 2, 3, 4].map((n) => (
							<option key={n} value={n}>{n}</option>
						))}
					</select>
				</Field>
				<Field label="Starts">
					<input className={inputClass} type="date" min={year.start_date} max={year.end_date} value={start} onChange={(e) => setStart(e.target.value)} />
				</Field>
				<Field label="Ends">
					<input className={inputClass} type="date" min={year.start_date} max={year.end_date} value={end} onChange={(e) => setEnd(e.target.value)} />
				</Field>
			</div>
			<button type="button" className={`${primaryBtn} mt-4`} disabled={action.busy !== null || year.status === "closed"} onClick={create}>
				Add term
			</button>
			{year.status === "closed" ? <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">This year is closed; no new terms.</p> : null}
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			<div className="mt-4">
				{terms.error ? (
					<ErrorState message={terms.error} onRetry={terms.reload} />
				) : terms.loading && !terms.data ? (
					<LoadingState />
				) : !terms.data?.length ? (
					<EmptyState title="No terms in this year yet" />
				) : (
					<Table head={["#", "Term", "Dates", "Status", "Actions"]}>
						{terms.data.map((t) => (
							<tr key={t.id}>
								<td className={td}>{t.term_number}</td>
								<td className={td}>{t.name}</td>
								<td className={td}>
									{t.start_date} {"–"} {t.end_date}
								</td>
								<td className={td}>
									<select
										aria-label={`Status of ${t.name}`}
										className="rounded border border-slate-200 bg-transparent px-2 py-1 text-xs dark:border-white/10"
										value={t.status}
										disabled={action.busy !== null}
										onChange={(e) => act(`st${t.id}`, () => api.patch(`${API}/academic-terms/${t.id}`, { status: e.target.value }), `${t.name} is now ${e.target.value}.`)}
									>
										{STATUSES.map((s) => (
											<option key={s} value={s}>{s}</option>
										))}
									</select>
								</td>
								<td className={td}>
									<ConfirmButton
										label="Delete"
										prompt={`Delete ${t.name}? Only unused terms can be deleted.`}
										onConfirm={() => act(`del${t.id}`, () => api.delete(`${API}/academic-terms/${t.id}`), `${t.name} deleted.`)}
									/>
								</td>
							</tr>
						))}
					</Table>
				)}
			</div>
		</Card>
	)
}
