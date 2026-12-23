"use client"

// CA-07 Module A/B: company master, verification, activation, recruiter records
// and login invites (login access only through the existing single-use invite).

import { useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { Badge, Card, ConfirmButton, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, td, useAction } from "@/components/institute-admin/ui"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import { API, fmtDate, lifecycleTone, query, safeHref, verificationLabel, verificationTone } from "./recruitmentCore"
import type { Company, CompanyDetail, RecruiterRecord } from "./recruitmentApi"
import { HistoryList, Pager, ReasonButton, StatusBadge, Toggle, usePaged } from "./shared"

type CompanyForm = {
	company_name: string
	website: string
	about: string
	industry: string
	headquarters: string
	contact_name: string
	contact_email: string
	contact_phone: string
}

const EMPTY: CompanyForm = { company_name: "", website: "", about: "", industry: "", headquarters: "", contact_name: "", contact_email: "", contact_phone: "" }

function toBody(f: CompanyForm) {
	const n = (v: string) => (v.trim() ? v.trim() : null)
	return {
		company_name: f.company_name.trim(),
		website: n(f.website),
		about: n(f.about),
		industry: n(f.industry),
		headquarters: n(f.headquarters),
		contact_name: n(f.contact_name),
		contact_email: n(f.contact_email),
		contact_phone: n(f.contact_phone),
	}
}

function fromCompany(c: Company): CompanyForm {
	return {
		company_name: c.company_name,
		website: c.website ?? "",
		about: c.about ?? "",
		industry: c.industry ?? "",
		headquarters: c.headquarters ?? "",
		contact_name: c.contact_name ?? "",
		contact_email: c.contact_email ?? "",
		contact_phone: c.contact_phone ?? "",
	}
}

function CompanyFields({ form, setForm }: { form: CompanyForm; setForm: (f: CompanyForm) => void }) {
	const set = (k: keyof CompanyForm) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })
	return (
		<div className="grid gap-3 sm:grid-cols-2">
			<Field label="Company name *">
				<input className={inputClass} value={form.company_name} maxLength={200} onChange={set("company_name")} required />
			</Field>
			<Field label="Website" hint="https://…">
				<input className={inputClass} value={form.website} maxLength={300} onChange={set("website")} />
			</Field>
			<Field label="Industry">
				<input className={inputClass} value={form.industry} maxLength={100} onChange={set("industry")} />
			</Field>
			<Field label="Headquarters / location">
				<input className={inputClass} value={form.headquarters} maxLength={150} onChange={set("headquarters")} />
			</Field>
			<Field label="Contact person">
				<input className={inputClass} value={form.contact_name} maxLength={150} onChange={set("contact_name")} />
			</Field>
			<Field label="Contact e-mail">
				<input type="email" className={inputClass} value={form.contact_email} maxLength={255} onChange={set("contact_email")} />
			</Field>
			<Field label="Contact phone">
				<input className={inputClass} value={form.contact_phone} maxLength={20} onChange={set("contact_phone")} />
			</Field>
			<div className="sm:col-span-2">
				<Field label="About the company">
					<textarea className={inputClass} rows={3} value={form.about} maxLength={4000} onChange={set("about")} />
				</Field>
			</div>
		</div>
	)
}

export default function CompaniesPanel() {
	const [q, setQ] = useState("")
	const [verification, setVerification] = useState("")
	const [active, setActive] = useState("")
	const [creating, setCreating] = useState(false)
	const [form, setForm] = useState<CompanyForm>(EMPTY)
	const [openId, setOpenId] = useState<number | null>(null)
	const action = useAction()
	const paged = usePaged<Company>(`${API}/companies${query({ q: q.trim(), verification, active })}`)

	const create = () =>
		action.run(
			"create",
			async () => {
				const c = await api.post<Company>(`${API}/companies`, toBody(form))
				setForm(EMPTY)
				setCreating(false)
				setOpenId(c.id)
				paged.reload()
			},
			"Company created. It stays pending until it is verified.",
		)

	return (
		<div className="space-y-4">
			<Card
				title="Companies"
				actions={
					<button type="button" className={primaryBtn} onClick={() => setCreating((v) => !v)}>
						{creating ? "Close form" : "Add company"}
					</button>
				}
			>
				{creating ? (
					<form
						className="mb-4 space-y-3 rounded-xl border border-slate-100 p-3 dark:border-white/5"
						onSubmit={(e) => {
							e.preventDefault()
							void create()
						}}
					>
						<CompanyFields form={form} setForm={setForm} />
						<button type="submit" className={primaryBtn} disabled={!form.company_name.trim() || action.busy === "create"}>
							{action.busy === "create" ? "Saving…" : "Create company"}
						</button>
					</form>
				) : null}
				{action.error ? <Notice kind="error">{action.error}</Notice> : null}
				{action.success ? <Notice kind="success">{action.success}</Notice> : null}
				<div className="mb-3 grid gap-2 sm:grid-cols-3">
					<input className={inputClass} placeholder="Search name, industry, location" value={q} maxLength={100} onChange={(e) => setQ(e.target.value)} aria-label="Search companies" />
					<select className={inputClass} value={verification} onChange={(e) => setVerification(e.target.value)} aria-label="Verification filter">
						<option value="">All verification states</option>
						<option value="pending">Pending</option>
						<option value="verified">Verified</option>
						<option value="rejected">Rejected</option>
					</select>
					<select className={inputClass} value={active} onChange={(e) => setActive(e.target.value)} aria-label="Active filter">
						<option value="">Active and inactive</option>
						<option value="true">Active</option>
						<option value="false">Inactive</option>
					</select>
				</div>
				{paged.error ? (
					<ErrorState message={paged.error} onRetry={paged.reload} />
				) : paged.loading && paged.rows.length === 0 ? (
					<LoadingState />
				) : paged.rows.length === 0 ? (
					<EmptyState title="No companies" description="Add a company to start recruiting." />
				) : (
					<Table head={["Company", "Industry", "Verification", "Status", "Recruiters", "Drives", ""]}>
						{paged.rows.map((c) => (
							<tr key={c.id}>
								<td className={td}>
									<div className="font-medium">{c.company_name}</div>
									<div className="text-xs text-slate-500 dark:text-slate-400">{c.headquarters ?? ""}</div>
								</td>
								<td className={td}>{c.industry ?? "—"}</td>
								<td className={td}>
									<Badge tone={verificationTone(c.verification_status)}>{verificationLabel(c.verification_status)}</Badge>
								</td>
								<td className={td}>{c.is_active ? <StatusBadge tone="green" value="active" /> : <StatusBadge tone="red" value="inactive" />}</td>
								<td className={td}>{c.recruiter_count}</td>
								<td className={td}>{c.drive_count}</td>
								<td className={td}>
									<button type="button" className={secondaryBtn} onClick={() => setOpenId(openId === c.id ? null : c.id)} aria-expanded={openId === c.id}>
										{openId === c.id ? "Close" : "Open"}
									</button>
								</td>
							</tr>
						))}
					</Table>
				)}
				<Pager paged={paged} />
			</Card>
			{openId !== null ? <CompanyDetailCard key={openId} id={openId} onChanged={paged.reload} /> : null}
		</div>
	)
}

function CompanyDetailCard({ id, onChanged }: { id: number; onChanged: () => void }) {
	const res = useApiResource<CompanyDetail>(`${API}/companies/${id}`)
	const action = useAction()
	const [editing, setEditing] = useState<CompanyForm | null>(null)
	const [showHistory, setShowHistory] = useState(false)
	if (res.loading && !res.data) return <LoadingState />
	if (res.error) return <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} />
	const c = res.data
	if (!c) return null
	const refresh = () => {
		res.reload()
		onChanged()
	}
	const run = (key: string, fn: () => Promise<unknown>, ok: string) => action.run(key, async () => {
		await fn()
		refresh()
	}, ok)
	const website = safeHref(c.website)
	return (
		<Card
			title={c.company_name}
			actions={
				<span className="flex flex-wrap gap-2">
					<Badge tone={verificationTone(c.verification_status)}>{verificationLabel(c.verification_status)}</Badge>
					{c.is_active ? <StatusBadge tone="green" value="active" /> : <StatusBadge tone="red" value="inactive" />}
				</span>
			}
		>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			{editing ? (
				<form
					className="space-y-3"
					onSubmit={(e) => {
						e.preventDefault()
						void run("edit", () => api.put(`${API}/companies/${c.id}`, toBody(editing)), "Company updated.").then((ok) => ok && setEditing(null))
					}}
				>
					<CompanyFields form={editing} setForm={setEditing} />
					<span className="flex gap-2">
						<button type="submit" className={primaryBtn} disabled={!editing.company_name.trim() || action.busy === "edit"}>
							Save
						</button>
						<button type="button" className={secondaryBtn} onClick={() => setEditing(null)}>
							Cancel
						</button>
					</span>
				</form>
			) : (
				<dl className="grid gap-2 text-sm sm:grid-cols-2">
					<div><dt className="text-xs text-slate-500 dark:text-slate-400">Industry</dt><dd>{c.industry ?? "—"}</dd></div>
					<div><dt className="text-xs text-slate-500 dark:text-slate-400">Headquarters</dt><dd>{c.headquarters ?? "—"}</dd></div>
					<div><dt className="text-xs text-slate-500 dark:text-slate-400">Website</dt><dd>{website ? <a className="text-indigo-600 underline dark:text-indigo-300" href={website} target="_blank" rel="noopener noreferrer">{c.website}</a> : "—"}</dd></div>
					<div><dt className="text-xs text-slate-500 dark:text-slate-400">Contact</dt><dd>{[c.contact_name, c.contact_email, c.contact_phone].filter(Boolean).join(" · ") || "—"}</dd></div>
					<div><dt className="text-xs text-slate-500 dark:text-slate-400">Verification</dt><dd>{verificationLabel(c.verification_status)}{c.verified_by_name ? ` by ${c.verified_by_name} on ${fmtDate(c.verified_at)}` : ""}{c.verification_note ? ` — ${c.verification_note}` : ""}</dd></div>
					<div><dt className="text-xs text-slate-500 dark:text-slate-400">Placed students (accepted offers)</dt><dd>{c.placed_students}</dd></div>
					{c.about ? <div className="sm:col-span-2"><dt className="text-xs text-slate-500 dark:text-slate-400">About</dt><dd className="whitespace-pre-line">{c.about}</dd></div> : null}
					{!c.is_active && c.status_note ? <div className="sm:col-span-2"><dt className="text-xs text-slate-500 dark:text-slate-400">Deactivation reason</dt><dd>{c.status_note}</dd></div> : null}
				</dl>
			)}
			<div className="mt-4 flex flex-wrap gap-2">
				{!editing ? (
					<button type="button" className={secondaryBtn} onClick={() => setEditing(fromCompany(c))}>
						Edit details
					</button>
				) : null}
				{c.verification_status !== "verified" ? (
					<ConfirmButton
						label="Mark verified"
						danger={false}
						prompt="Confirm you have verified this company?"
						onConfirm={() => void run("verify", () => api.post(`${API}/companies/${c.id}/verification`, { status: "verified" }), "Company verified.")}
					/>
				) : null}
				{c.verification_status !== "rejected" ? (
					<ReasonButton label="Reject" prompt="Reason for rejection:" onConfirm={(note) => void run("reject", () => api.post(`${API}/companies/${c.id}/verification`, { status: "rejected", note }), "Company rejected.")} />
				) : null}
				{c.verification_status !== "pending" ? (
					<ReasonButton label="Back to pending" danger={false} required={false} prompt="Note (optional):" onConfirm={(note) => void run("pending", () => api.post(`${API}/companies/${c.id}/verification`, { status: "pending", note: note || null }), "Verification reopened.")} />
				) : null}
				{c.is_active ? (
					<ReasonButton label="Deactivate" prompt="Reason (recruiter logins of this company are suspended):" onConfirm={(reason) => void run("deact", () => api.post(`${API}/companies/${c.id}/active`, { active: false, reason }), "Company deactivated.")} />
				) : (
					<ConfirmButton label="Reactivate" danger={false} prompt="Reactivate this company?" onConfirm={() => void run("act", () => api.post(`${API}/companies/${c.id}/active`, { active: true }), "Company reactivated.")} />
				)}
				<Toggle open={showHistory} onClick={() => setShowHistory((v) => !v)}>{showHistory ? "Hide history" : "History"}</Toggle>
			</div>
			{showHistory ? <div className="mt-3"><HistoryList path={`${API}/companies/${c.id}/history`} /></div> : null}

			<h3 className="mt-6 text-sm font-semibold">Placement history</h3>
			{c.drives.length === 0 ? (
				<p className="text-sm text-slate-500 dark:text-slate-400">No drives linked to this company yet.</p>
			) : (
				<Table head={["Drive", "Status", "Applications", "Selected", "Offers accepted", "Created"]}>
					{c.drives.map((d) => (
						<tr key={d.drive_id}>
							<td className={td}>{d.role_title}</td>
							<td className={td}><StatusBadge tone={lifecycleTone(d.lifecycle)} value={d.lifecycle} /></td>
							<td className={td}>{d.applications}</td>
							<td className={td}>{d.selected}</td>
							<td className={td}>{d.offers_accepted}</td>
							<td className={td}>{fmtDate(d.created_at)}</td>
						</tr>
					))}
				</Table>
			)}

			<RecruitersOfCompany company={c} />
		</Card>
	)
}

type RecruiterForm = { full_name: string; email: string; phone: string; designation: string }
const EMPTY_REC: RecruiterForm = { full_name: "", email: "", phone: "", designation: "" }
const recBody = (f: RecruiterForm) => ({
	full_name: f.full_name.trim(),
	email: f.email.trim(),
	phone: f.phone.trim() || null,
	designation: f.designation.trim() || null,
})

export function RecruiterFields({ form, setForm }: { form: RecruiterForm; setForm: (f: RecruiterForm) => void }) {
	const set = (k: keyof RecruiterForm) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })
	return (
		<div className="grid gap-3 sm:grid-cols-4">
			<Field label="Name *"><input className={inputClass} value={form.full_name} maxLength={150} onChange={set("full_name")} /></Field>
			<Field label="Official e-mail *"><input type="email" className={inputClass} value={form.email} maxLength={255} onChange={set("email")} /></Field>
			<Field label="Phone"><input className={inputClass} value={form.phone} maxLength={20} onChange={set("phone")} /></Field>
			<Field label="Designation"><input className={inputClass} value={form.designation} maxLength={150} onChange={set("designation")} /></Field>
		</div>
	)
}

function RecruitersOfCompany({ company }: { company: CompanyDetail }) {
	const res = useApiResource<RecruiterRecord[]>(`${API}/companies/${company.id}/recruiters`)
	const action = useAction()
	const [form, setForm] = useState<RecruiterForm>(EMPTY_REC)
	const [invite, setInvite] = useState<{ email: string; path: string } | null>(null)
	const add = () =>
		action.run("add", async () => {
			await api.post(`${API}/companies/${company.id}/recruiters`, recBody(form))
			setForm(EMPTY_REC)
			res.reload()
		}, "Recruiter recorded. A record does not give portal access.")
	return (
		<div className="mt-6">
			<h3 className="text-sm font-semibold">Recruiters</h3>
			<p className="text-xs text-slate-500 dark:text-slate-400">
				Recording a recruiter never creates a login. Portal access is only given through a single-use invite link, and only for a verified, active company.
			</p>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			{invite ? (
				<Notice kind="success">
					Invite link for {invite.email} (shown once — share it through your own channel):{" "}
					<code className="break-all">{typeof window !== "undefined" ? window.location.origin : ""}{invite.path}</code>
				</Notice>
			) : null}
			{res.error ? <ErrorState message={res.error} onRetry={res.reload} /> : null}
			{(res.data ?? []).length > 0 ? (
				<RecruiterTable rows={res.data ?? []} onChanged={res.reload} onInvite={setInvite} />
			) : !res.loading ? (
				<p className="mt-2 text-sm text-slate-500 dark:text-slate-400">No recruiters recorded.</p>
			) : null}
			<form
				className="mt-3 space-y-2"
				onSubmit={(e) => {
					e.preventDefault()
					void add()
				}}
			>
				<RecruiterFields form={form} setForm={setForm} />
				<button type="submit" className={secondaryBtn} disabled={!form.full_name.trim() || !form.email.trim() || action.busy === "add"}>
					Add recruiter
				</button>
			</form>
		</div>
	)
}

export function RecruiterTable({
	rows,
	onChanged,
	onInvite,
	showCompany = false,
}: {
	rows: RecruiterRecord[]
	onChanged: () => void
	onInvite: (i: { email: string; path: string }) => void
	showCompany?: boolean
}) {
	const action = useAction()
	const [editing, setEditing] = useState<{ id: number; form: RecruiterForm } | null>(null)
	const [historyId, setHistoryId] = useState<number | null>(null)
	return (
		<div className="mt-2">
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			<Table head={[...(showCompany ? ["Company"] : []), "Name", "E-mail", "Designation", "Record", "Portal login", ""]}>
				{rows.map((r) => (
					<tr key={r.id}>
						{showCompany ? <td className={td}>{r.company_name}</td> : null}
						<td className={td}>{r.full_name}</td>
						<td className={td}>{r.email}</td>
						<td className={td}>{r.designation ?? "—"}</td>
						<td className={td}>{r.is_active ? <StatusBadge tone="green" value="active" /> : <StatusBadge tone="red" value="inactive" />}</td>
						<td className={td}>
							{r.has_login ? (r.login_active ? "Active login" : "Login disabled") : r.pending_invite ? "Invite pending" : "No login"}
						</td>
						<td className={`${td} space-x-2`}>
							<button type="button" className={secondaryBtn} onClick={() => setEditing({ id: r.id, form: { full_name: r.full_name, email: r.email, phone: r.phone ?? "", designation: r.designation ?? "" } })}>
								Edit
							</button>
							{r.is_active ? (
								<ReasonButton label="Deactivate" prompt={r.has_login ? "Reason (also disables the login):" : "Reason:"} onConfirm={(reason) => void action.run("d" + r.id, async () => { await api.post(`${API}/recruiters/${r.id}/active`, { active: false, reason }); onChanged() }, "Recruiter deactivated.")} />
							) : (
								<ConfirmButton label="Reactivate" danger={false} prompt="Reactivate?" onConfirm={() => void action.run("a" + r.id, async () => { await api.post(`${API}/recruiters/${r.id}/active`, { active: true }); onChanged() }, "Recruiter reactivated.")} />
							)}
							{!r.has_login && r.is_active && !r.pending_invite ? (
								<ConfirmButton
									label="Invite to portal"
									danger={false}
									prompt="Create a single-use login invite (7 days)?"
									onConfirm={() =>
										void action.run("i" + r.id, async () => {
											const out = await api.post<{ email: string; accept_path: string }>(`${API}/recruiters/${r.id}/invite`, { expires_in_days: 7 })
											onInvite({ email: out.email, path: out.accept_path })
											onChanged()
										})
									}
								/>
							) : null}
							<button type="button" className={secondaryBtn} onClick={() => setHistoryId(historyId === r.id ? null : r.id)}>
								History
							</button>
						</td>
					</tr>
				))}
			</Table>
			{editing ? (
				<form
					className="mt-3 space-y-2 rounded-xl border border-slate-100 p-3 dark:border-white/5"
					onSubmit={(e) => {
						e.preventDefault()
						void action.run("e", async () => {
							await api.put(`${API}/recruiters/${editing.id}`, recBody(editing.form))
							setEditing(null)
							onChanged()
						}, "Recruiter updated.")
					}}
				>
					<RecruiterFields form={editing.form} setForm={(f) => setEditing({ ...editing, form: f })} />
					<span className="flex gap-2">
						<button type="submit" className={primaryBtn}>Save</button>
						<button type="button" className={secondaryBtn} onClick={() => setEditing(null)}>Cancel</button>
					</span>
				</form>
			) : null}
			{historyId !== null ? <div className="mt-3"><HistoryList path={`${API}/recruiters/${historyId}/history`} /></div> : null}
		</div>
	)
}

export function RecruitersPanel() {
	const [q, setQ] = useState("")
	const [invite, setInvite] = useState<{ email: string; path: string } | null>(null)
	const paged = usePaged<RecruiterRecord>(`${API}/recruiters${query({ q: q.trim() })}`)
	return (
		<Card title="Recruiters (all companies)">
			<p className="mb-3 text-xs text-slate-500 dark:text-slate-400">Add recruiters from a company&apos;s page. A recruiter record is not a login.</p>
			{invite ? (
				<Notice kind="success">
					Invite link for {invite.email} (shown once): <code className="break-all">{typeof window !== "undefined" ? window.location.origin : ""}{invite.path}</code>
				</Notice>
			) : null}
			<input className={`${inputClass} mb-3 max-w-sm`} placeholder="Search name or e-mail" value={q} maxLength={100} onChange={(e) => setQ(e.target.value)} aria-label="Search recruiters" />
			{paged.error ? (
				<ErrorState message={paged.error} onRetry={paged.reload} />
			) : paged.loading && paged.rows.length === 0 ? (
				<LoadingState />
			) : paged.rows.length === 0 ? (
				<EmptyState title="No recruiters recorded" description="Open a company to add its recruiters." />
			) : (
				<RecruiterTable rows={paged.rows} onChanged={paged.reload} onInvite={setInvite} showCompany />
			)}
			<Pager paged={paged} />
		</Card>
	)
}
