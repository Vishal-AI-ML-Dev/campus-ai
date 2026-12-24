"use client"

// CA-07 Module C/F/G/H: company-linked drives (job details, criteria, lifecycle),
// applicants + shortlisting (Placement Hub v2 routes, reused), interview rounds,
// schedules, attendance, results, publication and corrections.

import { useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { Card, ConfirmButton, Field, Notice, Table, inputClass, primaryBtn, secondaryBtn, td, useAction } from "@/components/institute-admin/ui"
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states"
import {
	API,
	EMPLOYMENT_TYPES,
	PLACEMENT_API,
	ROUND_TYPES,
	fmtDate,
	fmtDateTime,
	isoToLocalInput,
	label,
	lifecycleTone,
	localInputToIso,
	lpa,
	outcomeTone,
	parseYears,
	query,
	slotProblems,
	stageTone,
	verificationLabel,
	type SlotForm,
} from "./recruitmentCore"
import type { Applicant, ApplicationDetail, Candidate, ItemResult, Options, RecruitmentDrive, Round } from "./recruitmentApi"
import { HistoryList, Pager, ReasonButton, StatusBadge, Toggle, usePaged } from "./shared"

type DriveForm = {
	company_id: string
	role_title: string
	description: string
	location: string
	package_lpa: string
	ctc_details: string
	employment_type: string
	drive_date: string
	vacancies: string
	selection_process: string
	min_cgpa: string
	min_attendance: string
	min_verified_projects: string
	required_skills: string
	require_active_enrollment: boolean
	open_at: string
	close_at: string
	academic_year: string
	graduation_years: string
	department_ids: number[]
	min_tenth_percent: string
	min_twelfth_percent: string
	max_active_backlogs: string
	exclude_placed: boolean
}

const EMPTY_DRIVE: DriveForm = {
	company_id: "", role_title: "", description: "", location: "", package_lpa: "", ctc_details: "", employment_type: "full_time",
	drive_date: "", vacancies: "", selection_process: "", min_cgpa: "0", min_attendance: "0", min_verified_projects: "0",
	required_skills: "", require_active_enrollment: false, open_at: "", close_at: "", academic_year: "", graduation_years: "",
	department_ids: [], min_tenth_percent: "", min_twelfth_percent: "", max_active_backlogs: "", exclude_placed: false,
}

function fromDrive(d: RecruitmentDrive): DriveForm {
	const s = d.settings
	const n = (v: number | null) => (v === null || v === undefined ? "" : String(v))
	return {
		company_id: d.company_id ? String(d.company_id) : "", role_title: d.role_title, description: d.description ?? "",
		location: d.location ?? "", package_lpa: n(d.package_lpa), ctc_details: d.ctc_details ?? "", employment_type: d.employment_type,
		drive_date: d.drive_date ?? "", vacancies: n(d.vacancies), selection_process: d.selection_process ?? "",
		min_cgpa: String(d.min_cgpa), min_attendance: String(d.min_attendance), min_verified_projects: String(d.min_verified_projects),
		required_skills: d.required_skills ?? "", require_active_enrollment: d.require_active_enrollment,
		open_at: isoToLocalInput(s.applications_open_at), close_at: isoToLocalInput(s.applications_close_at),
		academic_year: s.academic_year ?? "", graduation_years: s.graduation_years.join(", "), department_ids: s.department_ids,
		min_tenth_percent: n(s.min_tenth_percent), min_twelfth_percent: n(s.min_twelfth_percent),
		max_active_backlogs: n(s.max_active_backlogs), exclude_placed: s.exclude_placed,
	}
}

function driveBody(f: DriveForm): { body: Record<string, unknown> | null; error: string | null } {
	const years = parseYears(f.graduation_years)
	if (years.error) return { body: null, error: years.error }
	if (!f.company_id) return { body: null, error: "Choose a company." }
	if (!f.role_title.trim()) return { body: null, error: "Enter the job title." }
	const num = (v: string) => (v.trim() === "" ? null : Number(v))
	const open = f.open_at ? localInputToIso(f.open_at) : null
	const close = f.close_at ? localInputToIso(f.close_at) : null
	if (open && close && new Date(open) >= new Date(close)) return { body: null, error: "Applications must open before they close." }
	return {
		error: null,
		body: {
			company_id: Number(f.company_id), role_title: f.role_title.trim(), description: f.description.trim() || null,
			location: f.location.trim() || null, package_lpa: num(f.package_lpa), ctc_details: f.ctc_details.trim() || null,
			employment_type: f.employment_type, drive_date: f.drive_date || null, vacancies: num(f.vacancies),
			selection_process: f.selection_process.trim() || null, min_cgpa: Number(f.min_cgpa || 0),
			min_attendance: Number(f.min_attendance || 0), min_verified_projects: Number(f.min_verified_projects || 0),
			required_skills: f.required_skills.trim() || null, require_active_enrollment: f.require_active_enrollment,
			settings: {
				applications_open_at: open, applications_close_at: close, academic_year: f.academic_year.trim() || null,
				graduation_years: years.years, department_ids: f.department_ids, min_tenth_percent: num(f.min_tenth_percent),
				min_twelfth_percent: num(f.min_twelfth_percent), max_active_backlogs: num(f.max_active_backlogs),
				exclude_placed: f.exclude_placed,
			},
		},
	}
}

function DriveFormFields({ form, setForm, options }: { form: DriveForm; setForm: (f: DriveForm) => void; options: Options }) {
	const set = (k: keyof DriveForm) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })
	const usable = options.companies.filter((c) => c.is_active && c.verification_status !== "rejected")
	return (
		<div className="space-y-4">
			<fieldset className="grid gap-3 sm:grid-cols-3">
				<legend className="mb-1 text-sm font-semibold">Job</legend>
				<Field label="Company *" hint="Must be verified before the drive can be published.">
					<select className={inputClass} value={form.company_id} onChange={set("company_id")}>
						<option value="">Choose…</option>
						{usable.map((c) => (
							<option key={c.id} value={c.id}>{c.name} ({verificationLabel(c.verification_status)})</option>
						))}
					</select>
				</Field>
				<Field label="Job title *"><input className={inputClass} value={form.role_title} maxLength={200} onChange={set("role_title")} /></Field>
				<Field label="Employment type">
					<select className={inputClass} value={form.employment_type} onChange={set("employment_type")}>
						{EMPLOYMENT_TYPES.map((t) => <option key={t} value={t}>{label(t)}</option>)}
					</select>
				</Field>
				<Field label="Location"><input className={inputClass} value={form.location} maxLength={150} onChange={set("location")} /></Field>
				<Field label="CTC (LPA)"><input type="number" min={0} step="0.01" className={inputClass} value={form.package_lpa} onChange={set("package_lpa")} /></Field>
				<Field label="CTC details"><input className={inputClass} value={form.ctc_details} maxLength={300} onChange={set("ctc_details")} /></Field>
				<Field label="Drive date"><input type="date" className={inputClass} value={form.drive_date} onChange={set("drive_date")} /></Field>
				<Field label="Vacancies"><input type="number" min={1} className={inputClass} value={form.vacancies} onChange={set("vacancies")} /></Field>
				<div className="sm:col-span-3"><Field label="Job description"><textarea rows={3} className={inputClass} value={form.description} maxLength={4000} onChange={set("description")} /></Field></div>
				<div className="sm:col-span-3"><Field label="Selection process"><textarea rows={2} className={inputClass} value={form.selection_process} maxLength={4000} onChange={set("selection_process")} /></Field></div>
			</fieldset>
			<fieldset className="grid gap-3 sm:grid-cols-3">
				<legend className="mb-1 text-sm font-semibold">Application window</legend>
				<Field label="Opens"><input type="datetime-local" className={inputClass} value={form.open_at} onChange={set("open_at")} /></Field>
				<Field label="Closes (deadline)"><input type="datetime-local" className={inputClass} value={form.close_at} onChange={set("close_at")} /></Field>
				<Field label="Academic year" hint="e.g. 2026-27"><input className={inputClass} value={form.academic_year} maxLength={9} onChange={set("academic_year")} /></Field>
			</fieldset>
			<fieldset className="grid gap-3 sm:grid-cols-3">
				<legend className="mb-1 text-sm font-semibold">Eligibility (checked by the server)</legend>
				<Field label="Minimum CGPA"><input type="number" min={0} max={10} step="0.01" className={inputClass} value={form.min_cgpa} onChange={set("min_cgpa")} /></Field>
				<Field label="Minimum attendance %"><input type="number" min={0} max={100} className={inputClass} value={form.min_attendance} onChange={set("min_attendance")} /></Field>
				<Field label="Maximum active backlogs" hint="Empty = not checked"><input type="number" min={0} max={99} className={inputClass} value={form.max_active_backlogs} onChange={set("max_active_backlogs")} /></Field>
				<Field label="Graduation batches" hint="e.g. 2026, 2027"><input className={inputClass} value={form.graduation_years} onChange={set("graduation_years")} /></Field>
				<Field label="Minimum 10th %"><input type="number" min={0} max={100} className={inputClass} value={form.min_tenth_percent} onChange={set("min_tenth_percent")} /></Field>
				<Field label="Minimum 12th / diploma %"><input type="number" min={0} max={100} className={inputClass} value={form.min_twelfth_percent} onChange={set("min_twelfth_percent")} /></Field>
				<Field label="Required verified skills" hint="Comma-separated"><input className={inputClass} value={form.required_skills} maxLength={500} onChange={set("required_skills")} /></Field>
				<Field label="Minimum verified projects"><input type="number" min={0} max={50} className={inputClass} value={form.min_verified_projects} onChange={set("min_verified_projects")} /></Field>
				<div className="space-y-2 text-sm">
					<label className="flex items-center gap-2"><input type="checkbox" checked={form.require_active_enrollment} onChange={(e) => setForm({ ...form, require_active_enrollment: e.target.checked })} /> Active enrolment required</label>
					<label className="flex items-center gap-2"><input type="checkbox" checked={form.exclude_placed} onChange={(e) => setForm({ ...form, exclude_placed: e.target.checked })} /> Exclude already-placed students</label>
				</div>
				<div className="sm:col-span-3">
					<span className="text-sm text-slate-500 dark:text-slate-400">Eligible departments (none selected = all)</span>
					<div className="mt-1 flex flex-wrap gap-3 text-sm">
						{options.departments.map((d) => (
							<label key={d.id} className="flex items-center gap-1">
								<input
									type="checkbox"
									checked={form.department_ids.includes(d.id)}
									onChange={(e) => setForm({ ...form, department_ids: e.target.checked ? [...form.department_ids, d.id] : form.department_ids.filter((x) => x !== d.id) })}
								/>
								{d.name}
							</label>
						))}
					</div>
				</div>
			</fieldset>
		</div>
	)
}

export default function DrivesPanel() {
	const options = useApiResource<Options>(`${API}/options`)
	const [q, setQ] = useState("")
	const [lifecycle, setLifecycle] = useState("")
	const [companyId, setCompanyId] = useState("")
	const [creating, setCreating] = useState(false)
	const [form, setForm] = useState<DriveForm>(EMPTY_DRIVE)
	const [openId, setOpenId] = useState<number | null>(null)
	const [formError, setFormError] = useState<string | null>(null)
	const action = useAction()
	const paged = usePaged<RecruitmentDrive>(`${API}/drives${query({ q: q.trim(), lifecycle, company_id: companyId })}`)
	if (options.error) return <ErrorState message={options.error} onRetry={options.reload} />
	if (!options.data) return <LoadingState />
	const opts = options.data
	return (
		<div className="space-y-4">
			<Card title="Placement drives" actions={<button type="button" className={primaryBtn} onClick={() => setCreating((v) => !v)}>{creating ? "Close form" : "New drive"}</button>}>
				{creating ? (
					<form
						className="mb-4 space-y-3 rounded-xl border border-slate-100 p-3 dark:border-white/5"
						onSubmit={(e) => {
							e.preventDefault()
							const { body, error } = driveBody(form)
							setFormError(error)
							if (!body) return
							void action.run("create", async () => {
								const d = await api.post<RecruitmentDrive>(`${API}/drives`, body)
								setForm(EMPTY_DRIVE)
								setCreating(false)
								setOpenId(d.id)
								paged.reload()
							}, "Draft drive created. Publish it when the company is verified.")
						}}
					>
						<DriveFormFields form={form} setForm={setForm} options={opts} />
						{formError ? <Notice kind="error">{formError}</Notice> : null}
						<button type="submit" className={primaryBtn} disabled={action.busy === "create"}>Create draft</button>
					</form>
				) : null}
				{action.error ? <Notice kind="error">{action.error}</Notice> : null}
				{action.success ? <Notice kind="success">{action.success}</Notice> : null}
				<div className="mb-3 grid gap-2 sm:grid-cols-3">
					<input className={inputClass} placeholder="Search company or job title" value={q} maxLength={100} onChange={(e) => setQ(e.target.value)} aria-label="Search drives" />
					<select className={inputClass} value={lifecycle} onChange={(e) => setLifecycle(e.target.value)} aria-label="Status filter">
						<option value="">All statuses</option>
						{["draft", "published", "closed", "completed", "cancelled"].map((l) => <option key={l} value={l}>{label(l)}</option>)}
					</select>
					<select className={inputClass} value={companyId} onChange={(e) => setCompanyId(e.target.value)} aria-label="Company filter">
						<option value="">All companies</option>
						{opts.companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
					</select>
				</div>
				{paged.error ? (
					<ErrorState message={paged.error} onRetry={paged.reload} />
				) : paged.loading && paged.rows.length === 0 ? (
					<LoadingState />
				) : paged.rows.length === 0 ? (
					<EmptyState title="No drives" description="Create a drive for a verified company." />
				) : (
					<Table head={["Drive", "Company", "Status", "Applications", "Shortlisted", "In interview", "Selected", "Offers accepted", ""]}>
						{paged.rows.map((d) => (
							<tr key={d.id}>
								<td className={td}><div className="font-medium">{d.role_title}</div><div className="text-xs text-slate-500 dark:text-slate-400">{label(d.employment_type)} · {lpa(d.package_lpa)}</div></td>
								<td className={td}>{d.company_name} {d.company_id ? <StatusBadge tone={d.company_verified ? "green" : "amber"} value={d.company_verified ? "verified" : "pending"} /> : null}</td>
								<td className={td}><StatusBadge tone={lifecycleTone(d.settings.lifecycle)} value={d.settings.lifecycle} /></td>
								<td className={td}>{d.counts.applications}</td>
								<td className={td}>{d.counts.shortlisted}</td>
								<td className={td}>{d.counts.in_interview}</td>
								<td className={td}>{d.counts.selected}</td>
								<td className={td}>{d.counts.offers_accepted}</td>
								<td className={td}><button type="button" className={secondaryBtn} onClick={() => setOpenId(openId === d.id ? null : d.id)} aria-expanded={openId === d.id}>{openId === d.id ? "Close" : "Open"}</button></td>
							</tr>
						))}
					</Table>
				)}
				<Pager paged={paged} />
			</Card>
			{openId !== null ? <DriveDetail key={openId} id={openId} options={opts} onChanged={paged.reload} /> : null}
		</div>
	)
}

function DriveDetail({ id, options, onChanged }: { id: number; options: Options; onChanged: () => void }) {
	const res = useApiResource<RecruitmentDrive>(`${API}/drives/${id}`)
	const action = useAction()
	const [editing, setEditing] = useState<DriveForm | null>(null)
	const [formError, setFormError] = useState<string | null>(null)
	const [showHistory, setShowHistory] = useState(false)
	if (res.loading && !res.data) return <LoadingState />
	if (res.error) return <ErrorState message={res.error} requestId={res.requestId} onRetry={res.reload} />
	const d = res.data
	if (!d) return null
	const lifecycle = d.settings.lifecycle
	const refresh = () => {
		res.reload()
		onChanged()
	}
	const move = (to: string, reason?: string) =>
		action.run("lc", async () => {
			await api.post(`${API}/drives/${d.id}/lifecycle`, { to, reason: reason ?? null })
			refresh()
		}, `Drive ${label(to).toLowerCase()}.`)
	const deptNames = options.departments.filter((x) => d.settings.department_ids.includes(x.id)).map((x) => x.name)
	return (
		<Card title={`${d.role_title} — ${d.company_name}`} actions={<StatusBadge tone={lifecycleTone(lifecycle)} value={lifecycle} />}>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			{d.company_id && !d.company_verified ? <Notice kind="error">The company is not verified yet; the drive cannot be published.</Notice> : null}
			{!d.company_id ? <Notice kind="error">This drive has no company; edit it and choose a verified company before publishing.</Notice> : null}
			{editing ? (
				<form
					className="space-y-3"
					onSubmit={(e) => {
						e.preventDefault()
						const { body, error } = driveBody(editing)
						setFormError(error)
						if (!body) return
						void action.run("edit", async () => {
							await api.put(`${API}/drives/${d.id}`, body)
							setEditing(null)
							refresh()
						}, "Drive updated.")
					}}
				>
					{d.counts.applications > 0 ? <p className="text-xs text-amber-700 dark:text-amber-300">Students have applied: eligibility criteria and the company are locked; job details and the window can still change.</p> : null}
					<DriveFormFields form={editing} setForm={setEditing} options={options} />
					{formError ? <Notice kind="error">{formError}</Notice> : null}
					<span className="flex gap-2"><button type="submit" className={primaryBtn}>Save</button><button type="button" className={secondaryBtn} onClick={() => setEditing(null)}>Cancel</button></span>
				</form>
			) : (
				<dl className="grid gap-2 text-sm sm:grid-cols-3">
					<div><dt className="text-xs text-slate-500 dark:text-slate-400">Employment</dt><dd>{label(d.employment_type)}</dd></div>
					<div><dt className="text-xs text-slate-500 dark:text-slate-400">CTC</dt><dd>{lpa(d.package_lpa)}{d.ctc_details ? ` (${d.ctc_details})` : ""}</dd></div>
					<div><dt className="text-xs text-slate-500 dark:text-slate-400">Location</dt><dd>{d.location ?? "—"}</dd></div>
					<div><dt className="text-xs text-slate-500 dark:text-slate-400">Drive date</dt><dd>{fmtDate(d.drive_date)}</dd></div>
					<div><dt className="text-xs text-slate-500 dark:text-slate-400">Vacancies</dt><dd>{d.vacancies ?? "—"}</dd></div>
					<div><dt className="text-xs text-slate-500 dark:text-slate-400">Applications close</dt><dd>{fmtDateTime(d.settings.applications_close_at)}</dd></div>
					<div className="sm:col-span-3"><dt className="text-xs text-slate-500 dark:text-slate-400">Eligibility</dt><dd>
						CGPA ≥ {d.min_cgpa}; attendance ≥ {d.min_attendance}%
						{d.settings.max_active_backlogs !== null ? `; backlogs ≤ ${d.settings.max_active_backlogs}` : ""}
						{d.settings.graduation_years.length ? `; batches ${d.settings.graduation_years.join(", ")}` : ""}
						{deptNames.length ? `; departments ${deptNames.join(", ")}` : "; all departments"}
						{d.required_skills ? `; skills ${d.required_skills}` : ""}
						{d.require_active_enrollment ? "; active enrolment" : ""}
						{d.settings.exclude_placed ? "; not yet placed" : ""}
					</dd></div>
					{d.description ? <div className="sm:col-span-3"><dt className="text-xs text-slate-500 dark:text-slate-400">Description</dt><dd className="whitespace-pre-line">{d.description}</dd></div> : null}
					{d.selection_process ? <div className="sm:col-span-3"><dt className="text-xs text-slate-500 dark:text-slate-400">Selection process</dt><dd className="whitespace-pre-line">{d.selection_process}</dd></div> : null}
					{d.cancel_reason ? <div className="sm:col-span-3"><dt className="text-xs text-slate-500 dark:text-slate-400">Cancellation reason</dt><dd>{d.cancel_reason}</dd></div> : null}
				</dl>
			)}
			<div className="mt-4 flex flex-wrap gap-2">
				{!editing && lifecycle !== "completed" && lifecycle !== "cancelled" ? <button type="button" className={secondaryBtn} onClick={() => setEditing(fromDrive(d))}>Edit</button> : null}
				{lifecycle === "draft" || lifecycle === "closed" ? <ConfirmButton label="Publish" danger={false} prompt="Publish this drive to eligible students?" onConfirm={() => void move("published")} /> : null}
				{lifecycle === "published" ? <ConfirmButton label="Close applications" danger={false} prompt="Stop taking applications?" onConfirm={() => void move("closed")} /> : null}
				{lifecycle === "closed" ? <ConfirmButton label="Mark completed" danger={false} prompt="Mark this drive completed (final)?" onConfirm={() => void move("completed")} /> : null}
				{lifecycle !== "completed" && lifecycle !== "cancelled" ? <ReasonButton label="Cancel drive" prompt="Reason for cancelling:" onConfirm={(reason) => void move("cancelled", reason)} /> : null}
				<Toggle open={showHistory} onClick={() => setShowHistory((v) => !v)}>{showHistory ? "Hide history" : "History"}</Toggle>
			</div>
			{showHistory ? <div className="mt-3"><HistoryList path={`${API}/drives/${d.id}/history`} /></div> : null}
			<Applicants drive={d} onChanged={refresh} />
			<Rounds drive={d} />
		</Card>
	)
}

function Applicants({ drive, onChanged }: { drive: RecruitmentDrive; onChanged: () => void }) {
	const [status, setStatus] = useState("")
	const [eligible, setEligible] = useState("")
	const [openApp, setOpenApp] = useState<number | null>(null)
	const action = useAction()
	const paged = usePaged<Applicant>(`${PLACEMENT_API}/drives/${drive.id}/applicants${query({ status, eligible })}`)
	const frozen = drive.settings.lifecycle === "cancelled"
	const change = (a: Applicant, to: string, note?: string) =>
		action.run("s" + a.application_id, async () => {
			await api.patch(`${PLACEMENT_API}/applications/${a.application_id}/status`, { status: to, expected_status: a.status, note: note ?? null })
			paged.reload()
			onChanged()
		}, `Application ${label(to).toLowerCase()}.`)
	return (
		<div className="mt-6">
			<h3 className="text-sm font-semibold">Applicants and shortlisting</h3>
			<p className="text-xs text-slate-500 dark:text-slate-400">Eligibility shown is evaluated now by the server; the application keeps its apply-time snapshot (open a row).</p>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			<div className="my-2 grid gap-2 sm:grid-cols-3">
				<select className={inputClass} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Application status filter">
					<option value="">All statuses</option>
					{["applied", "shortlisted", "selected", "rejected", "withdrawn"].map((s) => <option key={s} value={s}>{label(s)}</option>)}
				</select>
				<select className={inputClass} value={eligible} onChange={(e) => setEligible(e.target.value)} aria-label="Eligibility filter">
					<option value="">Eligible and not eligible</option>
					<option value="true">Eligible now</option>
					<option value="false">Not eligible now</option>
				</select>
			</div>
			{paged.error ? <ErrorState message={paged.error} onRetry={paged.reload} /> : paged.rows.length === 0 && !paged.loading ? (
				<p className="text-sm text-slate-500 dark:text-slate-400">No applications.</p>
			) : (
				<Table head={["Student", "Department", "Status", "Eligible now", "Offer", ""]}>
					{paged.rows.map((a) => (
						<tr key={a.application_id}>
							<td className={td}>{a.full_name}{a.roll_number ? <div className="text-xs text-slate-500 dark:text-slate-400">{a.roll_number}</div> : null}</td>
							<td className={td}>{a.department_name ?? "—"}</td>
							<td className={td}><StatusBadge tone={stageTone(a.status)} value={a.status} /></td>
							<td className={td}>{a.eligible ? "Yes" : <span title={a.failed_criteria.join(", ")}>No ({a.failed_criteria.join(", ")})</span>}</td>
							<td className={td}>{a.offer_status ? label(a.offer_status) : "—"}</td>
							<td className={`${td} space-x-2`}>
								{!frozen && a.status === "applied" ? <button type="button" className={secondaryBtn} onClick={() => void change(a, "shortlisted")}>Shortlist</button> : null}
								{!frozen && a.status === "shortlisted" ? <ConfirmButton label="Select" danger={false} prompt="Mark this student selected?" onConfirm={() => void change(a, "selected")} /> : null}
								{!frozen && (a.status === "applied" || a.status === "shortlisted") ? <ReasonButton label="Reject" required={false} prompt="Internal remark (optional):" onConfirm={(note) => void change(a, "rejected", note)} /> : null}
								<button type="button" className={secondaryBtn} onClick={() => setOpenApp(openApp === a.application_id ? null : a.application_id)}>Details</button>
							</td>
						</tr>
					))}
				</Table>
			)}
			<Pager paged={paged} />
			{openApp !== null ? <ApplicationPanel id={openApp} /> : null}
		</div>
	)
}

function ApplicationPanel({ id }: { id: number }) {
	const res = useApiResource<ApplicationDetail>(`${API}/applications/${id}`)
	if (res.loading && !res.data) return <LoadingState />
	if (res.error) return <ErrorState message={res.error} onRetry={res.reload} />
	const a = res.data
	if (!a) return null
	return (
		<div className="mt-3 rounded-xl border border-slate-100 p-3 text-sm dark:border-white/5">
			<div className="flex flex-wrap items-center gap-2 font-medium">{a.student_name} <StatusBadge tone={stageTone(a.stage)} value={a.stage} /></div>
			<h4 className="mt-2 text-xs font-semibold uppercase text-slate-500 dark:text-slate-400">Eligibility at application time</h4>
			{a.snapshot ? (
				<ul className="mt-1 space-y-1">
					{a.snapshot.reasons.map((r) => (
						<li key={r.criterion}>{r.passed ? "✓" : "✗"} {r.criterion}: {r.detail}</li>
					))}
				</ul>
			) : <p className="text-slate-500 dark:text-slate-400">No snapshot (applied before CA-07 was enabled).</p>}
			<h4 className="mt-2 text-xs font-semibold uppercase text-slate-500 dark:text-slate-400">Status history</h4>
			<ul className="mt-1 space-y-1">
				{a.history.map((h, i) => (
					<li key={i}>{fmtDateTime(h.created_at)}: {label(h.from_status)} → {label(h.to_status)} ({h.actor_role}){h.note ? ` — ${h.note}` : ""}</li>
				))}
			</ul>
			{a.rounds.length ? (
				<>
					<h4 className="mt-2 text-xs font-semibold uppercase text-slate-500 dark:text-slate-400">Rounds</h4>
					<ul className="mt-1 space-y-1">
						{a.rounds.map((r) => <li key={r.round_id}>{r.sequence}. {r.round_name}: {label(r.schedule_status)}, {label(r.outcome)} ({label(r.result_status)})</li>)}
					</ul>
				</>
			) : null}
		</div>
	)
}

function Rounds({ drive }: { drive: RecruitmentDrive }) {
	const res = useApiResource<Round[]>(`${API}/drives/${drive.id}/rounds`)
	const action = useAction()
	const [name, setName] = useState("")
	const [type, setType] = useState<string>("technical_interview")
	const [openId, setOpenId] = useState<number | null>(null)
	const [historyId, setHistoryId] = useState<number | null>(null)
	const locked = drive.settings.lifecycle === "cancelled" || drive.settings.lifecycle === "completed"
	const rounds = res.data ?? []
	const reorder = (from: number, to: number) => {
		const ids = rounds.map((r) => r.id)
		const [moved] = ids.splice(from, 1)
		ids.splice(to, 0, moved)
		void action.run("order", async () => {
			await api.put(`${API}/drives/${drive.id}/rounds/order`, { round_ids: ids })
			res.reload()
		}, "Round order saved.")
	}
	return (
		<div className="mt-6">
			<h3 className="text-sm font-semibold">Interview rounds</h3>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			{res.error ? <ErrorState message={res.error} onRetry={res.reload} /> : null}
			{rounds.length === 0 && !res.loading ? <p className="text-sm text-slate-500 dark:text-slate-400">No rounds yet.</p> : (
				<Table head={["#", "Round", "Status", "Candidates", "Scheduled", "Cleared", "Not cleared", "Pending", ""]}>
					{rounds.map((r, i) => (
						<tr key={r.id}>
							<td className={td}>{r.sequence}</td>
							<td className={td}>{r.name}<div className="text-xs text-slate-500 dark:text-slate-400">{label(r.round_type)}</div></td>
							<td className={td}><StatusBadge tone={r.status === "completed" ? "indigo" : r.status === "cancelled" ? "red" : "slate"} value={r.status} /></td>
							<td className={td}>{r.candidates}</td>
							<td className={td}>{r.scheduled}</td>
							<td className={td}>{r.passed}</td>
							<td className={td}>{r.failed}</td>
							<td className={td}>{r.pending}</td>
							<td className={`${td} space-x-2`}>
								{!locked && i > 0 ? <button type="button" className={secondaryBtn} aria-label={`Move ${r.name} up`} onClick={() => reorder(i, i - 1)}>↑</button> : null}
								{!locked && i < rounds.length - 1 ? <button type="button" className={secondaryBtn} aria-label={`Move ${r.name} down`} onClick={() => reorder(i, i + 1)}>↓</button> : null}
								{r.status === "planned" ? <button type="button" className={secondaryBtn} onClick={() => void action.run("st", async () => { await api.post(`${API}/rounds/${r.id}/status`, { to: "in_progress" }); res.reload() })}>Start</button> : null}
								{r.status === "in_progress" ? <ConfirmButton label="Complete" danger={false} prompt="Mark this round completed?" onConfirm={() => void action.run("st", async () => { await api.post(`${API}/rounds/${r.id}/status`, { to: "completed" }); res.reload() })} /> : null}
								{r.status === "planned" || r.status === "in_progress" ? <ReasonButton label="Cancel round" prompt="Reason (scheduled students are told):" onConfirm={(reason) => void action.run("st", async () => { await api.post(`${API}/rounds/${r.id}/status`, { to: "cancelled", reason }); res.reload() })} /> : null}
								{!locked && (r.status === "planned" || r.status === "in_progress") ? (
									<ReasonButton label="Rename" danger={false} confirmLabel="Save name" prompt="New round name:" onConfirm={(newName) => void action.run("rn" + r.id, async () => { await api.put(`${API}/rounds/${r.id}`, { name: newName.trim(), round_type: r.round_type, description: r.description }); res.reload() }, "Round renamed.")} />
								) : null}
								<button type="button" className={secondaryBtn} onClick={() => setHistoryId(historyId === r.id ? null : r.id)} aria-expanded={historyId === r.id}>History</button>
								<button type="button" className={secondaryBtn} onClick={() => setOpenId(openId === r.id ? null : r.id)} aria-expanded={openId === r.id}>{openId === r.id ? "Close" : "Candidates"}</button>
							</td>
						</tr>
					))}
				</Table>
			)}
			{historyId !== null ? <div className="mt-3"><HistoryList path={`${API}/rounds/${historyId}/history`} /></div> : null}
			{!locked ? (
				<form
					className="mt-3 flex flex-wrap items-end gap-2"
					onSubmit={(e) => {
						e.preventDefault()
						void action.run("add", async () => {
							await api.post(`${API}/drives/${drive.id}/rounds`, { name: name.trim(), round_type: type })
							setName("")
							res.reload()
						}, "Round added.")
					}}
				>
					<Field label="New round name"><input className={inputClass} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} /></Field>
					<Field label="Type">
						<select className={inputClass} value={type} onChange={(e) => setType(e.target.value)}>
							{ROUND_TYPES.map((t) => <option key={t} value={t}>{label(t)}</option>)}
						</select>
					</Field>
					<button type="submit" className={secondaryBtn} disabled={!name.trim()}>Add round</button>
				</form>
			) : null}
			{openId !== null ? <RoundCandidates key={openId} drive={drive} round={rounds.find((r) => r.id === openId) ?? null} onChanged={res.reload} /> : null}
		</div>
	)
}

function RoundCandidates({ drive, round, onChanged }: { drive: RecruitmentDrive; round: Round | null; onChanged: () => void }) {
	const paged = usePaged<Candidate>(round ? `${API}/rounds/${round.id}/candidates` : null)
	const eligibleApps = usePaged<Applicant>(round ? `${PLACEMENT_API}/drives/${drive.id}/applicants?status=shortlisted` : null, 100)
	const action = useAction()
	const [picked, setPicked] = useState<number[]>([])
	const [results, setResults] = useState<ItemResult[] | null>(null)
	const [scheduling, setScheduling] = useState<Candidate | null>(null)
	const [resulting, setResulting] = useState<{ c: Candidate; correct: boolean } | null>(null)
	const [historyId, setHistoryId] = useState<number | null>(null)
	if (!round) return null
	const editable = round.status === "planned" || round.status === "in_progress"
	const reload = () => {
		paged.reload()
		onChanged()
	}
	const inRound = new Set(paged.rows.map((c) => c.application_id))
	return (
		<div className="mt-4 rounded-xl border border-slate-100 p-3 dark:border-white/5">
			<div className="flex flex-wrap items-center justify-between gap-2">
				<h4 className="font-semibold">{round.sequence}. {round.name}</h4>
				<ConfirmButton
					label="Publish results"
					danger={false}
					prompt="Publish all cleared / not-cleared results? Students will see them and they become final."
					onConfirm={() =>
						void action.run("pub", async () => {
							const out = await api.post<{ published: number; still_pending: number }>(`${API}/rounds/${round.id}/publish`)
							reload()
							action.setSuccess(`${out.published} results published; ${out.still_pending} still pending or on hold.`)
						})
					}
				/>
			</div>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			{editable ? (
				<div className="mt-2">
					<p className="text-xs text-slate-500 dark:text-slate-400">Add shortlisted candidates. Later rounds accept only students whose published result in the previous round is “cleared”; the server checks this.</p>
					<div className="mt-1 flex flex-wrap gap-3 text-sm">
						{eligibleApps.rows.filter((a) => !inRound.has(a.application_id)).map((a) => (
							<label key={a.application_id} className="flex items-center gap-1">
								<input type="checkbox" checked={picked.includes(a.application_id)} onChange={(e) => setPicked(e.target.checked ? [...picked, a.application_id] : picked.filter((x) => x !== a.application_id))} />
								{a.full_name}
							</label>
						))}
					</div>
					<button
						type="button"
						className={`${secondaryBtn} mt-2`}
						disabled={picked.length === 0}
						onClick={() =>
							void action.run("addc", async () => {
								const out = await api.post<ItemResult[]>(`${API}/rounds/${round.id}/candidates`, { application_ids: picked })
								setResults(out)
								setPicked([])
								reload()
							})
						}
					>
						Add {picked.length || ""} to round
					</button>
					{results ? (
						<ul className="mt-2 text-xs">
							{results.filter((r) => !r.ok).map((r) => <li key={r.id} className="text-red-600 dark:text-red-300">Application {r.id}: {r.detail}</li>)}
							<li>{results.filter((r) => r.ok).length} added.</li>
						</ul>
					) : null}
				</div>
			) : null}
			{paged.error ? <ErrorState message={paged.error} onRetry={paged.reload} /> : paged.rows.length === 0 && !paged.loading ? (
				<p className="mt-2 text-sm text-slate-500 dark:text-slate-400">No candidates in this round.</p>
			) : (
				<Table head={["Student", "Schedule", "Attendance", "Result", ""]}>
					{paged.rows.map((c) => (
						<tr key={c.id}>
							<td className={td}>{c.student_name}<div className="text-xs text-slate-500 dark:text-slate-400">{c.department_name ?? ""}</div></td>
							<td className={td}>
								<StatusBadge tone={c.schedule_status === "scheduled" ? "indigo" : c.schedule_status === "cancelled" ? "red" : "slate"} value={c.schedule_status} />
								{c.scheduled_start ? <div className="text-xs">{fmtDateTime(c.scheduled_start)} · {c.mode === "online" ? "Online" : c.venue}</div> : null}
							</td>
							<td className={td}>
								<select
									className={`${inputClass} mt-0 w-32`}
									aria-label={`Attendance of ${c.student_name}`}
									value={c.attendance}
									disabled={c.result_status === "published" || c.schedule_status !== "scheduled"}
									onChange={(e) => void action.run("att" + c.id, async () => { await api.put(`${API}/candidates/${c.id}/attendance`, { attendance: e.target.value, expected_version: c.version }); reload() })}
								>
									{["unknown", "present", "absent"].map((v) => <option key={v} value={v}>{label(v)}</option>)}
								</select>
							</td>
							<td className={td}>
								<StatusBadge tone={outcomeTone(c.outcome)} value={c.outcome} /> <span className="text-xs text-slate-500 dark:text-slate-400">{label(c.result_status)}{c.score !== null ? ` · ${c.score}` : ""}</span>
							</td>
							<td className={`${td} space-x-2`}>
								{editable && c.result_status !== "published" ? <button type="button" className={secondaryBtn} onClick={() => setScheduling(c)}>{c.schedule_status === "scheduled" ? "Reschedule" : "Schedule"}</button> : null}
								{c.schedule_status === "scheduled" && c.result_status !== "published" ? <ReasonButton label="Cancel slot" prompt="Reason (the student is told):" onConfirm={(reason) => void action.run("can" + c.id, async () => { await api.post(`${API}/candidates/${c.id}/cancel`, { reason, expected_version: c.version }); reload() }, "Interview cancelled.")} /> : null}
								{c.result_status !== "published" && round.status !== "cancelled" ? <button type="button" className={secondaryBtn} onClick={() => setResulting({ c, correct: false })}>Result</button> : null}
								{c.result_status === "published" ? <button type="button" className={secondaryBtn} onClick={() => setResulting({ c, correct: true })}>Correct</button> : null}
								{editable && c.schedule_status === "unscheduled" && c.outcome === "pending" && c.attendance === "unknown" ? (
									<ConfirmButton label="Remove" prompt="Remove from this round?" onConfirm={() => void action.run("rm" + c.id, async () => { await api.delete(`${API}/candidates/${c.id}`); reload() })} />
								) : null}
								<button type="button" className={secondaryBtn} onClick={() => setHistoryId(historyId === c.id ? null : c.id)}>History</button>
							</td>
						</tr>
					))}
				</Table>
			)}
			<Pager paged={paged} />
			{scheduling ? <ScheduleForm cand={scheduling} onDone={() => { setScheduling(null); reload(); action.setSuccess("Schedule saved; the student has been notified.") }} onCancel={() => setScheduling(null)} /> : null}
			{resulting ? <ResultForm cand={resulting.c} correct={resulting.correct} path={resulting.correct ? `${API}/candidates/${resulting.c.id}/correct` : `${API}/candidates/${resulting.c.id}/result`} onDone={() => { setResulting(null); reload(); action.setSuccess(resulting.correct ? "Result corrected; the student has been notified." : "Draft result saved.") }} onCancel={() => setResulting(null)} /> : null}
			{historyId !== null ? <div className="mt-3"><HistoryList path={`${API}/candidates/${historyId}/history`} /></div> : null}
		</div>
	)
}

function ScheduleForm({ cand, onDone, onCancel }: { cand: Candidate; onDone: () => void; onCancel: () => void }) {
	const rescheduling = cand.schedule_status === "scheduled"
	const [form, setForm] = useState<SlotForm>({
		start: isoToLocalInput(cand.scheduled_start), end: isoToLocalInput(cand.scheduled_end), mode: cand.mode ?? "offline",
		venue: cand.venue ?? "", meetingUrl: cand.meeting_url ?? "", reason: "", rescheduling,
	})
	const [instructions, setInstructions] = useState(cand.instructions ?? "")
	const [panel, setPanel] = useState(cand.interviewer_names ?? "")
	const [problems, setProblems] = useState<string[]>([])
	const action = useAction()
	const set = (k: keyof SlotForm) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })
	return (
		<form
			className="mt-3 space-y-2 rounded-xl border border-indigo-200 p-3 dark:border-indigo-500/30"
			onSubmit={(e) => {
				e.preventDefault()
				const p = slotProblems(form)
				setProblems(p)
				if (p.length) return
				void action.run("sched", async () => {
					await api.put(`${API}/candidates/${cand.id}/schedule`, {
						scheduled_start: localInputToIso(form.start), scheduled_end: localInputToIso(form.end), mode: form.mode,
						venue: form.mode === "offline" ? form.venue.trim() : null, meeting_url: form.mode === "online" ? form.meetingUrl.trim() : null,
						instructions: instructions.trim() || null, interviewer_names: panel.trim() || null,
						expected_version: cand.version, reason: form.reason.trim() || null,
					})
					onDone()
				})
			}}
		>
			<h5 className="text-sm font-semibold">{rescheduling ? "Reschedule" : "Schedule"} — {cand.student_name}</h5>
			<p className="text-xs text-slate-500 dark:text-slate-400">Times are entered in your browser&apos;s time zone and stored in UTC; the server refuses past or overlapping slots.</p>
			<div className="grid gap-2 sm:grid-cols-3">
				<Field label="Starts"><input type="datetime-local" className={inputClass} value={form.start} onChange={set("start")} /></Field>
				<Field label="Ends"><input type="datetime-local" className={inputClass} value={form.end} onChange={set("end")} /></Field>
				<Field label="Mode">
					<select className={inputClass} value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value as "online" | "offline" })}>
						<option value="offline">On campus</option>
						<option value="online">Online</option>
					</select>
				</Field>
				{form.mode === "offline" ? <Field label="Venue"><input className={inputClass} value={form.venue} maxLength={200} onChange={set("venue")} /></Field> : <Field label="Meeting link"><input className={inputClass} value={form.meetingUrl} maxLength={500} onChange={set("meetingUrl")} /></Field>}
				<Field label="Interviewers"><input className={inputClass} value={panel} maxLength={300} onChange={(e) => setPanel(e.target.value)} /></Field>
				{rescheduling ? <Field label="Reason for rescheduling *"><input className={inputClass} value={form.reason} maxLength={500} onChange={set("reason")} /></Field> : null}
				<div className="sm:col-span-3"><Field label="Instructions for the student"><textarea rows={2} className={inputClass} value={instructions} maxLength={2000} onChange={(e) => setInstructions(e.target.value)} /></Field></div>
			</div>
			{problems.length ? <Notice kind="error">{problems.join(" ")}</Notice> : null}
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			<span className="flex gap-2"><button type="submit" className={primaryBtn} disabled={action.busy === "sched"}>Save schedule</button><button type="button" className={secondaryBtn} onClick={onCancel}>Cancel</button></span>
		</form>
	)
}

export function ResultForm({ cand, correct, path, onDone, onCancel }: { cand: Candidate; correct: boolean; path: string; onDone: () => void; onCancel: () => void }) {
	const [outcome, setOutcome] = useState(correct ? (cand.outcome === "pending" ? "passed" : cand.outcome) : cand.outcome)
	const [score, setScore] = useState(cand.score === null ? "" : String(cand.score))
	const [feedback, setFeedback] = useState(cand.feedback ?? "")
	const [remark, setRemark] = useState(cand.student_remark ?? "")
	const [reason, setReason] = useState("")
	const action = useAction()
	const outcomes = correct ? ["passed", "failed", "on_hold"] : ["pending", "passed", "failed", "on_hold"]
	return (
		<form
			className="mt-3 space-y-2 rounded-xl border border-indigo-200 p-3 dark:border-indigo-500/30"
			onSubmit={(e) => {
				e.preventDefault()
				const body: Record<string, unknown> = { outcome, score: score === "" ? null : Number(score), student_remark: remark.trim() || null, expected_version: cand.version }
				if (correct) body.reason = reason.trim()
				else body.feedback = feedback.trim() || null
				void action.run("res", async () => {
					await (correct ? api.post(path, body) : api.put(path, body))
					onDone()
				})
			}}
		>
			<h5 className="text-sm font-semibold">{correct ? "Correct published result" : "Record result (draft)"} — {cand.student_name}</h5>
			{correct ? <p className="text-xs text-amber-700 dark:text-amber-300">The old and new values and your reason are kept; the student is told.</p> : <p className="text-xs text-slate-500 dark:text-slate-400">Drafts are not shown to the student until the round&apos;s results are published. Interviewer feedback is never shown to students.</p>}
			<div className="grid gap-2 sm:grid-cols-3">
				<Field label="Outcome">
					<select className={inputClass} value={outcome} onChange={(e) => setOutcome(e.target.value)}>
						{outcomes.map((o) => <option key={o} value={o}>{label(o)}</option>)}
					</select>
				</Field>
				<Field label="Score (0-100, optional)"><input type="number" min={0} max={100} step="0.1" className={inputClass} value={score} onChange={(e) => setScore(e.target.value)} /></Field>
				<Field label="Remark shown to the student"><input className={inputClass} value={remark} maxLength={500} onChange={(e) => setRemark(e.target.value)} /></Field>
				{!correct ? <div className="sm:col-span-3"><Field label="Confidential interviewer feedback"><textarea rows={2} className={inputClass} value={feedback} maxLength={4000} onChange={(e) => setFeedback(e.target.value)} /></Field></div> : null}
				{correct ? <div className="sm:col-span-3"><Field label="Reason for the correction *"><input className={inputClass} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} /></Field></div> : null}
			</div>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			<span className="flex gap-2"><button type="submit" className={primaryBtn} disabled={action.busy === "res" || (correct && !reason.trim())}>Save</button><button type="button" className={secondaryBtn} onClick={onCancel}>Cancel</button></span>
		</form>
	)
}
