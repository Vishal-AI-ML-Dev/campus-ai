"use client"

// CA-04.1 profile correction + CA-04.3 status management. Search, filters and
// real pagination (X-Total-Count), so lists no longer stop silently at 50.

import { useCallback, useEffect, useState } from "react"
import { api, ApiError } from "@/lib/api"
import { useCurrentUser } from "@/lib/auth"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, accountStatusLabel, profileCorrectionProblem, query } from "./instituteAdminCore"
import type { AdminUserRow } from "./instituteAdminApi"
import { Badge, Card, ConfirmButton, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, td, useAction } from "./ui"

const PAGE = 50

export default function UsersPanel() {
	const { user: me } = useCurrentUser()
	const [q, setQ] = useState("")
	const [role, setRole] = useState("")
	const [status, setStatus] = useState("")
	const [offset, setOffset] = useState(0)
	const [rows, setRows] = useState<AdminUserRow[]>([])
	const [total, setTotal] = useState(0)
	const [loading, setLoading] = useState(true)
	const [loadError, setLoadError] = useState<string | null>(null)
	const [editing, setEditing] = useState<AdminUserRow | null>(null)
	const action = useAction()

	const load = useCallback(async () => {
		setLoading(true)
		setLoadError(null)
		try {
			const res = await api.getWithHeaders<AdminUserRow[]>(
				`${API}/users${query({ q: q.trim(), role, account_status: status, limit: PAGE, offset })}`,
			)
			setRows(res.data)
			setTotal(Number(res.headers.get("X-Total-Count") ?? res.data.length))
		} catch (e) {
			setLoadError(e instanceof ApiError ? e.message : "Could not load users.")
		} finally {
			setLoading(false)
		}
	}, [q, role, status, offset])

	useEffect(() => {
		const t = setTimeout(load, 250)
		return () => clearTimeout(t)
	}, [load])

	async function setActive(u: AdminUserRow, active: boolean) {
		const ok = await action.run(
			`status${u.id}`,
			() => api.patch(`/admin/users/${u.id}/status`, { is_active: active }),
			active ? `${u.full_name} can sign in again.` : `${u.full_name} was disabled and signed out everywhere.`,
		)
		if (ok) load()
	}

	return (
		<div className="space-y-6">
			<Card title="Accounts">
				<div className="grid gap-3 sm:grid-cols-3">
					<Field label="Search name or email">
						<input className={inputClass} value={q} onChange={(e) => { setQ(e.target.value); setOffset(0) }} placeholder="e.g. asha" />
					</Field>
					<Field label="Role">
						<select className={inputClass} value={role} onChange={(e) => { setRole(e.target.value); setOffset(0) }}>
							<option value="">All roles</option>
							<option value="student">Student</option>
							<option value="teacher">Teacher</option>
							<option value="tpo">TPO</option>
							<option value="admin">Admin</option>
						</select>
					</Field>
					<Field label="Status">
						<select className={inputClass} value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0) }}>
							<option value="">Any status</option>
							<option value="active">Active</option>
							<option value="inactive">Inactive</option>
							<option value="pending">Pending approval</option>
						</select>
					</Field>
				</div>
				{action.error ? <Notice kind="error">{action.error}</Notice> : null}
				{action.success ? <Notice kind="success">{action.success}</Notice> : null}
				<div className="mt-4">
					{loadError ? (
						<ErrorState message={loadError} onRetry={load} />
					) : loading && rows.length === 0 ? (
						<LoadingState message="Loading accounts..." />
					) : rows.length === 0 ? (
						<EmptyState title="No accounts match" description="Change the search or filters." />
					) : (
						<Table head={["Name", "Email", "Role", "Status", "Actions"]}>
							{rows.map((u) => (
								<tr key={u.id}>
									<td className={td}>{u.full_name}</td>
									<td className={td}>{u.email}</td>
									<td className={td}>{u.role}</td>
									<td className={td}>
										<Badge tone={u.approval_pending ? "amber" : u.is_active ? "green" : "red"}>{accountStatusLabel(u)}</Badge>
									</td>
									<td className={`${td} space-x-2`}>
										{u.role !== "recruiter" ? (
											<button type="button" className={secondaryBtn} onClick={() => setEditing(u)}>
												Correct details
											</button>
										) : null}
										{u.id !== me?.id && !u.approval_pending ? (
											u.is_active ? (
												<ConfirmButton
													label="Disable"
													prompt={`Disable ${u.full_name} and end all sessions?`}
													confirmLabel="Disable"
													disabled={action.busy !== null}
													onConfirm={() => setActive(u, false)}
												/>
											) : (
												<button type="button" className={secondaryBtn} disabled={action.busy !== null} onClick={() => setActive(u, true)}>
													Enable
												</button>
											)
										) : null}
									</td>
								</tr>
							))}
						</Table>
					)}
				</div>
				<div className="mt-3 flex items-center justify-between text-sm text-slate-500 dark:text-slate-400">
					<span>{total === 0 ? "0 accounts" : `${offset + 1}–${Math.min(offset + PAGE, total)} of ${total}`}</span>
					<span className="space-x-2">
						<button type="button" className={secondaryBtn} disabled={offset === 0 || loading} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
							Previous
						</button>
						<button type="button" className={secondaryBtn} disabled={offset + PAGE >= total || loading} onClick={() => setOffset(offset + PAGE)}>
							Next
						</button>
					</span>
				</div>
			</Card>
			{editing ? (
				<ProfileCorrection
					key={editing.id}
					user={editing}
					onClose={() => setEditing(null)}
					onSaved={(msg) => {
						setEditing(null)
						action.setSuccess(msg)
						load()
					}}
				/>
			) : null}
		</div>
	)
}

function ProfileCorrection({ user, onClose, onSaved }: { user: AdminUserRow; onClose: () => void; onSaved: (msg: string) => void }) {
	const [fullName, setFullName] = useState(user.full_name)
	const [email, setEmail] = useState(user.email)
	const action = useAction()
	const emailChanged = email.trim() !== user.email

	async function save() {
		const problem = profileCorrectionProblem(fullName, email)
		if (problem) {
			action.setError(problem)
			return
		}
		const body: Record<string, string> = {}
		if (fullName.trim() !== user.full_name) body.full_name = fullName.trim()
		if (emailChanged) body.email = email.trim()
		if (Object.keys(body).length === 0) {
			action.setError("Nothing changed.")
			return
		}
		const ok = await action.run("save", () => api.patch(`${API}/users/${user.id}/profile`, body))
		if (ok) onSaved(`Saved the corrected details for ${body.full_name ?? user.full_name}.`)
	}

	return (
		<Card title={`Correct details: ${user.full_name}`}>
			<div className="grid gap-3 sm:grid-cols-2">
				<Field label="Full name">
					<input className={inputClass} value={fullName} maxLength={255} onChange={(e) => setFullName(e.target.value)} />
				</Field>
				<Field label="Login email" hint="Must be unique. The person signs in with the new email from now on.">
					<input className={inputClass} type="email" value={email} maxLength={255} onChange={(e) => setEmail(e.target.value)} />
				</Field>
			</div>
			{emailChanged ? (
				<Notice kind="error">The login email will change from {user.email} to {email.trim()}. Tell the person before saving.</Notice>
			) : null}
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			<div className="mt-4 flex gap-2">
				<button type="button" className={primaryBtn} disabled={action.busy !== null} onClick={save}>
					{action.busy ? "Saving..." : "Save"}
				</button>
				<button type="button" className={secondaryBtn} onClick={onClose}>
					Cancel
				</button>
			</div>
		</Card>
	)
}
