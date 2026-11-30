"use client"

// CA-04.2 Institute profile & settings (name, contact and institutional
// details, institute-specific defaults). The slug is shown read-only.

import { useEffect, useState } from "react"
import { api } from "@/lib/api"
import { useApiResource } from "@/lib/useApiResource"
import { ErrorState, LoadingState } from "@/components/ui/states"
import { API } from "./instituteAdminCore"
import type { InstituteProfile } from "./instituteAdminApi"
import { Card, Field, Notice, inputClass, primaryBtn, useAction } from "./ui"

const TEXT_FIELDS: { key: keyof InstituteProfile; label: string; max: number; type?: string }[] = [
	{ key: "short_name", label: "Short name", max: 60 },
	{ key: "institute_code", label: "Institute code (e.g. AISHE)", max: 40 },
	{ key: "affiliation", label: "Affiliated university / board", max: 200 },
	{ key: "contact_email", label: "Contact email", max: 255, type: "email" },
	{ key: "contact_phone", label: "Contact phone", max: 30, type: "tel" },
	{ key: "website", label: "Website (https://...)", max: 255, type: "url" },
	{ key: "address_line", label: "Address", max: 255 },
	{ key: "city", label: "City", max: 100 },
	{ key: "state", label: "State", max: 100 },
	{ key: "postal_code", label: "Postal code", max: 20 },
	{ key: "country", label: "Country", max: 100 },
]
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]

type Form = Record<string, string>

function toForm(p: InstituteProfile): Form {
	const f: Form = { name: p.name, established_year: p.established_year ? String(p.established_year) : "" }
	for (const { key } of TEXT_FIELDS) f[key] = (p[key] as string | null) ?? ""
	f.default_program_years = String(p.default_program_years)
	f.academic_year_start_month = String(p.academic_year_start_month)
	return f
}

export default function ProfilePanel() {
	const { data, loading, error, requestId, reload } = useApiResource<InstituteProfile>(`${API}/profile`)
	const [form, setForm] = useState<Form | null>(null)
	const action = useAction()

	useEffect(() => {
		if (data) setForm(toForm(data))
	}, [data])

	if (loading && !data) return <LoadingState message="Loading institute profile..." />
	if (error) return <ErrorState message={error} requestId={requestId} onRetry={reload} />
	if (!data || !form) return null

	const set = (key: string, value: string) => setForm({ ...form, [key]: value })

	async function save() {
		if (!form) return
		if (form.name.trim().length < 2) {
			action.setError("The institute name needs at least 2 characters.")
			return
		}
		const year = form.established_year.trim()
		if (year && !/^\d{4}$/.test(year)) {
			action.setError("Established year must be a 4-digit year.")
			return
		}
		const body: Record<string, unknown> = {
			name: form.name.trim(),
			established_year: year ? Number(year) : null,
			default_program_years: Number(form.default_program_years),
			academic_year_start_month: Number(form.academic_year_start_month),
		}
		for (const { key } of TEXT_FIELDS) body[key] = form[key].trim() || null
		const ok = await action.run("save", () => api.put(`${API}/profile`, body), "Institute profile saved.")
		if (ok) reload()
	}

	return (
		<Card title="Institute profile">
			<p className="mb-4 text-sm text-slate-500 dark:text-slate-400">
				Sign-up code: <code>{data.slug}</code> (cannot be changed here).
			</p>
			<div className="grid gap-3 sm:grid-cols-2">
				<Field label="Institute name">
					<input className={inputClass} value={form.name} maxLength={255} onChange={(e) => set("name", e.target.value)} />
				</Field>
				<Field label="Established year">
					<input className={inputClass} inputMode="numeric" value={form.established_year} maxLength={4} onChange={(e) => set("established_year", e.target.value)} />
				</Field>
				{TEXT_FIELDS.map(({ key, label, max, type }) => (
					<Field key={key} label={label}>
						<input className={inputClass} type={type ?? "text"} value={form[key]} maxLength={max} onChange={(e) => set(key, e.target.value)} />
					</Field>
				))}
				<Field label="Default programme length (years)">
					<select className={inputClass} value={form.default_program_years} onChange={(e) => set("default_program_years", e.target.value)}>
						{[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
							<option key={n} value={n}>{n}</option>
						))}
					</select>
				</Field>
				<Field label="Academic year starts in">
					<select className={inputClass} value={form.academic_year_start_month} onChange={(e) => set("academic_year_start_month", e.target.value)}>
						{MONTHS.map((m, i) => (
							<option key={m} value={i + 1}>{m}</option>
						))}
					</select>
				</Field>
			</div>
			{action.error ? <Notice kind="error">{action.error}</Notice> : null}
			{action.success ? <Notice kind="success">{action.success}</Notice> : null}
			<button type="button" className={`${primaryBtn} mt-4`} disabled={action.busy !== null} onClick={save}>
				{action.busy ? "Saving..." : "Save profile"}
			</button>
		</Card>
	)
}
