"use client"

// CA-10 oversight grants (administrators). Read-only access for teacher
// accounts: HOD = one or more departments, principal = the whole institute.
// The server validates every grant (active teacher of this institute, active
// department, no duplicates) and audits grants and revocations.

import { useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { Card, ConfirmButton, Field, Notice, Table, inputClass, primaryBtn, td, useAction } from "@/components/institute-admin/ui"
import { ErrorState, LoadingState } from "@/components/ui/states"
import { API, query, type Access } from "./oversightCore"
import type { Grants, TeacherOption } from "./oversightApi"

export default function AccessPanel({ access }: { access: Access }) {
	const grants = useApiResource<Grants>(`${API}/grants`)
	const teachers = useApiResource<TeacherOption[]>(`/admin/users${query({ role: "teacher", is_active: true, limit: 200 })}`)
	const [teacher, setTeacher] = useState("")
	const [dept, setDept] = useState("")
	const action = useAction()

	if (grants.error) return <ErrorState message={grants.error} requestId={grants.requestId} onRetry={grants.reload} />
	if (teachers.error) return <ErrorState message={teachers.error} requestId={teachers.requestId} onRetry={teachers.reload} />
	if (!grants.data || !teachers.data) return <LoadingState />

	const add = (kind: "principal" | "department") =>
		action.run(
			kind,
			async () => {
				if (kind === "principal") await api.post(`${API}/grants/principal`, { user_id: Number(teacher) })
				else await api.post(`${API}/grants/departments`, { user_id: Number(teacher), department_id: Number(dept) })
				grants.reload()
			},
			kind === "principal" ? "Principal access granted." : "HOD access granted.",
		)

	const revoke = (path: string) =>
		action.run(
			path,
			async () => {
				await api.delete(path)
				grants.reload()
			},
			"Access revoked.",
		)

	return (
		<div className="space-y-6">
			<Card title="Grant read-only oversight">
				<p className="mb-3 text-sm text-slate-500 dark:text-slate-400">
					HODs see the dashboards and reports of their departments; a principal sees the whole institute. Both are read-only and only for teacher accounts.
					Placement package reports keep their own access in Placements &amp; Recruitment.
				</p>
				<div className="grid gap-3 sm:grid-cols-3">
					<Field label="Teacher">
						<select className={inputClass} value={teacher} onChange={(e) => setTeacher(e.target.value)}>
							<option value="">Choose a teacher</option>
							{teachers.data.map((t) => (
								<option key={t.id} value={t.id}>
									{t.full_name} ({t.email})
								</option>
							))}
						</select>
					</Field>
					<Field label="Department (for HOD access)">
						<select className={inputClass} value={dept} onChange={(e) => setDept(e.target.value)}>
							<option value="">Choose a department</option>
							{access.departments.map((d) => (
								<option key={d.id} value={d.id}>
									{d.name}
								</option>
							))}
						</select>
					</Field>
				</div>
				<div className="mt-4 flex flex-wrap gap-2">
					<button type="button" className={primaryBtn} disabled={!teacher || !dept || action.busy !== null} onClick={() => add("department")}>
						Grant HOD access
					</button>
					<button type="button" className={primaryBtn} disabled={!teacher || action.busy !== null} onClick={() => add("principal")}>
						Grant principal access
					</button>
				</div>
				{action.error ? <Notice kind="error">{action.error}</Notice> : null}
				{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			</Card>
			<Card title="Principals">
				{grants.data.principals.length === 0 ? (
					<p className="text-sm text-slate-500 dark:text-slate-400">No principal access granted. Administrators always see the whole institute.</p>
				) : (
					<Table head={["Teacher", "Since", ""]}>
						{grants.data.principals.map((g) => (
							<tr key={g.id} className="border-t border-slate-100 dark:border-white/5">
								<td className={td}>
									{g.user_name} <span className="text-xs text-slate-500 dark:text-slate-400">{g.user_email}</span>
								</td>
								<td className={td}>{new Date(g.created_at).toLocaleDateString()}</td>
								<td className={td}>
									<ConfirmButton label="Revoke" prompt={`Revoke principal access of ${g.user_name}?`} onConfirm={() => revoke(`${API}/grants/principal/${g.id}`)} />
								</td>
							</tr>
						))}
					</Table>
				)}
			</Card>
			<Card title="Heads of department">
				{grants.data.departments.length === 0 ? (
					<p className="text-sm text-slate-500 dark:text-slate-400">No HOD access granted.</p>
				) : (
					<Table head={["Teacher", "Department", "Since", ""]}>
						{grants.data.departments.map((g) => (
							<tr key={g.id} className="border-t border-slate-100 dark:border-white/5">
								<td className={td}>
									{g.user_name} <span className="text-xs text-slate-500 dark:text-slate-400">{g.user_email}</span>
								</td>
								<td className={td}>{g.department_name}</td>
								<td className={td}>{new Date(g.created_at).toLocaleDateString()}</td>
								<td className={td}>
									<ConfirmButton
										label="Revoke"
										prompt={`Revoke HOD access of ${g.user_name} to ${g.department_name}?`}
										onConfirm={() => revoke(`${API}/grants/departments/${g.id}`)}
									/>
								</td>
							</tr>
						))}
					</Table>
				)}
			</Card>
		</div>
	)
}
