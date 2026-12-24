"use client"

// CA-04.6 batches, CA-04.7 departments, CA-04.8 sections. Creation of
// departments and sections reuses the existing /admin endpoints; edit,
// link, archive/restore and (only when nothing depends on it) delete use
// /institute-admin. Archiving keeps all history.

import { useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, expectedGraduationYear, query } from "./instituteAdminCore"
import type { AcademicYear, Batch, DepartmentRow, SectionRow } from "./instituteAdminApi"
import { Badge, Card, ConfirmButton, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, td, useAction } from "./ui"

export default function StructurePanel() {
	const depts = useApiResource<DepartmentRow[]>(`${API}/departments`)
	const [selected, setSelected] = useState<number | null>(null)
	const [name, setName] = useState("")
	const [code, setCode] = useState("")
	const [renaming, setRenaming] = useState<DepartmentRow | null>(null)
	const action = useAction()

	async function act(key: string, fn: () => Promise<unknown>, msg: string) {
		if (await action.run(key, fn, msg)) depts.reload()
	}

	async function create() {
		if (!name.trim() || !code.trim()) return action.setError("Name and code are required.")
		const ok = await action.run("create", () => api.post("/admin/departments", { name: name.trim(), code: code.trim() }), `Department ${code.trim()} created.`)
		if (ok) {
			setName("")
			setCode("")
			depts.reload()
		}
	}

	const dept = depts.data?.find((d) => d.id === selected) ?? null

	return (
		<div className="space-y-6">
			<Card title="Departments">
				<div className="grid gap-3 sm:grid-cols-3">
					<Field label="Name">
						<input className={inputClass} value={name} maxLength={150} placeholder="Computer Science" onChange={(e) => setName(e.target.value)} />
					</Field>
					<Field label="Code">
						<input className={inputClass} value={code} maxLength={20} placeholder="CSE" onChange={(e) => setCode(e.target.value)} />
					</Field>
					<div className="flex items-end">
						<button type="button" className={primaryBtn} disabled={action.busy !== null} onClick={create}>
							Add department
						</button>
					</div>
				</div>
				{action.error ? <Notice kind="error">{action.error}</Notice> : null}
				{action.success ? <Notice kind="success">{action.success}</Notice> : null}
				<div className="mt-4">
					{depts.error ? (
						<ErrorState message={depts.error} requestId={depts.requestId} onRetry={depts.reload} />
					) : depts.loading && !depts.data ? (
						<LoadingState />
					) : !depts.data?.length ? (
						<EmptyState title="No departments yet" />
					) : (
						<Table head={["Code", "Department", "Sections", "Subjects", "Batches", "Students", "Actions"]}>
							{depts.data.map((d) => {
								const unused = d.section_count + d.subject_count + d.batch_count === 0
								return (
									<tr key={d.id} className={d.id === selected ? "bg-indigo-500/5" : undefined}>
										<td className={td}>{d.code}</td>
										<td className={td}>
											{d.name} {d.archived_at ? <Badge tone="amber">Archived</Badge> : null}
										</td>
										<td className={td}>{d.section_count}</td>
										<td className={td}>{d.subject_count}</td>
										<td className={td}>{d.batch_count}</td>
										<td className={td}>{d.student_count}</td>
										<td className={`${td} space-x-2`}>
											<button type="button" className={secondaryBtn} onClick={() => setSelected(d.id)}>
												Sections & batches
											</button>
											<button type="button" className={secondaryBtn} onClick={() => setRenaming(d)}>
												Edit
											</button>
											{d.archived_at ? (
												<button type="button" className={secondaryBtn} disabled={action.busy !== null} onClick={() => act(`r${d.id}`, () => api.post(`${API}/departments/${d.id}/restore`), `${d.code} restored.`)}>
													Restore
												</button>
											) : (
												<ConfirmButton label="Archive" danger={false} prompt={`Archive ${d.code}? History is kept; no new sections, subjects or batches.`} confirmLabel="Archive" onConfirm={() => act(`a${d.id}`, () => api.post(`${API}/departments/${d.id}/archive`), `${d.code} archived.`)} />
											)}
											{unused ? (
												<ConfirmButton label="Delete" prompt={`Permanently delete ${d.code}?`} confirmLabel="Delete" onConfirm={() => act(`d${d.id}`, () => api.delete(`${API}/departments/${d.id}`), `${d.code} deleted.`)} />
											) : null}
										</td>
									</tr>
								)
							})}
						</Table>
					)}
				</div>
			</Card>
			{renaming ? (
				<RenameDepartment
					key={renaming.id}
					dept={renaming}
					onDone={() => {
						setRenaming(null)
						depts.reload()
					}}
				/>
			) : null}
			{dept ? <DepartmentDetail key={dept.id} dept={dept} onChange={depts.reload} /> : null}
		</div>
	)
}

function RenameDepartment({ dept, onDone }: { dept: DepartmentRow; onDone: () => void }) {
	const [name, setName] = useState(dept.name)
	const [code, setCode] = useState(dept.code)
	const action = useAction()
	async function save() {
		const body: Record<string, string> = {}
		if (name.trim() && name.trim() !== dept.name) body.name = name.trim()
		if (code.trim() && code.trim() !== dept.code) body.code = code.trim()
		if (!Object.keys(body).length) return onDone()
		if (await action.run("save", () => api.patch(`${API}/departments/${dept.id}`, body))) onDone()
	}
	return (
		<Card title={`Edit department ${dept.code}`}>
			<div className="grid gap-3 sm:grid-cols-2">
				<Field label="Name">
					<input className={inputClass} value={name} maxLength={150} onChange={(e) => setName(e.target.value)} />
				</Field>
				<Field label="Code">
					<input className={inputClass} value={code} maxLength={20} onChange={(e) => setCode(e.target.value)} />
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

function DepartmentDetail({ dept, onChange }: { dept: DepartmentRow; onChange: () => void }) {
	const sections = useApiResource<SectionRow[]>(`${API}/sections${query({ department_id: dept.id })}`)
	const batches = useApiResource<Batch[]>(`${API}/batches${query({ department_id: dept.id })}`)
	const years = useApiResource<AcademicYear[]>(`${API}/academic-years`)
	const action = useAction()
	const [secName, setSecName] = useState("")
	const [secYear, setSecYear] = useState("")
	const [bName, setBName] = useState("")
	const [bProgram, setBProgram] = useState("")
	const [bAdmission, setBAdmission] = useState(() => String(new Date().getFullYear()))
	const [bYears, setBYears] = useState("4")
	const archived = Boolean(dept.archived_at)

	function refresh() {
		sections.reload()
		batches.reload()
		onChange()
	}
	async function act(key: string, fn: () => Promise<unknown>, msg: string) {
		if (await action.run(key, fn, msg)) refresh()
	}

	async function addSection() {
		if (!secName.trim()) return action.setError("Section name is required.")
		const body: Record<string, unknown> = { name: secName.trim() }
		if (secYear) body.year = Number(secYear)
		const ok = await action.run("sec", () => api.post(`/admin/departments/${dept.id}/sections`, body), `Section ${secName.trim()} added.`)
		if (ok) {
			setSecName("")
			setSecYear("")
			refresh()
		}
	}

	async function addBatch() {
		const adm = Number(bAdmission)
		if (bName.trim().length < 2) return action.setError("Give the batch a name (at least 2 characters).")
		if (!Number.isInteger(adm) || adm < 2000 || adm > 2100) return action.setError("Admission year must be between 2000 and 2100.")
		const ok = await action.run(
			"batch",
			() => api.post(`${API}/batches`, { department_id: dept.id, name: bName.trim(), program: bProgram.trim(), admission_year: adm, program_years: Number(bYears) }),
			`Batch ${bName.trim()} created.`,
		)
		if (ok) {
			setBName("")
			setBProgram("")
			refresh()
		}
	}

	const batchName = (id: number | null) => batches.data?.find((b) => b.id === id)?.name ?? "—"

	return (
		<div className="space-y-6">
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			<Card title={`Batches in ${dept.code}`}>
				{archived ? (
					<p className="text-sm text-slate-500 dark:text-slate-400">This department is archived; restore it to add batches.</p>
				) : (
					<div className="grid gap-3 sm:grid-cols-5">
						<Field label="Batch name">
							<input className={inputClass} value={bName} maxLength={80} placeholder={`${dept.code} 2026-30`} onChange={(e) => setBName(e.target.value)} />
						</Field>
						<Field label="Programme (optional)">
							<input className={inputClass} value={bProgram} maxLength={60} placeholder="B.Tech" onChange={(e) => setBProgram(e.target.value)} />
						</Field>
						<Field label="Admission year">
							<input className={inputClass} inputMode="numeric" value={bAdmission} maxLength={4} onChange={(e) => setBAdmission(e.target.value)} />
						</Field>
						<Field label="Length (years)" hint={`Graduates ${expectedGraduationYear(Number(bAdmission) || 0, Number(bYears))}`}>
							<select className={inputClass} value={bYears} onChange={(e) => setBYears(e.target.value)}>
								{[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
									<option key={n} value={n}>{n}</option>
								))}
							</select>
						</Field>
						<div className="flex items-end">
							<button type="button" className={primaryBtn} disabled={action.busy !== null} onClick={addBatch}>Add batch</button>
						</div>
					</div>
				)}
				<div className="mt-4">
					{batches.error ? (
						<ErrorState message={batches.error} onRetry={batches.reload} />
					) : batches.loading && !batches.data ? (
						<LoadingState />
					) : !batches.data?.length ? (
						<EmptyState title="No batches in this department" />
					) : (
						<Table head={["Batch", "Programme", "Admitted", "Graduates", "Status", "Active", "Graduated", "Actions"]}>
							{batches.data.map((b) => (
								<tr key={b.id}>
									<td className={td}>{b.name}</td>
									<td className={td}>{b.program || "—"}</td>
									<td className={td}>{b.admission_year}</td>
									<td className={td}>{b.expected_graduation_year}</td>
									<td className={td}>{b.status}</td>
									<td className={td}>{b.active_students}</td>
									<td className={td}>{b.graduated_students}</td>
									<td className={`${td} space-x-2`}>
										{b.status === "active" && b.active_students === 0 ? (
											<ConfirmButton label="Archive" danger={false} prompt={`Archive ${b.name}?`} confirmLabel="Archive" onConfirm={() => act(`ba${b.id}`, () => api.patch(`${API}/batches/${b.id}`, { status: "archived" }), `${b.name} archived.`)} />
										) : null}
										{b.status === "archived" ? (
											<button type="button" className={secondaryBtn} onClick={() => act(`br${b.id}`, () => api.patch(`${API}/batches/${b.id}`, { status: "active" }), `${b.name} is active again.`)}>Reactivate</button>
										) : null}
										{b.active_students + b.graduated_students === 0 ? (
											<ConfirmButton label="Delete" prompt={`Delete ${b.name}? Only unused batches can be deleted.`} confirmLabel="Delete" onConfirm={() => act(`bd${b.id}`, () => api.delete(`${API}/batches/${b.id}`), `${b.name} deleted.`)} />
										) : null}
									</td>
								</tr>
							))}
						</Table>
					)}
				</div>
			</Card>

			<Card title={`Sections in ${dept.code}`}>
				{archived ? null : (
					<div className="grid gap-3 sm:grid-cols-3">
						<Field label="Section name">
							<input className={inputClass} value={secName} maxLength={50} placeholder="A" onChange={(e) => setSecName(e.target.value)} />
						</Field>
						<Field label="Year (optional)">
							<input className={inputClass} type="number" min={1} max={10} value={secYear} onChange={(e) => setSecYear(e.target.value)} />
						</Field>
						<div className="flex items-end">
							<button type="button" className={primaryBtn} disabled={action.busy !== null} onClick={addSection}>Add section</button>
						</div>
					</div>
				)}
				<div className="mt-4">
					{sections.error ? (
						<ErrorState message={sections.error} onRetry={sections.reload} />
					) : sections.loading && !sections.data ? (
						<LoadingState />
					) : !sections.data?.length ? (
						<EmptyState title="No sections in this department" />
					) : (
						<Table head={["Section", "Year", "Batch", "Academic year", "Students", "Actions"]}>
							{sections.data.map((s) => (
								<tr key={s.id}>
									<td className={td}>
										{s.name} {s.archived_at ? <Badge tone="amber">Archived</Badge> : null}
									</td>
									<td className={td}>{s.year ?? "—"}</td>
									<td className={td}>
										<select
											aria-label={`Batch of section ${s.name}`}
											className="rounded border border-slate-200 bg-transparent px-2 py-1 text-xs dark:border-white/10"
											value={s.batch_id ?? ""}
											disabled={action.busy !== null}
											onChange={(e) => act(`sb${s.id}`, () => api.patch(`${API}/sections/${s.id}`, { batch_id: e.target.value ? Number(e.target.value) : null }), `Section ${s.name} linked to ${e.target.value ? batchName(Number(e.target.value)) : "no batch"}.`)}
										>
											<option value="">No batch</option>
											{batches.data?.map((b) => (
												<option key={b.id} value={b.id}>{b.name}</option>
											))}
										</select>
									</td>
									<td className={td}>
										<select
											aria-label={`Academic year of section ${s.name}`}
											className="rounded border border-slate-200 bg-transparent px-2 py-1 text-xs dark:border-white/10"
											value={s.academic_year_id ?? ""}
											disabled={action.busy !== null}
											onChange={(e) => act(`sy${s.id}`, () => api.patch(`${API}/sections/${s.id}`, { academic_year_id: e.target.value ? Number(e.target.value) : null }), `Section ${s.name} updated.`)}
										>
											<option value="">Not set</option>
											{years.data?.map((y) => (
												<option key={y.id} value={y.id}>{y.name}</option>
											))}
										</select>
									</td>
									<td className={td}>{s.student_count}</td>
									<td className={`${td} space-x-2`}>
										{s.archived_at ? (
											<button type="button" className={secondaryBtn} onClick={() => act(`sr${s.id}`, () => api.post(`${API}/sections/${s.id}/restore`), `Section ${s.name} restored.`)}>Restore</button>
										) : (
											<ConfirmButton label="Archive" danger={false} prompt={`Archive section ${s.name}? Its history is kept.`} confirmLabel="Archive" onConfirm={() => act(`sa${s.id}`, () => api.post(`${API}/sections/${s.id}/archive`), `Section ${s.name} archived.`)} />
										)}
										<ConfirmButton label="Delete" prompt={`Delete section ${s.name}? Refused if anything refers to it.`} confirmLabel="Delete" onConfirm={() => act(`sd${s.id}`, () => api.delete(`${API}/sections/${s.id}`), `Section ${s.name} deleted.`)} />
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
