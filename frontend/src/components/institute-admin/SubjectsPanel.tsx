"use client"

// CA-04.9 subjects. Credits/semester are locked by the server once results
// exist (historical SGPA/CGPA depend on them); the UI shows that up front.

import { useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, query } from "./instituteAdminCore"
import type { DepartmentRow, SubjectRow } from "./instituteAdminApi"
import { Badge, Card, ConfirmButton, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, td, useAction } from "./ui"

export default function SubjectsPanel() {
	const depts = useApiResource<DepartmentRow[]>(`${API}/departments`)
	const [deptFilter, setDeptFilter] = useState("")
	const [q, setQ] = useState("")
	const subjects = useApiResource<SubjectRow[]>(`${API}/subjects${query({ department_id: deptFilter, q: q.trim(), limit: 200 })}`)
	const [form, setForm] = useState({ department_id: "", name: "", code: "", credits: "4", semester: "1" })
	const [editing, setEditing] = useState<SubjectRow | null>(null)
	const action = useAction()
	const activeDepts = depts.data?.filter((d) => !d.archived_at) ?? []
	const deptCode = (id: number) => depts.data?.find((d) => d.id === id)?.code ?? "?"

	async function act(key: string, fn: () => Promise<unknown>, msg: string) {
		if (await action.run(key, fn, msg)) subjects.reload()
	}

	async function create() {
		if (!form.department_id || !form.name.trim() || !form.code.trim()) return action.setError("Department, name and code are required.")
		const ok = await action.run(
			"create",
			() => api.post(`${API}/subjects`, {
				department_id: Number(form.department_id),
				name: form.name.trim(),
				code: form.code.trim(),
				credits: Number(form.credits),
				semester: Number(form.semester),
			}),
			`Subject ${form.code.trim()} created.`,
		)
		if (ok) {
			setForm({ ...form, name: "", code: "" })
			subjects.reload()
		}
	}

	return (
		<div className="space-y-6">
			<Card title="Add a subject">
				<div className="grid gap-3 sm:grid-cols-5">
					<Field label="Department">
						<select className={inputClass} value={form.department_id} onChange={(e) => setForm({ ...form, department_id: e.target.value })}>
							<option value="">Choose...</option>
							{activeDepts.map((d) => (
								<option key={d.id} value={d.id}>{d.code} - {d.name}</option>
							))}
						</select>
					</Field>
					<Field label="Name">
						<input className={inputClass} value={form.name} maxLength={150} onChange={(e) => setForm({ ...form, name: e.target.value })} />
					</Field>
					<Field label="Code">
						<input className={inputClass} value={form.code} maxLength={30} onChange={(e) => setForm({ ...form, code: e.target.value })} />
					</Field>
					<Field label="Credits">
						<input className={inputClass} type="number" min={1} max={10} value={form.credits} onChange={(e) => setForm({ ...form, credits: e.target.value })} />
					</Field>
					<Field label="Semester (curriculum)">
						<input className={inputClass} type="number" min={1} max={12} value={form.semester} onChange={(e) => setForm({ ...form, semester: e.target.value })} />
					</Field>
				</div>
				<button type="button" className={`${primaryBtn} mt-4`} disabled={action.busy !== null} onClick={create}>Add subject</button>
				{action.error ? <Notice kind="error">{action.error}</Notice> : null}
				{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			</Card>

			{editing ? (
				<EditSubject key={editing.id} subject={editing} onDone={() => { setEditing(null); subjects.reload() }} />
			) : null}

			<Card title="Subjects">
				<div className="grid gap-3 sm:grid-cols-2">
					<Field label="Department">
						<select className={inputClass} value={deptFilter} onChange={(e) => setDeptFilter(e.target.value)}>
							<option value="">All departments</option>
							{depts.data?.map((d) => (
								<option key={d.id} value={d.id}>{d.code}</option>
							))}
						</select>
					</Field>
					<Field label="Search name or code">
						<input className={inputClass} value={q} onChange={(e) => setQ(e.target.value)} />
					</Field>
				</div>
				<div className="mt-4">
					{subjects.error ? (
						<ErrorState message={subjects.error} requestId={subjects.requestId} onRetry={subjects.reload} />
					) : subjects.loading && !subjects.data ? (
						<LoadingState />
					) : !subjects.data?.length ? (
						<EmptyState title="No subjects match" />
					) : (
						<Table head={["Dept", "Code", "Subject", "Credits", "Sem", "Results", "Actions"]}>
							{subjects.data.map((s) => (
								<tr key={s.id}>
									<td className={td}>{deptCode(s.department_id)}</td>
									<td className={td}>{s.code}</td>
									<td className={td}>
										{s.name} {s.archived_at ? <Badge tone="amber">Archived</Badge> : null}
									</td>
									<td className={td}>{s.credits}</td>
									<td className={td}>{s.semester}</td>
									<td className={td}>{s.result_count}</td>
									<td className={`${td} space-x-2`}>
										<button type="button" className={secondaryBtn} onClick={() => setEditing(s)}>Edit</button>
										{s.archived_at ? (
											<button type="button" className={secondaryBtn} onClick={() => act(`r${s.id}`, () => api.post(`${API}/subjects/${s.id}/restore`), `${s.code} restored.`)}>Restore</button>
										) : (
											<ConfirmButton label="Archive" danger={false} prompt={`Archive ${s.code}? Results are kept.`} confirmLabel="Archive" onConfirm={() => act(`a${s.id}`, () => api.post(`${API}/subjects/${s.id}/archive`), `${s.code} archived.`)} />
										)}
										{s.result_count === 0 ? (
											<ConfirmButton label="Delete" prompt={`Delete ${s.code}? Refused if anything refers to it.`} confirmLabel="Delete" onConfirm={() => act(`d${s.id}`, () => api.delete(`${API}/subjects/${s.id}`), `${s.code} deleted.`)} />
										) : null}
									</td>
								</tr>
							))}
						</Table>
					)}
				</div>
			</Card>
		</div>
	)
}

function EditSubject({ subject, onDone }: { subject: SubjectRow; onDone: () => void }) {
	const [name, setName] = useState(subject.name)
	const [code, setCode] = useState(subject.code)
	const [credits, setCredits] = useState(String(subject.credits))
	const [semester, setSemester] = useState(String(subject.semester))
	const locked = subject.result_count > 0
	const action = useAction()

	async function save() {
		const body: Record<string, unknown> = {}
		if (name.trim() && name.trim() !== subject.name) body.name = name.trim()
		if (code.trim() && code.trim() !== subject.code) body.code = code.trim()
		if (!locked && Number(credits) !== subject.credits) body.credits = Number(credits)
		if (!locked && Number(semester) !== subject.semester) body.semester = Number(semester)
		if (!Object.keys(body).length) return onDone()
		if (await action.run("save", () => api.patch(`${API}/subjects/${subject.id}`, body))) onDone()
	}

	return (
		<Card title={`Edit ${subject.code}`}>
			<div className="grid gap-3 sm:grid-cols-4">
				<Field label="Name">
					<input className={inputClass} value={name} maxLength={150} onChange={(e) => setName(e.target.value)} />
				</Field>
				<Field label="Code">
					<input className={inputClass} value={code} maxLength={30} onChange={(e) => setCode(e.target.value)} />
				</Field>
				<Field label="Credits" hint={locked ? "Locked: results recorded" : undefined}>
					<input className={inputClass} type="number" min={1} max={10} disabled={locked} value={credits} onChange={(e) => setCredits(e.target.value)} />
				</Field>
				<Field label="Semester" hint={locked ? "Locked: results recorded" : undefined}>
					<input className={inputClass} type="number" min={1} max={12} disabled={locked} value={semester} onChange={(e) => setSemester(e.target.value)} />
				</Field>
			</div>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			<div className="mt-4 flex gap-2">
				<button type="button" className={primaryBtn} disabled={action.busy !== null} onClick={save}>Save</button>
				<button type="button" className={secondaryBtn} onClick={onDone}>Cancel</button>
			</div>
		</Card>
	)
}
