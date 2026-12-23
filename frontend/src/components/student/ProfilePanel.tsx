"use client"

// CA-06.1 own profile fields + CA-06.2 academic profile. Only the seven
// student-editable fields can be changed (the server rejects anything else);
// name, email, section and academic records are shown read-only.

import { useEffect, useState, type FormEvent } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { ErrorState, LoadingState } from "@/components/ui/states"
import { Card, Field, Notice, inputClass, primaryBtn, useAction } from "@/components/institute-admin/ui"
import { API, PROFILE_FIELDS, profileChanges, profileProblems, type ProfileField } from "./studentCore"
import type { AcademicProfile, StudentProfile } from "./studentApi"
import { Unavailable } from "./shared"

const LABELS: Record<ProfileField, { label: string; hint?: string; multiline?: boolean }> = {
	phone: { label: "Phone", hint: "7-15 digits, optional leading +" },
	headline: { label: "Headline", hint: "e.g. Final-year CSE student interested in backend development" },
	bio: { label: "Short bio", hint: "Up to 1000 characters", multiline: true },
	location: { label: "Location" },
	linkedin_url: { label: "LinkedIn", hint: "https://www.linkedin.com/in/…" },
	github_url: { label: "GitHub", hint: "https://github.com/…" },
	portfolio_url: { label: "Portfolio website", hint: "https://…" },
}

function emptyForm(): Record<ProfileField, string> {
	return Object.fromEntries(PROFILE_FIELDS.map((f) => [f, ""])) as Record<ProfileField, string>
}

export default function ProfilePanel() {
	const profile = useApiResource<StudentProfile>(`${API}/profile`)
	const academic = useApiResource<AcademicProfile>(`${API}/academic-profile`)
	const [form, setForm] = useState<Record<ProfileField, string>>(emptyForm)
	const [problems, setProblems] = useState<Partial<Record<ProfileField, string>>>({})
	const action = useAction()

	useEffect(() => {
		if (!profile.data) return
		const next = emptyForm()
		for (const f of PROFILE_FIELDS) next[f] = profile.data.editable[f] ?? ""
		setForm(next)
	}, [profile.data])

	async function save(e: FormEvent) {
		e.preventDefault()
		if (!profile.data) return
		const found = profileProblems(form)
		setProblems(found)
		if (Object.keys(found).length) return
		const changes = profileChanges(form, profile.data.editable)
		if (Object.keys(changes).length === 0) {
			action.setSuccess("Nothing to save.")
			return
		}
		const ok = await action.run("save", () => api.put(`${API}/profile`, changes), "Profile saved.")
		if (ok) profile.reload()
	}

	return (
		<div className="grid gap-4 lg:grid-cols-2">
			<Card title="My profile">
				{profile.error ? (
					<ErrorState message={profile.error} requestId={profile.requestId} onRetry={profile.reload} />
				) : !profile.data ? (
					<LoadingState />
				) : (
					<form onSubmit={save} noValidate className="space-y-3">
						<dl className="grid grid-cols-1 gap-2 rounded-xl bg-slate-50 p-3 text-sm sm:grid-cols-2 dark:bg-white/5">
							<div>
								<dt className="text-xs text-slate-500 dark:text-slate-400">Name</dt>
								<dd className="font-medium">{profile.data.full_name}</dd>
							</div>
							<div>
								<dt className="text-xs text-slate-500 dark:text-slate-400">Login email</dt>
								<dd className="break-all font-medium">{profile.data.email}</dd>
							</div>
						</dl>
						{PROFILE_FIELDS.map((f) => {
							const meta = LABELS[f]
							const id = `profile-${f}`
							return (
								<Field key={f} label={meta.label} hint={problems[f] ?? meta.hint}>
									{meta.multiline ? (
										<textarea
											id={id}
											className={inputClass}
											rows={4}
											maxLength={1000}
											value={form[f]}
											aria-invalid={problems[f] ? true : undefined}
											onChange={(e) => setForm({ ...form, [f]: e.target.value })}
										/>
									) : (
										<input
											id={id}
											className={inputClass}
											type={f.endsWith("_url") ? "url" : f === "phone" ? "tel" : "text"}
											inputMode={f === "phone" ? "tel" : undefined}
											value={form[f]}
											aria-invalid={problems[f] ? true : undefined}
											onChange={(e) => setForm({ ...form, [f]: e.target.value })}
										/>
									)}
								</Field>
							)
						})}
						<button type="submit" className={primaryBtn} disabled={action.busy !== null}>
							{action.busy ? "Saving…" : "Save profile"}
						</button>
						{action.error ? <Notice kind="error">{action.error}</Notice> : null}
						{action.success ? <Notice kind="success">{action.success}</Notice> : null}
						<div className="rounded-xl border border-slate-200 p-3 text-xs text-slate-500 dark:border-white/10 dark:text-slate-400">
							<p className="font-medium">Managed by your institute (ask them to correct these):</p>
							<ul className="mt-1 list-disc pl-4">
								{profile.data.managed_by_institute.map((m) => (
									<li key={m}>{m}</li>
								))}
							</ul>
							{profile.data.placement_record.recorded ? (
								<p className="mt-2">
									Roll no. {profile.data.placement_record.roll_number ?? "—"} · Graduation{" "}
									{profile.data.placement_record.graduation_year ?? "—"} · Backlogs{" "}
									{profile.data.placement_record.active_backlogs ?? "—"}
								</p>
							) : (
								<p className="mt-2">The placement office has not recorded your placement profile yet.</p>
							)}
						</div>
					</form>
				)}
			</Card>

			<Card title="Academic profile">
				{academic.error ? (
					<ErrorState message={academic.error} requestId={academic.requestId} onRetry={academic.reload} />
				) : !academic.data ? (
					<LoadingState />
				) : (
					<AcademicDetails a={academic.data} />
				)}
			</Card>
		</div>
	)
}

function Row({ label, value }: { label: string; value: string | number | null | undefined }) {
	return (
		<div className="flex justify-between gap-3 py-1.5 text-sm">
			<dt className="text-slate-500 dark:text-slate-400">{label}</dt>
			<dd className="text-right font-medium">{value === null || value === undefined || value === "" ? <Unavailable>Not recorded</Unavailable> : value}</dd>
		</div>
	)
}

function AcademicDetails({ a }: { a: AcademicProfile }) {
	const enr = a.enrollment
	return (
		<div>
			<dl className="divide-y divide-slate-100 dark:divide-white/5">
				<Row label="Institute" value={a.institute + (a.institute_code ? ` (${a.institute_code})` : "")} />
				<Row label="Department" value={a.department?.name} />
				<Row label="Program" value={a.batch?.program} />
				<Row label="Batch" value={a.batch ? `${a.batch.name} (admitted ${a.batch.admission_year})` : null} />
				<Row label="Current academic year" value={a.current_academic_year} />
				<Row label="Year of study" value={enr?.year_of_study} />
				<Row label="Semester" value={enr?.semester_number} />
				<Row label="Section" value={a.section?.name} />
				<Row label="Status" value={a.academic_status.replaceAll("_", " ")} />
			</dl>
			<h3 className="mt-4 text-sm font-semibold">Subjects</h3>
			{a.subjects.length === 0 ? (
				<Unavailable>Subjects appear once your institute records your semester and department.</Unavailable>
			) : (
				<>
					{a.subjects_basis ? <p className="text-xs text-slate-500 dark:text-slate-400">{a.subjects_basis}</p> : null}
					<ul className="mt-2 grid gap-1 text-sm sm:grid-cols-2">
						{a.subjects.map((s) => (
							<li key={s.id}>
								<span className="font-mono text-xs text-slate-500 dark:text-slate-400">{s.code}</span> {s.name}{" "}
								<span className="text-xs text-slate-500 dark:text-slate-400">({s.credits} cr)</span>
							</li>
						))}
					</ul>
				</>
			)}
		</div>
	)
}
