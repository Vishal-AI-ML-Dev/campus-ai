"use client"

// CA-04.10 faculty-to-subject and CA-04.11 faculty-to-section mappings.
// Only active teachers, unarchived subjects/sections and open terms of this
// institute can be chosen; the server enforces the same rules.

import { useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, query } from "./instituteAdminCore"
import type { AcademicTerm, AdminUserRow, SectionAssignment, SectionRow, SubjectAssignment, SubjectRow } from "./instituteAdminApi"
import { Badge, Card, ConfirmButton, Field, Notice, Table, inputClass, primaryBtn, td, useAction } from "./ui"

export default function FacultyPanel() {
	const teachers = useApiResource<AdminUserRow[]>(`${API}/users${query({ role: "teacher", account_status: "active", limit: 200 })}`)
	const subjects = useApiResource<SubjectRow[]>(`${API}/subjects${query({ include_archived: false, limit: 200 })}`)
	const sections = useApiResource<SectionRow[]>(`${API}/sections${query({ include_archived: false })}`)
	const terms = useApiResource<AcademicTerm[]>(`${API}/academic-terms`)
	const [teacherFilter, setTeacherFilter] = useState("")
	const subjAssign = useApiResource<SubjectAssignment[]>(`${API}/faculty/subject-assignments${query({ teacher_id: teacherFilter })}`)
	const secAssign = useApiResource<SectionAssignment[]>(`${API}/faculty/section-assignments${query({ teacher_id: teacherFilter })}`)
	const action = useAction()
	const [sf, setSf] = useState({ teacher_id: "", subject_id: "", section_id: "", academic_term_id: "" })
	const [cf, setCf] = useState({ teacher_id: "", section_id: "", academic_term_id: "", is_class_teacher: false })
	const openTerms = terms.data?.filter((t) => t.status !== "closed") ?? []

	const lookupsError = teachers.error || subjects.error || sections.error || terms.error
	const num = (v: string) => (v ? Number(v) : null)

	async function addSubject() {
		if (!sf.teacher_id || !sf.subject_id) return action.setError("Choose a teacher and a subject.")
		const ok = await action.run(
			"sub",
			() => api.post(`${API}/faculty/subject-assignments`, {
				teacher_id: Number(sf.teacher_id),
				subject_id: Number(sf.subject_id),
				section_id: num(sf.section_id),
				academic_term_id: num(sf.academic_term_id),
			}),
			"Subject assignment saved.",
		)
		if (ok) subjAssign.reload()
	}

	async function addSection() {
		if (!cf.teacher_id || !cf.section_id) return action.setError("Choose a teacher and a section.")
		const ok = await action.run(
			"sec",
			() => api.post(`${API}/faculty/section-assignments`, {
				teacher_id: Number(cf.teacher_id),
				section_id: Number(cf.section_id),
				academic_term_id: num(cf.academic_term_id),
				is_class_teacher: cf.is_class_teacher,
			}),
			"Section assignment saved.",
		)
		if (ok) secAssign.reload()
	}

	if (lookupsError) return <ErrorState message={lookupsError} onRetry={() => { teachers.reload(); subjects.reload(); sections.reload(); terms.reload() }} />
	if (!teachers.data || !subjects.data || !sections.data || !terms.data) return <LoadingState message="Loading teachers, subjects and sections..." />

	const teacherOptions = teachers.data.map((t) => (
		<option key={t.id} value={t.id}>{t.full_name}</option>
	))
	const sectionOptions = sections.data.map((s) => (
		<option key={s.id} value={s.id}>{s.name} (#{s.id})</option>
	))
	const termOptions = openTerms.map((t) => (
		<option key={t.id} value={t.id}>{t.name}</option>
	))

	return (
		<div className="space-y-6">
			{teachers.data.length === 0 ? (
				<EmptyState title="No active teachers" description="Create teacher accounts on the Users page first." />
			) : null}
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			<Card title="Assign a teacher to a subject">
				<div className="grid gap-3 sm:grid-cols-4">
					<Field label="Teacher">
						<select className={inputClass} value={sf.teacher_id} onChange={(e) => setSf({ ...sf, teacher_id: e.target.value })}>
							<option value="">Choose...</option>
							{teacherOptions}
						</select>
					</Field>
					<Field label="Subject">
						<select className={inputClass} value={sf.subject_id} onChange={(e) => setSf({ ...sf, subject_id: e.target.value })}>
							<option value="">Choose...</option>
							{subjects.data.map((s) => (
								<option key={s.id} value={s.id}>{s.code} - {s.name}</option>
							))}
						</select>
					</Field>
					<Field label="Section (optional)">
						<select className={inputClass} value={sf.section_id} onChange={(e) => setSf({ ...sf, section_id: e.target.value })}>
							<option value="">Any section</option>
							{sectionOptions}
						</select>
					</Field>
					<Field label="Term (optional)">
						<select className={inputClass} value={sf.academic_term_id} onChange={(e) => setSf({ ...sf, academic_term_id: e.target.value })}>
							<option value="">Not term-specific</option>
							{termOptions}
						</select>
					</Field>
				</div>
				<button type="button" className={`${primaryBtn} mt-4`} disabled={action.busy !== null} onClick={addSubject}>Assign subject</button>
			</Card>

			<Card title="Assign a teacher to a section">
				<div className="grid gap-3 sm:grid-cols-4">
					<Field label="Teacher">
						<select className={inputClass} value={cf.teacher_id} onChange={(e) => setCf({ ...cf, teacher_id: e.target.value })}>
							<option value="">Choose...</option>
							{teacherOptions}
						</select>
					</Field>
					<Field label="Section">
						<select className={inputClass} value={cf.section_id} onChange={(e) => setCf({ ...cf, section_id: e.target.value })}>
							<option value="">Choose...</option>
							{sectionOptions}
						</select>
					</Field>
					<Field label="Term (optional)">
						<select className={inputClass} value={cf.academic_term_id} onChange={(e) => setCf({ ...cf, academic_term_id: e.target.value })}>
							<option value="">Not term-specific</option>
							{termOptions}
						</select>
					</Field>
					<label className="flex items-end gap-2 text-sm">
						<input type="checkbox" checked={cf.is_class_teacher} onChange={(e) => setCf({ ...cf, is_class_teacher: e.target.checked })} />
						Class teacher
					</label>
				</div>
				<button type="button" className={`${primaryBtn} mt-4`} disabled={action.busy !== null} onClick={addSection}>Assign section</button>
			</Card>

			<Card
				title="Current assignments"
				actions={
					<select aria-label="Filter by teacher" className="rounded border border-slate-200 bg-transparent px-2 py-1 text-sm dark:border-white/10" value={teacherFilter} onChange={(e) => setTeacherFilter(e.target.value)}>
						<option value="">All teachers</option>
						{teacherOptions}
					</select>
				}
			>
				<h3 className="mb-2 text-sm font-semibold">Subjects</h3>
				{subjAssign.error ? (
					<ErrorState message={subjAssign.error} onRetry={subjAssign.reload} />
				) : !subjAssign.data ? (
					<LoadingState />
				) : subjAssign.data.length === 0 ? (
					<EmptyState title="No subject assignments" />
				) : (
					<Table head={["Teacher", "Subject", "Section", "Term", ""]}>
						{subjAssign.data.map((a) => (
							<tr key={a.id}>
								<td className={td}>
									{a.teacher_name} {a.teacher_active ? null : <Badge tone="red">Inactive</Badge>}
								</td>
								<td className={td}>{a.subject_code} - {a.subject_name}</td>
								<td className={td}>{a.section_name ?? "Any"}</td>
								<td className={td}>{a.academic_term_name ?? "—"}</td>
								<td className={td}>
									<ConfirmButton label="Remove" prompt="Remove this assignment?" confirmLabel="Remove" onConfirm={async () => { if (await action.run(`ds${a.id}`, () => api.delete(`${API}/faculty/subject-assignments/${a.id}`), "Assignment removed.")) subjAssign.reload() }} />
								</td>
							</tr>
						))}
					</Table>
				)}
				<h3 className="mb-2 mt-6 text-sm font-semibold">Sections</h3>
				{secAssign.error ? (
					<ErrorState message={secAssign.error} onRetry={secAssign.reload} />
				) : !secAssign.data ? (
					<LoadingState />
				) : secAssign.data.length === 0 ? (
					<EmptyState title="No section assignments" />
				) : (
					<Table head={["Teacher", "Section", "Term", "Role", ""]}>
						{secAssign.data.map((a) => (
							<tr key={a.id}>
								<td className={td}>
									{a.teacher_name} {a.teacher_active ? null : <Badge tone="red">Inactive</Badge>}
								</td>
								<td className={td}>{a.section_name}</td>
								<td className={td}>{a.academic_term_name ?? "—"}</td>
								<td className={td}>{a.is_class_teacher ? <Badge tone="indigo">Class teacher</Badge> : "Teaching"}</td>
								<td className={td}>
									<ConfirmButton label="Remove" prompt="Remove this assignment?" confirmLabel="Remove" onConfirm={async () => { if (await action.run(`dc${a.id}`, () => api.delete(`${API}/faculty/section-assignments/${a.id}`), "Assignment removed.")) secAssign.reload() }} />
								</td>
							</tr>
						))}
					</Table>
				)}
			</Card>
		</div>
	)
}
