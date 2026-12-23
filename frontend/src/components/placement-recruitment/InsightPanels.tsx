"use client"

// CA-07 Module L + J: reports (role/department scoped by the server), overview,
// read-only oversight grants (HOD departments, principal), the institute time
// zone and the notification delivery log. HOD / principal never get individual
// packages; the server suppresses package aggregates for small groups.

import { useState } from "react"
import Link from "next/link"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { Card, ConfirmButton, Field, Notice, Table, inputClass, primaryBtn, td, useAction } from "@/components/institute-admin/ui"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, RECRUITMENT_PATH, fmtDateTime, label, lpa, percent, query, type Access } from "./recruitmentCore"
import type { InstituteSettings, NotificationLogRow, Options, PrincipalViewer, Report, Viewer } from "./recruitmentApi"
import { Pager, Stat, usePaged } from "./shared"

function useReport(params: Record<string, string>) {
	return useApiResource<Report>(`${API}/reports/summary${query(params)}`)
}

/** A package figure, or why it is hidden (small group for read-only viewers). */
function pkgText(value: number | null | undefined, suppressed: boolean): string {
	return suppressed ? "Hidden (small group)" : lpa(value)
}

function scopeText(access: Access, r: Report | null): string {
	if (access.can_manage) return "Institute-wide view."
	const min = r?.scope.package_min_group ?? 5
	const pkg = `Individual packages are never shown; package figures appear only for groups of at least ${min} students.`
	return access.is_principal ? `Institute-wide, read-only (principal oversight). ${pkg}` : `Read-only, for the departments you were given access to. ${pkg}`
}

export function OverviewPanel() {
	const rep = useReport({})
	const pending = usePaged<unknown>(`${API}/companies?verification=pending`, 1)
	const open = usePaged<unknown>(`${API}/offers?status=extended`, 1)
	if (rep.loading && !rep.data) return <LoadingState />
	if (rep.error) return <ErrorState message={rep.error} requestId={rep.requestId} onRetry={rep.reload} />
	const t = rep.data?.totals ?? {}
	const p = rep.data?.packages
	return (
		<div className="space-y-4">
			<div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
				<Stat label="Companies" value={t.companies ?? 0} hint={`${t.verified_companies ?? 0} verified`} />
				<Stat label="Companies awaiting verification" value={pending.total} />
				<Stat label="Active (published) drives" value={t.active_drives ?? 0} />
				<Stat label="Applications" value={t.applications ?? 0} hint={`${t.applicants ?? 0} students`} />
				<Stat label="Shortlisted students" value={t.shortlisted ?? 0} />
				<Stat label="Students in interviews" value={t.in_interview ?? 0} />
				<Stat label="Selected students" value={t.selected ?? 0} />
				<Stat label="Open offers" value={open.total} hint="awaiting the student" />
				<Stat label="Accepted offers" value={t.offers_accepted ?? 0} />
				<Stat label="Placed students" value={t.placed ?? 0} hint={`placement ${percent(t.placement_percent as number | null)}`} />
				<Stat label="Highest package" value={lpa(p?.highest)} />
				<Stat label="Average package" value={lpa(p?.average)} hint={`median ${lpa(p?.median)}`} />
			</div>
			<Card title="Next steps">
				<ul className="list-disc space-y-1 pl-5 text-sm">
					<li><Link className="text-indigo-600 underline dark:text-indigo-300" href={`${RECRUITMENT_PATH}?tab=companies`}>Verify companies</Link> before publishing their drives.</li>
					<li><Link className="text-indigo-600 underline dark:text-indigo-300" href={`${RECRUITMENT_PATH}?tab=drives`}>Manage drives</Link>: shortlist applicants, plan rounds, schedule interviews and publish results.</li>
					<li><Link className="text-indigo-600 underline dark:text-indigo-300" href={`${RECRUITMENT_PATH}?tab=offers`}>Issue offers</Link> to selected students; acceptances become placement records automatically.</li>
				</ul>
				<p className="mt-3 text-xs text-slate-500 dark:text-slate-400">Figures are computed by the server from live records. See Reports for definitions.</p>
			</Card>
		</div>
	)
}

export function ReportsPanel({ access }: { access: Access }) {
	const options = useApiResource<Options>(access.can_manage ? `${API}/options` : null)
	const [dept, setDept] = useState("")
	const [year, setYear] = useState("")
	const [company, setCompany] = useState("")
	const rep = useReport({ department_id: dept, graduation_year: /^\d{4}$/.test(year) ? year : "", company_id: company })
	const r = rep.data
	return (
		<div className="space-y-4">
			<Card title="Placement reports">
				<p className="mb-3 text-xs text-slate-500 dark:text-slate-400">{scopeText(access, r ?? null)}</p>
				<div className="mb-3 grid gap-2 sm:grid-cols-3">
					{access.can_manage && options.data ? (
						<select className={inputClass} value={dept} onChange={(e) => setDept(e.target.value)} aria-label="Department">
							<option value="">All departments</option>
							{options.data.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
						</select>
					) : <span />}
					<input className={inputClass} placeholder="Graduation year (e.g. 2026)" value={year} maxLength={4} onChange={(e) => setYear(e.target.value)} aria-label="Graduation year" />
					{access.can_manage && options.data ? (
						<select className={inputClass} value={company} onChange={(e) => setCompany(e.target.value)} aria-label="Company">
							<option value="">All companies</option>
							{options.data.companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
						</select>
					) : <span />}
				</div>
				{rep.error ? <ErrorState message={rep.error} requestId={rep.requestId} onRetry={rep.reload} /> : !r ? <LoadingState /> : (
					<div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
						<Stat label="Students in scope" value={r.totals.registered_students ?? 0} />
						<Stat label="Applications" value={r.totals.applications ?? 0} hint={`${r.totals.eligible_at_apply ?? 0} eligible at apply time`} />
						<Stat label="Selected students" value={r.totals.selected ?? 0} />
						<Stat label="Placed students" value={r.totals.placed ?? 0} hint={`placement ${percent(r.totals.placement_percent)}`} />
						<Stat label="Highest package" value={pkgText(r.packages.highest, r.packages.suppressed)} />
						<Stat label="Average package" value={pkgText(r.packages.average, r.packages.suppressed)} />
						<Stat label="Median package" value={pkgText(r.packages.median, r.packages.suppressed)} />
						<Stat label="Lowest package" value={pkgText(r.packages.lowest, r.packages.suppressed)} hint={`${r.packages.students_with_package} students with a package`} />
						{r.totals.companies !== null && r.totals.companies !== undefined ? (
							<Stat label={r.scope.institute_wide ? "Companies" : "Companies engaged (in scope)"} value={r.totals.companies} hint={`${r.totals.verified_companies ?? 0} verified`} />
						) : null}
					</div>
				)}
			</Card>
			{r ? (
				<>
					<Card title="Department-wise">
						{r.by_department.length === 0 ? <EmptyState title="No students in scope" /> : (
							<Table head={["Department", "Students", "Placed", "Placement %", "Highest", "Average"]}>
								{r.by_department.map((d) => (
									<tr key={String(d.department_id)}><td className={td}>{d.department_name}</td><td className={td}>{d.registered}</td><td className={td}>{d.placed}</td><td className={td}>{percent(d.placement_percent)}</td><td className={td}>{pkgText(d.highest_package, d.package_suppressed)}</td><td className={td}>{pkgText(d.average_package, d.package_suppressed)}</td></tr>
								))}
							</Table>
						)}
					</Card>
					<Card title="Batch-wise (graduation year)">
						<Table head={["Batch", "Students", "Placed", "Placement %"]}>
							{r.by_batch.map((b) => (
								<tr key={String(b.graduation_year)}><td className={td}>{b.graduation_year ?? "Not recorded"}</td><td className={td}>{b.registered}</td><td className={td}>{b.placed}</td><td className={td}>{percent(b.placement_percent)}</td></tr>
							))}
						</Table>
					</Card>
					<Card title="Company-wise">
						{r.by_company.length === 0 ? <EmptyState title="No applications in scope" /> : (
							<Table head={["Company", "Drives", "Applications", "Selected", "Offers accepted", "Placed students"]}>
								{r.by_company.map((c) => (
									<tr key={`${c.company_id}-${c.company_name}`}><td className={td}>{c.company_name}</td><td className={td}>{c.drives}</td><td className={td}>{c.applications}</td><td className={td}>{c.selected}</td><td className={td}>{c.offers_accepted}</td><td className={td}>{c.placed_students}</td></tr>
								))}
							</Table>
						)}
					</Card>
					<Card title="Drive-wise outcomes and conversion">
						{r.by_drive.length === 0 ? <EmptyState title="No applications in scope" /> : (
							<Table head={["Drive", "Applications", "Shortlisted", "Selected", "Offers accepted", "Conversion"]}>
								{r.by_drive.map((d) => (
									<tr key={d.drive_id}><td className={td}>{d.company_name} — {d.role_title}</td><td className={td}>{d.applications}</td><td className={td}>{d.shortlisted}</td><td className={td}>{d.selected}</td><td className={td}>{d.offers_accepted}</td><td className={td}>{percent(d.conversion_percent)}</td></tr>
								))}
							</Table>
						)}
					</Card>
					<Card title="Offers by status">
						<div className="flex flex-wrap gap-4 text-sm">
							{Object.entries(r.offers_by_status).map(([k, v]) => <span key={k}>{label(k)}: <strong>{v}</strong></span>)}
						</div>
					</Card>
					<Card title="How these figures are calculated">
						<dl className="space-y-2 text-sm">
							{Object.entries(r.definitions).map(([k, v]) => (
								<div key={k}><dt className="font-medium">{label(k)}</dt><dd className="text-slate-600 dark:text-slate-400">{v}</dd></div>
							))}
						</dl>
					</Card>
				</>
			) : null}
		</div>
	)
}

export function AccessPanel({ access }: { access: Access }) {
	const viewers = useApiResource<Viewer[]>(`${API}/department-access`)
	const principals = useApiResource<PrincipalViewer[]>(`${API}/principal-access`)
	const settings = useApiResource<InstituteSettings>(`${API}/settings`)
	const options = useApiResource<Options>(`${API}/options`)
	const [teacher, setTeacher] = useState("")
	const [dept, setDept] = useState("")
	const [principal, setPrincipal] = useState("")
	const [zone, setZone] = useState("")
	const [eventType, setEventType] = useState("")
	const log = usePaged<NotificationLogRow>(`${API}/notifications/log${query({ event_type: eventType })}`)
	const action = useAction()
	return (
		<div className="space-y-4">
			<Card title="Department placement access (HOD)">
				<p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
					A teacher becomes a head of department here only through an explicit grant (the teacher role alone gives nothing). Grants give read-only access to the placement reports and records of a department — no individual packages and no changes. The placement office (TPO) or an admin grants and revokes them.
				</p>
				{action.error ? <Notice kind="error">{action.error}</Notice> : null}
				{action.success ? <Notice kind="success">{action.success}</Notice> : null}
				{viewers.error ? <ErrorState message={viewers.error} onRetry={viewers.reload} /> : (viewers.data ?? []).length === 0 ? (
					<p className="text-sm text-slate-500 dark:text-slate-400">No department access granted.</p>
				) : (
					<Table head={["Teacher", "Department", "Since", ""]}>
						{(viewers.data ?? []).map((v) => (
							<tr key={v.id}>
								<td className={td}>{v.user_name}<div className="text-xs text-slate-500 dark:text-slate-400">{v.user_email}</div></td>
								<td className={td}>{v.department_name}</td>
								<td className={td}>{fmtDateTime(v.created_at)}</td>
								<td className={td}>{access.can_manage ? <ConfirmButton label="Revoke" prompt="Revoke this access?" onConfirm={() => void action.run("rv" + v.id, async () => { await api.delete(`${API}/department-access/${v.id}`); viewers.reload() }, "Access revoked.")} /> : null}</td>
							</tr>
						))}
					</Table>
				)}
				{access.can_manage && options.data ? (
					<form
						className="mt-3 flex flex-wrap items-end gap-2"
						onSubmit={(e) => {
							e.preventDefault()
							void action.run("grant", async () => {
								await api.post(`${API}/department-access`, { user_id: Number(teacher), department_id: Number(dept) })
								setTeacher("")
								viewers.reload()
							}, "Access granted.")
						}}
					>
						<Field label="Teacher">
							<select className={inputClass} value={teacher} onChange={(e) => setTeacher(e.target.value)}>
								<option value="">Choose…</option>
								{options.data.teachers.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.email})</option>)}
							</select>
						</Field>
						<Field label="Department">
							<select className={inputClass} value={dept} onChange={(e) => setDept(e.target.value)}>
								<option value="">Choose…</option>
								{options.data.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
							</select>
						</Field>
						<button type="submit" className={primaryBtn} disabled={!teacher || !dept}>Grant access</button>
					</form>
				) : null}
			</Card>
			<Card title="Principal oversight (read-only)">
				<p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
					A principal gets read-only, institute-wide placement summaries and records — no admin powers, no changes and no individual packages. Give it to the principal&apos;s teacher account; it never changes an admin account. Only an admin grants or revokes it.
				</p>
				{principals.error ? <ErrorState message={principals.error} onRetry={principals.reload} /> : (principals.data ?? []).length === 0 ? (
					<p className="text-sm text-slate-500 dark:text-slate-400">No principal oversight access granted.</p>
				) : (
					<Table head={["Teacher account", "Since", ""]}>
						{(principals.data ?? []).map((v) => (
							<tr key={v.id}>
								<td className={td}>{v.user_name}<div className="text-xs text-slate-500 dark:text-slate-400">{v.user_email}</div></td>
								<td className={td}>{fmtDateTime(v.created_at)}</td>
								<td className={td}>{access.is_admin ? <ConfirmButton label="Revoke" prompt="Revoke principal oversight?" onConfirm={() => void action.run("rp" + v.id, async () => { await api.delete(`${API}/principal-access/${v.id}`); principals.reload() }, "Principal oversight revoked.")} /> : null}</td>
							</tr>
						))}
					</Table>
				)}
				{access.is_admin && options.data ? (
					<form
						className="mt-3 flex flex-wrap items-end gap-2"
						onSubmit={(e) => {
							e.preventDefault()
							void action.run("grantp", async () => {
								await api.post(`${API}/principal-access`, { user_id: Number(principal) })
								setPrincipal("")
								principals.reload()
							}, "Principal oversight granted.")
						}}
					>
						<Field label="Teacher account">
							<select className={inputClass} value={principal} onChange={(e) => setPrincipal(e.target.value)}>
								<option value="">Choose…</option>
								{options.data.teachers.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.email})</option>)}
							</select>
						</Field>
						<button type="submit" className={primaryBtn} disabled={!principal}>Grant oversight</button>
					</form>
				) : !access.is_admin ? <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">Only an admin can grant or revoke principal oversight.</p> : null}
			</Card>
			<Card title="Offer deadline time zone">
				<p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
					Offer deadlines are calendar dates: an offer can be answered until the end of its date in this time zone, and placement dates use it too. Default: Asia/Kolkata.
				</p>
				{settings.error ? <ErrorState message={settings.error} onRetry={settings.reload} /> : settings.data ? (
					<p className="text-sm">Current: <strong>{settings.data.timezone}</strong></p>
				) : <LoadingState />}
				{access.is_admin ? (
					<form
						className="mt-3 flex flex-wrap items-end gap-2"
						onSubmit={(e) => {
							e.preventDefault()
							void action.run("tz", async () => {
								await api.put(`${API}/settings`, { timezone: zone.trim() })
								setZone("")
								settings.reload()
							}, "Time zone saved.")
						}}
					>
						<Field label="IANA time zone" hint="For example Asia/Kolkata or Asia/Dubai"><input className={inputClass} value={zone} maxLength={64} onChange={(e) => setZone(e.target.value)} /></Field>
						<button type="submit" className={primaryBtn} disabled={!zone.trim()}>Save</button>
					</form>
				) : <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">Only an admin can change it.</p>}
			</Card>
			<Card title="Placement notification log">
				<p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
					Every placement notification is delivered once, in the app (no e-mail or SMS provider is configured). This log is the delivery record.
				</p>
				<select className={`${inputClass} mb-3 max-w-xs`} value={eventType} onChange={(e) => setEventType(e.target.value)} aria-label="Event type">
					<option value="">All events</option>
					{["interview_scheduled", "interview_rescheduled", "interview_cancelled", "round_result", "offer_extended", "offer_expiring", "offer_expired", "offer_response", "offer_revoked", "offer_revocation_requested", "offer_upgrade_approved", "placement_confirmed"].map((t) => <option key={t} value={t}>{label(t)}</option>)}
				</select>
				{log.error ? <ErrorState message={log.error} onRetry={log.reload} /> : log.rows.length === 0 && !log.loading ? <EmptyState title="No notifications yet" /> : (
					<Table head={["When", "Event", "Recipient", "Channel", "Status"]}>
						{log.rows.map((n) => (
							<tr key={n.id}><td className={td}>{fmtDateTime(n.created_at)}</td><td className={td}>{label(n.event_type)}</td><td className={td}>{n.user_name}</td><td className={td}>{n.channel === "in_app" ? "In-app" : n.channel}</td><td className={td}>{label(n.status)}</td></tr>
						))}
					</Table>
				)}
				<Pager paged={log} />
			</Card>
		</div>
	)
}
